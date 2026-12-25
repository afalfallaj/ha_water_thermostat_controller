# Water Thermostat Controller

A minimalist, single-device Home Assistant custom integration for guarded water tank heating and cooling. It combines thermostat control, relay safety limits, environmental gates, and long-term-statistics chart sensors into **one device** — no virtual proxy switches or separate thermostat helper required.

> Internal domain remains `climate_guard_switch` for seamless HACS repository compatibility.

## Features

- **Unified Single-Device Thermostat (`climate.*`)**:
  - Supports **heater-only**, **cooler-only**, or **dual heater + cooler** setups with dynamic `HVACMode` (`off`, `heat`, `cool`).
  - `supported_features`: `TARGET_TEMPERATURE | TURN_ON | TURN_OFF` (no presets, schedules, or extra clutter).
  - **Truthful `hvac_action`**: reports `heating` or `cooling` **only** when the controller is active **and** the physical relay is actually `on`.
  - **Break-before-make interlock**: guarantees heater and cooler relays can never run simultaneously.

- **Unambiguous Start/Stop Limits (Latched Schmitt Trigger)**:
  - Heating: **Start heating below target** (default `2.0 °C`) & **Stop heating above target** (default `0.5 °C`).
  - Cooling: **Start cooling above target** (default `2.0 °C`) & **Stop cooling below target** (default `0.5 °C`).
  - Double-zero guard prevents relay chatter if both offsets are set to `0`.

- **Layered Protection & Live Controls**:
  - **Per-channel Run Limit (`number.*`)**: maximum continuous runtime (default `10 min` heat, `0` cool). Live-adjustable with **zero reload**.
  - **Per-channel Cooldown (`number.*`)**: rest period after stopping (default `30 min` heat, `0` cool). Live-adjustable with **zero reload**. Raising heat target or lowering cool target bypasses cooldown once.
  - **Per-channel Minimum Cycle Duration**: minimum ON/OFF time (default `5 min`, `0 = off`). Safety stops (`off`, mode change, sensor/relay unavailable) and **Run Limit** always override minimum ON time.
  - **Keep-Alive Interval**: periodically refreshes `turn_on` on the active relay (default `30 s`) so hardware auto-off timers (e.g., Shelly `auto_off`) only trip if Home Assistant crashes. Inactive relays are only sent `turn_off` when drifted ON, unconfirmed, or `assumed_state`.

- **Fail-Closed Environmental Gates**:
  - Optional per-channel **Sun** (`above_horizon`) and **Weather** condition allow-list inside a collapsible **Environmental gates** section. Unavailable/unknown states fail closed.

- **Long-Term Statistics (LTS) Chart Sensors**:
  - `sensor.<name>_status` (pure phase enum: `off`, `idle`, `heating`, `cooling` + structured attributes)
  - `sensor.<name>_reason` (dedicated reason enum: `demand`, `min_cycle_hold`, `within_band`, `target_reached`, `cooldown`, `min_cycle_wait`, `run_limit_reached`, `sun_below_horizon`, `weather_blocked`, `sun_and_weather_blocked`, `sensor_unavailable`, `relay_unavailable`, `interlock_blocked`, `relay_override_off`)
  - `sensor.<name>_target_temperature` (single target sensor)
  - `sensor.<name>_temperature_while_heating` (if heater configured)
  - `sensor.<name>_temperature_while_cooling` (if cooler configured)

## Entities Created

| Platform | Entity | Notes |
|---|---|---|
| `climate` | `<name>` | Main thermostat (`off` / `heat` / `cool`) |
| `number` | `<name> Heat run limit`, `Heat cooldown` | Created if heater relay is configured; live `entry.options` update |
| `number` | `<name> Cool run limit`, `Cool cooldown` | Created if cooler relay is configured; live `entry.options` update |
| `sensor` | `<name> Status` | Truthful phase enum (`off` / `idle` / `heating` / `cooling`) + attributes |
| `sensor` | `<name> Reason` | Dedicated reason enum (15 values) |
| `sensor` | `<name> Target temperature` | Temperature LTS sensor for charts |
| `sensor` | `<name> Temperature while heating` | Only populated while physical heater relay is `on` |
| `sensor` | `<name> Temperature while cooling` | Only populated while physical cooler relay is `on` |

**10 entities** for dual Heat + Cool, **7 entities** for single-channel setups.

## Configuration

Go to **Settings → Devices & Services → Add Integration → Water Thermostat Controller**:

1. **Step 1 (Core)**: Name, Temperature sensor, Heater/Cooler relay switch(es), Min/Max target temperature, Step, Keep-alive interval.
2. **Step 2 (Heating — skipped if no heater)**: Start below target, Stop above target, Minimum cycle duration, default Run limit/Cooldown, and collapsible Environmental gates.
3. **Step 3 (Cooling — skipped if no cooler)**: Start above target, Stop below target, Minimum cycle duration, default Run limit/Cooldown, and collapsible Environmental gates.

## Disclaimer

*USE AT YOUR OWN RISK.* Always keep hardware-level safety protections (such as relay `auto_off` timers and thermal cutouts) configured independently on your physical device.
