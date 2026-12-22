"""SP Group e-account protocol layer (no Home Assistant imports).

Vendored from maci0/home-assistant-sp (https://github.com/maci0/home-assistant-sp)
by Marcel W. Wysocki, MIT licensed (see LICENSE in this directory). It talks to
the same Auth0 + Jarvis + Njord APIs as the SP Group app and turns the replies
into sensor specs and Energy statistics. Local changes, kept minimal so upstream
fixes can be pulled in:

- ``const.DOMAIN`` is ``singapore`` (recorder statistics must use the
  integration domain as their source).
- ``history.external_statistic_id`` folds a premise id to the characters the
  recorder accepts.
- The executor thread name prefix.
- ``PeriodReading.peer_average`` / ``peer_efficient``: ``_parse_utility``
  keeps each billed period's ``peer_comparison`` (similar homes) instead of
  dropping it.
- ``_fetch_usage_with`` reads the AMI slots whenever no electricity was billed
  (upstream only did when nothing at all was billed), so a premise with billed
  water but electricity from an Open Electricity Market retailer keeps its
  electricity.
- A service the account doesn't have (Eva EV charging, Frosty district cooling)
  is asked again once a day instead of on every poll, and logged once (Eva) or
  at debug (Frosty) instead of at warning each time.

The Home Assistant glue lives one level up in ``sp_account_coordinator.py``,
``sp_account_sensor.py`` and ``config_flow.py``.
"""
