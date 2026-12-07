"""Camera platform: LTA checkpoint traffic cameras and NEA rain radar (still + animated)."""

from __future__ import annotations

import logging
import time
from datetime import datetime

import aiohttp
from homeassistant.components.camera import Camera
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SingaporeConfigEntry
from .entity import DEVICE_TRAFFIC, DEVICE_WEATHER, SingaporeEntity
from .radar_coordinator import RADAR_RANGES, SGT, RadarCoordinator, RadarImage
from .radar_image import BASEMAPS, animate_radar, composite_radar
from .traffic_coordinator import CHECKPOINT_CAMERAS, TrafficImagesCoordinator

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

# How long to serve the bare radar overlay before trying NEA's base map again.
BASEMAP_RETRY_SECONDS = 30 * 60


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SingaporeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the checkpoint traffic cameras and the rain radar cameras."""
    data = entry.runtime_data
    entities: list[Camera] = []
    if (traffic := data.traffic) is not None:
        entities += [
            SingaporeCheckpointCamera(traffic, entry.entry_id, camera_id)
            for camera_id in CHECKPOINT_CAMERAS
        ]
    if (radar := data.radar) is not None:
        entities += [
            SingaporeRainRadarCamera(radar, entry.entry_id, radar_range)
            for radar_range in RADAR_RANGES
        ]
        # Animations only where there is a base map (every range today).
        entities += [
            SingaporeRainRadarAnimationCamera(radar, entry.entry_id, radar_range)
            for radar_range in RADAR_RANGES
            if radar_range in BASEMAPS
        ]
    async_add_entities(entities)


async def _download_image(hass: HomeAssistant, url: str, label: str) -> bytes | None:
    """Download an image, returning None (with a warning) on any failure."""
    session = async_get_clientsession(hass)
    try:
        async with session.get(
            url, timeout=aiohttp.ClientTimeout(total=30)
        ) as response:
            if response.status != 200:
                _LOGGER.warning("%s image returned HTTP %s", label, response.status)
                return None
            return await response.read()
    except (aiohttp.ClientError, TimeoutError) as err:
        _LOGGER.warning("Error fetching %s image: %s", label, err)
        return None


class SingaporeCheckpointCamera(SingaporeEntity[TrafficImagesCoordinator], Camera):
    """Latest LTA still image for a Woodlands / Tuas checkpoint camera."""

    _device = DEVICE_TRAFFIC
    _attr_translation_key = "checkpoint_camera"
    _attr_attribution = "Data provided by LTA via data.gov.sg"

    def __init__(
        self, coordinator: TrafficImagesCoordinator, entry_id: str, camera_id: str
    ) -> None:
        super().__init__(coordinator, entry_id, f"traffic_camera_{camera_id}")
        Camera.__init__(self)
        self._camera_id = camera_id
        name, self._checkpoint, self._description = CHECKPOINT_CAMERAS[camera_id]
        self._attr_translation_placeholders = {"location": name}
        self._cached_url: str | None = None
        self._cached_image: bytes | None = None

    @property
    def available(self) -> bool:
        return (
            super().available
            and self.coordinator.data is not None
            and self._camera_id in self.coordinator.data.cameras
        )

    @property
    def extra_state_attributes(self) -> dict:
        attrs: dict = {
            "camera_id": self._camera_id,
            "checkpoint": self._checkpoint,
            "description": self._description,
        }
        data = self.coordinator.data
        cam = data.cameras.get(self._camera_id) if data is not None else None
        if cam is not None:
            attrs["image_url"] = cam.image_url
            attrs["image_timestamp"] = (
                cam.timestamp.isoformat() if cam.timestamp else None
            )
            attrs["latitude"] = cam.latitude
            attrs["longitude"] = cam.longitude
        return attrs

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Return the latest still, re-downloading only when the URL changes."""
        data = self.coordinator.data
        cam = data.cameras.get(self._camera_id) if data is not None else None
        if cam is None:
            return self._cached_image
        if cam.image_url == self._cached_url and self._cached_image is not None:
            return self._cached_image

        image = await _download_image(
            self.hass, cam.image_url, f"Traffic camera {self._camera_id}"
        )
        if image is None:
            return self._cached_image

        self._cached_url = cam.image_url
        self._cached_image = image
        return image


