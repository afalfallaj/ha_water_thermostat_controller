# AGENTS.md

Guidance for AI coding agents working in this repository.

## What this is

**Water Thermostat Controller** (`custom_components/climate_guard_switch`, internal domain `climate_guard_switch`) is a Home Assistant custom integration distributed via HACS. It provides a single-device guarded water thermostat combining `climate.*` control, per-channel safety timers (`run_limit`, `cooldown`, `min_cycle`, `keep_alive`), break-before-make relay interlocking, optional fail-closed Sun/Weather gates, live `number.*` limit sliders, and read-only LTS chart sensors.

There is no migration code inside the integration — users migrate manually via the HA UI.

## Architecture

Everything for one configured device flows through a single `ClimateGuardCoordinator` (`coordinator.py`), a `DataUpdateCoordinator` with `update_interval=None` stored on `entry.runtime_data`:

- `climate.py` — `WaterThermostatEntity` (`CoordinatorEntity`, `ClimateEntity`, `RestoreEntity`) using HA 2026.11+ `native_temperature_unit` / `native_current_temperature` / `native_target_temperature`, `TARGET_TEMPERATURE | TURN_ON | TURN_OFF`, dynamic `HVACMode` (`OFF` + `HEAT` if heater + `COOL` if cooler), truthful `hvac_action` (active **and** physical relay ON), and `WaterThermostatExtraStoredData`.
- `number.py` — `ThermostatLimitNumber` entities (`EntityCategory.CONFIG`, `NumberDeviceClass.DURATION`) for `heat_run_limit`, `heat_cooldown`, `cool_run_limit`, `cool_cooldown`. Writes directly to `entry.options` with **zero reload** and calls `await coordinator.async_notify_options_changed()` so active timers reschedule live.
- `sensor.py` — `ThermostatStatusSensor` (pure phase `ENUM`: `off`/`idle`/`heating`/`cooling` + structured attributes), `ThermostatReasonSensor` (dedicated 15-value `ENUM`), `HistoryTargetTemperatureSensor` (single LTS target sensor), and per-channel `HistoryTraceSensor` (`temperature_while_heating` / `temperature_while_cooling`, following physical relay state).
- `history.py` — shared pure helpers (`device_info`, `entry_config`, `parse_numeric`, `read_temperature`, `is_relay_available`, `is_relay_on`, `compute_trace_temperature`).
- `config_flow.py` — `VERSION = 1` dynamic 2-or-3-step wizard (`user`/`init` → `heating` → `cooling`) with grouped `section()` cards (`thermostat_limits`, `temperature_band`, `protection`, collapsible `gates`), `last_step` navigation, Markdown band previews via `description_placeholders`, cross-entry relay collision validation, and `run_limit_below_min_cycle` check. `OptionsFlowHandler` extends `OptionsFlowWithReload` and merges onto existing `entry.options` so live `number.*` slider values survive Options saves untouched.
- `__init__.py` — creates the coordinator, prunes orphaned channel entities from `entity_registry` when a relay is removed in Options, forwards `PLATFORMS = [CLIMATE, NUMBER, SENSOR]`, and shuts down cleanly on unload. **Do NOT register an `entry.add_update_listener`** (`OptionsFlowWithReload` forbids it and reloading would wipe in-progress runs on every slider tweak).
- `diagnostics.py` — redacts `heater_switch`, `cooler_switch`, and `unique_id`; returns explicit serializable snapshots.

### Control-loop rules (`coordinator.py`)

- All evaluations, mode changes, target changes, timer callbacks, keep-alive ticks, options updates, and shutdown are serialized under `self._eval_lock`.
- Independent `ChannelState` for `heat` and `cool`; latched Schmitt-trigger `demand_active` decoupled from physical relay state (preserved across brief sensor blips and cooldown rests; cleared on mode switch).
- Break-before-make interlock: `_async_start_channel` turns off the opposite relay (`blocking=True`) first and aborts starting if turning it off fails.
- 4 orthogonal timers: `keep_alive`, `run_limit` (ALWAYS overrides `min_cycle`; sets `run_limit_locked` if `cooldown == 0 and min_cycle == 0`), `min_cycle` (Min-ON hold & Min-OFF rest), `cooldown` (bypassed ONLY by moving setpoint toward demand; never bypasses `min_cycle` Min-OFF or gates).
- 10-step evaluation priority: OFF → sensor unavailable → active relay unavailable → run limit → update demand & gates → active hold/stop → idle/gate block → `run_limit_locked` → cooldown/min-off → interlock + start.

## Translations

`custom_components/climate_guard_switch/strings.json` and `custom_components/climate_guard_switch/translations/en.json` **must stay byte-for-byte identical**. `tests/test_translations.py` enforces sync and complete coverage (including `sections.gates`, errors, aborts, and entity names).

## Testing

Tests use `pytest` + `pytest-asyncio` + `voluptuous` with `homeassistant` stubbed in `tests/conftest.py`.

```bash
.venv/bin/pytest -v
```

## Releases

`.github/workflows/tag_and_release.yml` owns version bumps via Conventional Commits. **Never hand-edit `manifest.json`'s `version` field.**
