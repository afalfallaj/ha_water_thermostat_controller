## Water Thermostat Controller

A minimalist, single-device guarded water thermostat for Home Assistant. Replaces separate thermostat + proxy guard switches with one clean device.

### What it does:
- Controls a heater relay, a cooler relay, or both from a single `climate.*` entity with break-before-make interlock
- Uses clear per-channel **Start/Stop temperature offsets** relative to the target (no confusing cold/hot tolerances)
- Enforces **Run Limit**, **Cooldown**, and **Minimum Cycle Duration** per channel, with Run Limit & Cooldown adjustable live from `number.*` sliders (zero reload)
- Runs a smart **Keep-Alive** pulse to keep hardware auto-off timers alive only while active (zero idle spam)
- Supports optional fail-closed **Sun** and **Weather** gates per channel
- Includes read-only **LTS chart sensors** (`Target temperature`, `Temperature while heating/cooling`)

### Requirements:
- A temperature sensor (`sensor.*`) and at least one relay switch (`switch.*`)
- Home Assistant 2025.8.0 or newer
