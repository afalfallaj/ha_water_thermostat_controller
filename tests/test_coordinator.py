"""Comprehensive unit tests for ClimateGuardCoordinator control loop & safety rules."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock

import pytest

from homeassistant.components.climate import HVACAction, HVACMode
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, SERVICE_TURN_OFF, SERVICE_TURN_ON

from custom_components.climate_guard_switch.const import (
    CONF_COOL_ALLOWED_WEATHER_STATES,
    CONF_COOL_COOLDOWN_MINUTES,
    CONF_COOL_MIN_CYCLE_MINUTES,
    CONF_COOL_RUN_LIMIT_MINUTES,
    CONF_COOL_START_ABOVE_TARGET,
    CONF_COOL_STOP_BELOW_TARGET,
    CONF_COOL_SUN_ENTITY,
    CONF_COOL_WEATHER_ENTITY,
    CONF_COOLER_SWITCH,
    CONF_HEAT_ALLOWED_WEATHER_STATES,
    CONF_HEAT_COOLDOWN_MINUTES,
    CONF_HEAT_MIN_CYCLE_MINUTES,
    CONF_HEAT_RUN_LIMIT_MINUTES,
    CONF_HEAT_START_BELOW_TARGET,
    CONF_HEAT_STOP_ABOVE_TARGET,
    CONF_HEAT_SUN_ENTITY,
    CONF_HEAT_WEATHER_ENTITY,
    CONF_HEATER_SWITCH,
    CONF_KEEP_ALIVE_INTERVAL_SECONDS,
    CONF_MAX_TEMP,
    CONF_MIN_TEMP,
    CONF_TARGET_TEMP_STEP,
    CONF_TEMPERATURE_SENSOR,
    REASON_COOLDOWN,
    REASON_DEMAND,
    REASON_INTERLOCK_BLOCKED,
    REASON_MIN_CYCLE_HOLD,
    REASON_MIN_CYCLE_WAIT,
    REASON_OFF,
    REASON_RELAY_OVERRIDE_OFF,
    REASON_RUN_LIMIT_REACHED,
    REASON_SENSOR_UNAVAILABLE,
    REASON_SUN_AND_WEATHER_BLOCKED,
    REASON_SUN_BELOW_HORIZON,
    REASON_TARGET_REACHED,
    REASON_WEATHER_BLOCKED,
    REASON_WITHIN_BAND,
)
from custom_components.climate_guard_switch.coordinator import ClimateGuardCoordinator

from conftest import (  # type: ignore[import]
    CLOCK,
    INTERVAL_TIMERS,
    SCHEDULED_TIMERS,
    _ConfigEntry,
    _HomeAssistant,
)

TEMP_SENSOR = "sensor.water_tank_temperature"
HEATER = "switch.water_heater"
COOLER = "switch.water_cooler"
SUN = "sun.sun"
WEATHER = "weather.home"


def _make_hass_and_coordinator(
    overrides: dict | None = None,
    *,
    options: dict | None = None,
    initial_temp: str = "30.0",
    sun_state: str = "above_horizon",
    weather_state: str = "sunny",
    heater_state: str = "off",
    cooler_state: str = "off",
    is_running: bool = True,
) -> tuple[_HomeAssistant, _ConfigEntry, ClimateGuardCoordinator]:
    hass = _HomeAssistant()
    hass.is_running = is_running
    hass.states.set(TEMP_SENSOR, initial_temp, {"unit_of_measurement": "°C"})
    hass.states.set(HEATER, heater_state)
    hass.states.set(COOLER, cooler_state)
    hass.states.set(SUN, sun_state)
    hass.states.set(WEATHER, weather_state)

    # Mirror switch service calls onto the fake state machine so truthful hvac_action works
    async def _fake_service_call(domain, service, data, blocking=False):
        if domain == "switch" and "entity_id" in data:
            eid = data["entity_id"]
            if service == SERVICE_TURN_ON:
                hass.states.set(eid, "on")
            elif service == SERVICE_TURN_OFF:
                hass.states.set(eid, "off")

    hass.services.async_call = AsyncMock(side_effect=_fake_service_call)

    data = {
        CONF_TEMPERATURE_SENSOR: TEMP_SENSOR,
        CONF_HEATER_SWITCH: HEATER,
        CONF_COOLER_SWITCH: COOLER,
        CONF_MIN_TEMP: 10.0,
        CONF_MAX_TEMP: 60.0,
        CONF_TARGET_TEMP_STEP: 0.5,
        CONF_KEEP_ALIVE_INTERVAL_SECONDS: 30,
        CONF_HEAT_START_BELOW_TARGET: 2.0,
        CONF_HEAT_STOP_ABOVE_TARGET: 0.5,
        CONF_HEAT_MIN_CYCLE_MINUTES: 5,
        CONF_HEAT_RUN_LIMIT_MINUTES: 10,
        CONF_HEAT_COOLDOWN_MINUTES: 30,
        CONF_HEAT_SUN_ENTITY: None,
        CONF_HEAT_WEATHER_ENTITY: None,
        CONF_HEAT_ALLOWED_WEATHER_STATES: [],
        CONF_COOL_START_ABOVE_TARGET: 2.0,
        CONF_COOL_STOP_BELOW_TARGET: 0.5,
        CONF_COOL_MIN_CYCLE_MINUTES: 5,
        CONF_COOL_RUN_LIMIT_MINUTES: 0,
        CONF_COOL_COOLDOWN_MINUTES: 0,
        CONF_COOL_SUN_ENTITY: None,
        CONF_COOL_WEATHER_ENTITY: None,
        CONF_COOL_ALLOWED_WEATHER_STATES: [],
    }
    if overrides:
        data.update(overrides)
    entry = _ConfigEntry(data=data, options=options or {})
    coordinator = ClimateGuardCoordinator(hass, entry)
    return hass, entry, coordinator


def _switch_calls(hass: _HomeAssistant) -> list[tuple[str, str]]:
    return [
        (call.args[1], call.args[2]["entity_id"])
        for call in hass.services.async_call.call_args_list
        if call.args[0] == "switch"
    ]


async def _fire_next_timer(hass: _HomeAssistant) -> None:
    active = [t for t in SCHEDULED_TIMERS if not t.cancelled and not t.fired]
    assert active, "Expected at least one active scheduled timer"
    active[-1].fire()
    await hass.async_block_till_done()


async def test_heat_asymmetric_schmitt_trigger_and_deadband() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(initial_temp="29.0")
    await coord.async_restore_and_start({"hvac_mode": "heat", "target_temperature": 30.0})

    # Start threshold = 28.0, Stop threshold = 30.5; 29.0 is in deadband -> IDLE / within_band
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_WITHIN_BAND
    assert coord.hvac_action == HVACAction.IDLE
    assert not coord.demand_active

    # Drop to 28.0 -> starts heating
    hass.states.set(TEMP_SENSOR, "28.0", {"unit_of_measurement": "°C"}, fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.HEATING
    assert coord.reason == REASON_DEMAND
    assert coord.hvac_action == HVACAction.HEATING
    assert coord.demand_active
    assert hass.states.get(HEATER).state == "on"

    # Rise to 30.0 (still below 30.5) -> stays heating
    hass.states.set(TEMP_SENSOR, "30.0", {"unit_of_measurement": "°C"}, fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.HEATING
    assert coord.reason == REASON_DEMAND
    assert coord.demand_active

    # Advance past min_cycle (5m) and hit 30.5 -> stops heating / target_reached
    CLOCK.advance(301)
    hass.states.set(TEMP_SENSOR, "30.5", {"unit_of_measurement": "°C"}, fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_TARGET_REACHED
    assert coord.hvac_action == HVACAction.IDLE
    assert not coord.demand_active
    assert hass.states.get(HEATER).state == "off"


async def test_cool_asymmetric_schmitt_trigger() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(initial_temp="31.0")
    await coord.async_restore_and_start({"hvac_mode": "cool", "target_temperature": 30.0})

    # Start = 32.0, Stop = 29.5
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_WITHIN_BAND
    hass.states.set(TEMP_SENSOR, "32.0", {"unit_of_measurement": "°C"}, fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.COOLING
    assert coord.reason == REASON_DEMAND
    assert coord.hvac_action == HVACAction.COOLING

    CLOCK.advance(301)
    hass.states.set(TEMP_SENSOR, "29.5", {"unit_of_measurement": "°C"}, fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_TARGET_REACHED
    assert hass.states.get(COOLER).state == "off"


async def test_double_zero_guard_strict_inequality() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(
        overrides={CONF_HEAT_START_BELOW_TARGET: 0.0, CONF_HEAT_STOP_ABOVE_TARGET: 0.0},
        initial_temp="30.0",
    )
    await coord.async_restore_and_start({"hvac_mode": "heat", "target_temperature": 30.0})
    # Exact equality must NOT start heating when start_at == stop_at
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_TARGET_REACHED
    assert not coord.demand_active

    hass.states.set(TEMP_SENSOR, "29.9", {"unit_of_measurement": "°C"}, fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.HEATING
    assert coord.reason == REASON_DEMAND


async def test_run_limit_overrides_min_cycle_and_resumes_after_cooldown() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(
        overrides={
            CONF_HEAT_RUN_LIMIT_MINUTES: 4,
            CONF_HEAT_MIN_CYCLE_MINUTES: 5,
            CONF_HEAT_COOLDOWN_MINUTES: 10,
        },
        initial_temp="27.0",
    )
    await coord.async_restore_and_start({"hvac_mode": "heat", "target_temperature": 30.0})
    assert coord.status == HVACAction.HEATING
    assert coord.reason == REASON_DEMAND

    # Hit target at 2m -> held by Min-ON (3m left)
    CLOCK.advance(120)
    hass.states.set(TEMP_SENSOR, "30.5", {"unit_of_measurement": "°C"}, fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.HEATING
    assert coord.reason == REASON_MIN_CYCLE_HOLD
    assert hass.states.get(HEATER).state == "on"

    # Drop back into demand while still holding, then reach 4m run_limit -> MUST override min_cycle!
    hass.states.set(TEMP_SENSOR, "27.5", {"unit_of_measurement": "°C"}, fire_event=True)
    await hass.async_block_till_done()
    CLOCK.advance(120.1)
    await _fire_next_timer(hass)
    assert hass.states.get(HEATER).state == "off"
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_COOLDOWN
    # demand_active preserved across cooldown so it resumes even inside deadband (29.0)!
    assert coord.demand_active

    # Advance past cooldown (10m) with temp in deadband (29.0) -> resumes heating!
    hass.states.set(TEMP_SENSOR, "29.0", {"unit_of_measurement": "°C"})
    CLOCK.advance(601)
    await _fire_next_timer(hass)
    assert coord.status == HVACAction.HEATING
    assert coord.reason == REASON_DEMAND
    assert hass.states.get(HEATER).state == "on"


async def test_zero_rest_run_limit_locked_prevents_bounce() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(
        overrides={
            CONF_HEAT_RUN_LIMIT_MINUTES: 10,
            CONF_HEAT_MIN_CYCLE_MINUTES: 0,
            CONF_HEAT_COOLDOWN_MINUTES: 0,
        },
        initial_temp="27.0",
    )
    await coord.async_restore_and_start({"hvac_mode": "heat", "target_temperature": 30.0})
    assert coord.status == HVACAction.HEATING

    CLOCK.advance(600.1)
    await _fire_next_timer(hass)
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_RUN_LIMIT_REACHED
    assert coord.channels["heat"].run_limit_locked is True
    assert hass.states.get(HEATER).state == "off"

    # Raising target unlocks and restarts
    await coord.async_set_target_temperature(31.0)
    assert coord.status == HVACAction.HEATING
    assert coord.channels["heat"].run_limit_locked is False


async def test_setpoint_bypasses_cooldown_but_not_min_cycle_off() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(
        overrides={
            CONF_HEAT_MIN_CYCLE_MINUTES: 5,
            CONF_HEAT_COOLDOWN_MINUTES: 30,
        },
        initial_temp="27.0",
    )
    await coord.async_restore_and_start({"hvac_mode": "heat", "target_temperature": 30.0})
    assert coord.status == HVACAction.HEATING

    # Stop at 6m due to target reached
    CLOCK.advance(360)
    hass.states.set(TEMP_SENSOR, "30.5", {"unit_of_measurement": "°C"}, fire_event=True)
    await hass.async_block_till_done()
    assert hass.states.get(HEATER).state == "off"

    # 1m later, temp drops below start and user raises target -> bypasses cooldown,
    # STILL held by min_cycle Min-OFF (4m remaining)
    CLOCK.advance(60)
    hass.states.set(TEMP_SENSOR, "27.0", {"unit_of_measurement": "°C"}, fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_COOLDOWN

    await coord.async_set_target_temperature(32.0)
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_MIN_CYCLE_WAIT
    assert coord.data["cooldown_bypassed"] is True
    assert hass.states.get(HEATER).state == "off"

    # After remaining 4m -> starts heating without waiting remaining 25m of cooldown!
    CLOCK.advance(241)
    await _fire_next_timer(hass)
    assert coord.status == HVACAction.HEATING
    assert coord.reason == REASON_DEMAND
    assert hass.states.get(HEATER).state == "on"


async def test_break_before_make_interlock_aborts_if_opposite_off_fails() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(
        initial_temp="27.0",
        cooler_state="on",
    )

    async def _failing_off(domain, service, data, blocking=False):
        if service == SERVICE_TURN_OFF and data["entity_id"] == COOLER:
            raise RuntimeError("shelly unreachable")
        if service == SERVICE_TURN_ON:
            hass.states.set(data["entity_id"], "on")
        elif service == SERVICE_TURN_OFF:
            hass.states.set(data["entity_id"], "off")

    hass.services.async_call = AsyncMock(side_effect=_failing_off)
    await coord.async_restore_and_start({"hvac_mode": "heat", "target_temperature": 30.0})

    # Heater MUST NOT turn on when cooler failed to turn off
    assert hass.states.get(HEATER).state == "off"
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_INTERLOCK_BLOCKED
    assert ("turn_on", HEATER) not in _switch_calls(hass)


async def test_external_opposite_relay_tampering_turned_off() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(initial_temp="27.0")
    await coord.async_restore_and_start({"hvac_mode": "heat", "target_temperature": 30.0})
    assert coord.status == HVACAction.HEATING

    hass.states.set(COOLER, "on", fire_event=True)
    await hass.async_block_till_done()
    assert hass.states.get(COOLER).state == "off"
    assert hass.states.get(HEATER).state == "on"


async def test_mode_switch_stops_departing_channel_immediately() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(initial_temp="27.0")
    await coord.async_restore_and_start({"hvac_mode": "heat", "target_temperature": 30.0})
    assert coord.status == HVACAction.HEATING

    # Even within min_cycle, switching to OFF or COOL must stop heater immediately
    await coord.async_set_hvac_mode(HVACMode.OFF)
    assert coord.status == HVACAction.OFF
    assert coord.reason == REASON_OFF
    assert hass.states.get(HEATER).state == "off"
    assert not coord.demand_active


async def test_fail_closed_sun_and_weather_gates() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(
        overrides={
            CONF_HEAT_SUN_ENTITY: SUN,
            CONF_HEAT_WEATHER_ENTITY: WEATHER,
            CONF_HEAT_ALLOWED_WEATHER_STATES: ["sunny", "partlycloudy"],
        },
        initial_temp="27.0",
        sun_state="below_horizon",
        weather_state="sunny",
    )
    await coord.async_restore_and_start({"hvac_mode": "heat", "target_temperature": 30.0})
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_SUN_BELOW_HORIZON
    assert coord.data["blocked_reasons"] == ["sun"]
    assert coord.data["sun_state"] == "below_horizon"
    assert coord.data["weather_state"] == "sunny"
    assert hass.states.get(HEATER).state == "off"

    # Both sun AND weather blocked -> combined reason + both in blocked_reasons!
    hass.states.set(WEATHER, "rainy", fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_SUN_AND_WEATHER_BLOCKED
    assert coord.data["blocked_reasons"] == ["sun", "weather"]

    # Sun unavailable -> still fails closed with sun + weather
    hass.states.set(SUN, "unavailable", fire_event=True)
    await hass.async_block_till_done()
    assert coord.reason == REASON_SUN_AND_WEATHER_BLOCKED

    # Sun up, weather blocked
    hass.states.set(SUN, "above_horizon", fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_WEATHER_BLOCKED
    assert coord.data["blocked_reasons"] == ["weather"]

    # Weather allowed -> starts
    hass.states.set(WEATHER, "sunny", fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.HEATING
    assert coord.reason == REASON_DEMAND
    assert coord.data["blocked_reasons"] == []


async def test_sensor_unavailable_fails_safe_and_preserves_demand() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(initial_temp="27.0")
    await coord.async_restore_and_start({"hvac_mode": "heat", "target_temperature": 30.0})
    assert coord.status == HVACAction.HEATING
    assert coord.demand_active

    # Sensor drops offline during min_cycle -> stops immediately, keeps demand_active
    hass.states.set(TEMP_SENSOR, "unavailable", {"unit_of_measurement": "°C"}, fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_SENSOR_UNAVAILABLE
    assert hass.states.get(HEATER).state == "off"
    assert coord.demand_active

    # Sensor returns in deadband (29.0) after min_cycle (5m) -> still resting for 30m cooldown
    CLOCK.advance(301)
    hass.states.set(TEMP_SENSOR, "29.0", {"unit_of_measurement": "°C"}, fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_COOLDOWN
    assert coord.demand_active

    # After remaining cooldown (30m total) -> resumes heating even inside deadband!
    CLOCK.advance(1500)
    await _fire_next_timer(hass)
    assert coord.status == HVACAction.HEATING
    assert coord.reason == REASON_DEMAND


async def test_smart_keep_alive_no_idle_spam_and_active_refresh() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(initial_temp="30.0")
    await coord.async_restore_and_start({"hvac_mode": "off", "target_temperature": 30.0})
    assert len(INTERVAL_TIMERS) == 1
    assert INTERVAL_TIMERS[0].interval == timedelta(seconds=30)

    hass.services.async_call.reset_mock()
    INTERVAL_TIMERS[0].tick()
    await hass.async_block_till_done()
    # Both relays confirmed off -> zero service calls!
    assert _switch_calls(hass) == []

    # Assumed-state inactive relay DOES get refreshed off
    hass.states.set(HEATER, "off", {"assumed_state": True})
    INTERVAL_TIMERS[0].tick()
    await hass.async_block_till_done()
    assert _switch_calls(hass) == [("turn_off", HEATER)]

    # Active heating gets turn_on refresh
    hass.states.set(HEATER, "off")
    hass.states.set(TEMP_SENSOR, "27.0", {"unit_of_measurement": "°C"})
    await coord.async_set_hvac_mode(HVACMode.HEAT)
    hass.services.async_call.reset_mock()
    INTERVAL_TIMERS[0].tick()
    await hass.async_block_till_done()
    assert _switch_calls(hass) == [("turn_on", HEATER)]


async def test_truthful_hvac_action_when_relay_flips_off_externally() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(initial_temp="27.0")
    await coord.async_restore_and_start({"hvac_mode": "heat", "target_temperature": 30.0})
    assert coord.hvac_action == HVACAction.HEATING
    assert coord.status == HVACAction.HEATING
    assert coord.reason == REASON_DEMAND

    # External physical flip off while still available -> truthful IDLE + relay_override_off
    hass.services.async_call.reset_mock()
    hass.states.set(HEATER, "off", fire_event=True)
    await hass.async_block_till_done()
    assert coord.hvac_action == HVACAction.IDLE
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_RELAY_OVERRIDE_OFF
    assert _switch_calls(hass) == []

    # Relay flipped back ON -> immediately truthful HEATING + demand again
    hass.states.set(HEATER, "on", fire_event=True)
    await hass.async_block_till_done()
    assert coord.status == HVACAction.HEATING
    assert coord.reason == REASON_DEMAND


async def test_live_options_changed_reschedules_active_run_limit() -> None:
    hass, entry, coord = _make_hass_and_coordinator(
        overrides={CONF_HEAT_RUN_LIMIT_MINUTES: 10},
        initial_temp="27.0",
    )
    await coord.async_restore_and_start({"hvac_mode": "heat", "target_temperature": 30.0})
    assert coord.status == HVACAction.HEATING

    CLOCK.advance(180)  # 3m elapsed
    entry.options = {CONF_HEAT_RUN_LIMIT_MINUTES: 2}
    await coord.async_notify_options_changed()
    assert hass.states.get(HEATER).state == "off"
    assert coord.status == HVACAction.IDLE
    assert coord.reason == REASON_COOLDOWN


async def test_startup_reconciliation_waits_for_ha_started_and_resumes_run_start() -> None:
    hass, _entry, coord = _make_hass_and_coordinator(
        initial_temp="27.0",
        heater_state="on",
        is_running=False,
    )
    started_at = (CLOCK.now() - timedelta(minutes=2)).isoformat()
    await coord.async_restore_and_start(
        {
            "hvac_mode": "heat",
            "target_temperature": 30.0,
            "demand_active": True,
            "active_run_start": started_at,
        }
    )
    # Not reconciled yet because HA hasn't fired STARTED
    assert coord.channels["heat"].is_active is False

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert coord.channels["heat"].is_active is True
    assert coord.status == HVACAction.HEATING

    # Shutdown cancels timers and turns off active relay
    await coord.async_shutdown()
    assert hass.states.get(HEATER).state == "off"
    assert all(t.cancelled for t in INTERVAL_TIMERS)