class SingaporeRainRadarCamera(SingaporeEntity[RadarCoordinator], Camera):
    """Latest NEA rain radar image for one radar range.

    The transparent radar PNG is drawn on the NEA/MSS rain-areas base map for its
    range, downloaded once from weather.gov.sg and kept in memory. While the download
    fails (or gives a corrupt image), the copy bundled with the integration is used
    and the download is retried after ``BASEMAP_RETRY_SECONDS``. A range without a
    ``BASEMAPS`` entry would be the bare overlay, disabled by default.
    """

    # Same device as the weather entities and readings sensors.
    _device = DEVICE_WEATHER
    _attr_translation_key = "rain_radar"
    _attr_attribution = "Data provided by NEA via data.gov.sg; map by NEA"

    def __init__(
        self, coordinator: RadarCoordinator, entry_id: str, radar_range: str
    ) -> None:
        super().__init__(coordinator, entry_id, f"rain_radar_{radar_range}")
        Camera.__init__(self)
        self.content_type = "image/png"
        self._range = radar_range
        self._attr_translation_placeholders = {"range": RADAR_RANGES[radar_range]}
        self._basemap_spec = BASEMAPS.get(radar_range)
        # Without a map the image is just coloured blobs: keep the entity, but
        # disabled until the user turns it on.
        self._attr_entity_registry_enabled_default = self._basemap_spec is not None
        self._basemap: bytes | None = None
        self._basemap_bundled = False  # self._basemap is the bundled copy
        self._bundled_broken = False
        self._basemap_failed_at: float | None = None
        self._cached_key: object = None
        self._cached_image: bytes | None = None

    @property
    def _radar(self) -> RadarImage | None:
        data = self.coordinator.data
        return data.images.get(self._range) if data is not None else None

    @property
    def available(self) -> bool:
        return super().available and self._radar is not None

    @property
    def extra_state_attributes(self) -> dict:
        attrs: dict = {
            "range": RADAR_RANGES[self._range],
            "basemap": self._basemap_spec is not None,
        }
        radar = self._radar
        if radar is not None:
            attrs["image_timestamp"] = (
                radar.timestamp.isoformat() if radar.timestamp else None
            )
            attrs["north"] = radar.north
            attrs["south"] = radar.south
            attrs["east"] = radar.east
            attrs["west"] = radar.west
            attrs["center_latitude"] = radar.center_latitude
            attrs["center_longitude"] = radar.center_longitude
        return attrs

    async def _async_get_basemap(self) -> bytes | None:
        """Return the base map for this range: downloaded, else the bundled copy.

        The download is tried once; after a failure the bundled copy is served and
        the download is retried after ``BASEMAP_RETRY_SECONDS``, not on every image
        request.
        """
        spec = self._basemap_spec
        if spec is None or (self._basemap is not None and not self._basemap_bundled):
            return self._basemap
        if (
            self._basemap_failed_at is not None
            and time.monotonic() - self._basemap_failed_at < BASEMAP_RETRY_SECONDS
        ):
            return await self._async_bundled_basemap()
        downloaded = await _download_image(
            self.hass, spec.url, f"Rain radar {self._range} base map"
        )
        if downloaded is not None:
            self._basemap, self._basemap_bundled = downloaded, False
            return downloaded
        self._basemap_failed_at = time.monotonic()
        return await self._async_bundled_basemap()

    def _drop_basemap(self) -> None:
        """Drop a base map that won't draw: it would fail every time.

        A corrupt download falls back to the bundled copy until the download is
        retried; a corrupt bundled copy is not read again.
        """
        self._bundled_broken = self._bundled_broken or self._basemap_bundled
        self._basemap = None
        self._basemap_bundled = False
        self._basemap_failed_at = time.monotonic()

    async def _async_bundled_basemap(self) -> bytes | None:
        """The base map shipped with the integration (read once)."""
        if self._bundled_broken or self._basemap_spec is None:
            return None
        if self._basemap is None:
            try:
                self._basemap = await self.hass.async_add_executor_job(
                    self._basemap_spec.path.read_bytes
                )
            except OSError as err:
                _LOGGER.warning(
                    "No bundled base map for rain radar %s: %s", self._range, err
                )
                self._bundled_broken = True
                return None
            self._basemap_bundled = True
        return self._basemap

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Return the latest radar image, on its base map where there is one.

        The presigned URL changes on every poll, so the cache is keyed by the
        capture timestamp (falling back to the URL if NEA omits it), plus whether
        the base map was available.
        """
        radar = self._radar
        if radar is None:
            return self._cached_image
        basemap = await self._async_get_basemap()
        key = (radar.timestamp or radar.image_url, basemap is not None)
        if key == self._cached_key and self._cached_image is not None:
            return self._cached_image

        overlay = await _download_image(
            self.hass, radar.image_url, f"Rain radar {self._range}"
        )
        if overlay is None:
            return self._cached_image

        image, content_type = overlay, "image/png"
        if basemap is not None and self._basemap_spec is not None:
            try:
                image = await self.hass.async_add_executor_job(
                    composite_radar, basemap, overlay, self._basemap_spec
                )
                content_type = "image/jpeg"
            except OSError as err:  # PIL.UnidentifiedImageError is an OSError
                _LOGGER.warning(
                    "Could not draw rain radar %s on its base map: %s", self._range, err
                )
                self._drop_basemap()
                key = (key[0], False)

        self.content_type = content_type
        self._cached_key = key
        self._cached_image = image
        return image


class SingaporeRainRadarAnimationCamera(SingaporeRainRadarCamera):
    """The last hour of NEA rain radar on its base map, as a looping GIF.

    Frames come from the same API call as the still image (``RadarImage.frames``).
    Each frame's overlay is downloaded once and kept while it is in the window, so a
    new poll costs one small download; the GIF is rebuilt only when the set of
    frames changes. Without any base map (downloaded or bundled) there is no
    animation (the last one built, if any, is served).
    """

    _attr_translation_key = "rain_radar_animation"

    def __init__(
        self, coordinator: RadarCoordinator, entry_id: str, radar_range: str
    ) -> None:
        super().__init__(coordinator, entry_id, radar_range)
        self.content_type = "image/gif"
        self._attr_unique_id = f"{entry_id}_rain_radar_animation_{radar_range}"
        self._overlays: dict[datetime, bytes] = {}

    @property
    def available(self) -> bool:
        radar = self._radar
        return super().available and radar is not None and bool(radar.frames)

    @property
    def extra_state_attributes(self) -> dict:
        attrs = super().extra_state_attributes
        radar = self._radar
        frames = radar.frames if radar is not None else []
        attrs["frame_count"] = len(frames)
        attrs["first_frame_timestamp"] = (
            frames[0].timestamp.isoformat() if frames else None
        )
        return attrs

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Return the animated GIF of the frames currently in the window."""
        radar = self._radar
        if radar is None or not radar.frames or self._basemap_spec is None:
            return self._cached_image
        basemap = await self._async_get_basemap()
        if basemap is None:
            return self._cached_image

        wanted = {frame.timestamp for frame in radar.frames}
        self._overlays = {t: b for t, b in self._overlays.items() if t in wanted}
        for frame in radar.frames:
            if frame.timestamp not in self._overlays:
                overlay = await _download_image(
                    self.hass,
                    frame.image_url,
                    f"Rain radar {self._range} {frame.timestamp:%H:%M}",
                )
                if overlay is not None:  # a missing frame is retried next time
                    self._overlays[frame.timestamp] = overlay

        frames = [
            (frame.timestamp, self._overlays[frame.timestamp])
            for frame in radar.frames
            if frame.timestamp in self._overlays
        ]
        if not frames:
            return self._cached_image
        key = tuple(stamp for stamp, _ in frames)
        if key == self._cached_key and self._cached_image is not None:
            return self._cached_image

        try:
            image = await self.hass.async_add_executor_job(
                animate_radar,
                basemap,
                [(f"{stamp.astimezone(SGT):%H:%M}", data) for stamp, data in frames],
                self._basemap_spec,
            )
        except OSError as err:  # PIL.UnidentifiedImageError is an OSError
            _LOGGER.warning("Could not animate rain radar %s: %s", self._range, err)
            # A corrupt frame is dropped so the next request downloads it again.
            self._drop_basemap()
            self._overlays.clear()
            return self._cached_image

        self._cached_key = key
        self._cached_image = image
        return image
