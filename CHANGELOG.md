# Changelog

All notable changes to this project will be documented in this file.

---

## [v1.0.3] - 2026-12-25

### Refactoring
* refactor: move reason and timing attributes to climate entity and drop status/reason sensors

## [v1.0.2] - 2026-12-25

### Features
* Unified single-device guarded Water Thermostat Controller (`climate`, live `number` duration sliders, split `status` phase + `reason` enum sensors, and LTS chart sensors)
* Unambiguous per-channel Start/Stop temperature bands, minimum cycle duration, run limits, cooldowns, break-before-make interlock, smart keep-alive, and fail-closed Sun/Weather gates
* HA 2026.11+ native climate properties (`native_temperature_unit`, `native_current_temperature`, `native_target_temperature`) and grouped multi-step Config/Options flows
