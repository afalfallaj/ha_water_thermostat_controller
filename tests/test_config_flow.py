"""Tests for dynamic 2-or-3-step ConfigFlow and OptionsFlowHandler with grouped sections."""
from __future__ import annotations

import pytest

from homeassistant.const import CONF_NAME
from homeassistant.data_entry_flow import AbortFlow

from custom_components.climate_guard_switch.config_flow import (
    ConfigFlow,
    OptionsFlowHandler,
)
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
    SECTION_GATES,
    SECTION_PROTECTION,
    SECTION_TEMPERATURE_BAND,
    SECTION_THERMOSTAT_LIMITS,
)

from conftest import _ConfigEntry, _HomeAssistant  # type: ignore[import]


def _step1_input(*, is_options: bool = False, **overrides):
    base = {
        CONF_TEMPERATURE_SENSOR: "sensor.water_tank_temperature",
        CONF_HEATER_SWITCH: "switch.water_heater",
        CONF_COOLER_SWITCH: "switch.water_cooler",
        SECTION_THERMOSTAT_LIMITS: {
            CONF_MIN_TEMP: 10.0,
            CONF_MAX_TEMP: 60.0,
            CONF_TARGET_TEMP_STEP: 0.5,
            CONF_KEEP_ALIVE_INTERVAL_SECONDS: 30,
        },
    }
    if not is_options:
        base[CONF_NAME] = "Water Tank"
    for k, v in overrides.items():
        if k in base[SECTION_THERMOSTAT_LIMITS]:
            base[SECTION_THERMOSTAT_LIMITS][k] = v
        else:
            base[k] = v
    return base


def _heat_input(*, is_options=False, gates=None, **overrides):
    prot = {CONF_HEAT_MIN_CYCLE_MINUTES: 5}
    if not is_options:
        prot[CONF_HEAT_RUN_LIMIT_MINUTES] = 10
        prot[CONF_HEAT_COOLDOWN_MINUTES] = 30
    band = {
        CONF_HEAT_START_BELOW_TARGET: 2.0,
        CONF_HEAT_STOP_ABOVE_TARGET: 0.5,
    }
    for k, v in overrides.items():
        if k in band:
            band[k] = v
        else:
            prot[k] = v
    return {
        SECTION_TEMPERATURE_BAND: band,
        SECTION_PROTECTION: prot,
        SECTION_GATES: gates
        if gates is not None
        else {
            CONF_HEAT_SUN_ENTITY: "sun.sun",
            CONF_HEAT_WEATHER_ENTITY: "weather.home",
            CONF_HEAT_ALLOWED_WEATHER_STATES: ["sunny"],
        },
    }


def _cool_input(*, is_options=False, gates=None, **overrides):
    prot = {CONF_COOL_MIN_CYCLE_MINUTES: 5}
    if not is_options:
        prot[CONF_COOL_RUN_LIMIT_MINUTES] = 0
        prot[CONF_COOL_COOLDOWN_MINUTES] = 0
    band = {
        CONF_COOL_START_ABOVE_TARGET: 2.0,
        CONF_COOL_STOP_BELOW_TARGET: 0.5,
    }
    for k, v in overrides.items():
        if k in band:
            band[k] = v
        else:
            prot[k] = v
    return {
        SECTION_TEMPERATURE_BAND: band,
        SECTION_PROTECTION: prot,
        SECTION_GATES: gates if gates is not None else {},
    }


async def test_config_flow_dual_3_steps_and_duplicate_abort() -> None:
    flow = ConfigFlow()
    form1 = await flow.async_step_user()
    assert form1["step_id"] == "user"
    assert form1["last_step"] is False
    assert form1["description_placeholders"]["unit"] == "°C"

    form2 = await flow.async_step_user(_step1_input())
    assert form2["step_id"] == "heating"
    assert form2["last_step"] is False
    assert form2["description_placeholders"]["step_num"] == "2"
    assert form2["description_placeholders"]["total_steps"] == "3"
    assert form2["description_placeholders"]["relay_entity"] == "switch.water_heater"
    assert form2["description_placeholders"]["sample_start_at"] == "28.0"
    assert form2["description_placeholders"]["sample_stop_at"] == "30.5"

    form3 = await flow.async_step_heating(_heat_input())
    assert form3["step_id"] == "cooling"
    assert form3["last_step"] is True
    assert form3["description_placeholders"]["step_num"] == "3"
    assert form3["description_placeholders"]["total_steps"] == "3"
    assert form3["description_placeholders"]["relay_entity"] == "switch.water_cooler"
    assert form3["description_placeholders"]["sample_start_at"] == "32.0"
    assert form3["description_placeholders"]["sample_stop_at"] == "29.5"

    result = await flow.async_step_cooling(_cool_input())
    assert result["type"] == "create_entry"
    assert result["title"] == "Water Tank"
    assert result["data"][CONF_HEAT_SUN_ENTITY] == "sun.sun"
    assert result["data"][CONF_COOL_SUN_ENTITY] is None
    assert result["data"][CONF_COOL_ALLOWED_WEATHER_STATES] == []

    # Collision check catches relays already configured on Step 1
    flow3 = ConfigFlow()
    flow3.hass = flow.hass
    err_form = await flow3.async_step_user(_step1_input())
    assert err_form["errors"][CONF_HEATER_SWITCH] == "relay_already_configured"
    assert err_form["description_placeholders"]["relay_entity"] == "switch.water_heater"


async def test_config_flow_single_channel_2_steps() -> None:
    # Heater-only skips cooling and marks step 2 as last_step=True
    flow_h = ConfigFlow()
    form2 = await flow_h.async_step_user(_step1_input(**{CONF_COOLER_SWITCH: None}))
    assert form2["step_id"] == "heating"
    assert form2["last_step"] is True
    assert form2["description_placeholders"]["step_num"] == "2"
    assert form2["description_placeholders"]["total_steps"] == "2"
    res_h = await flow_h.async_step_heating(_heat_input())
    assert res_h["type"] == "create_entry"
    assert res_h["data"][CONF_COOLER_SWITCH] is None

    # Cooler-only skips heating and marks step 2 as last_step=True
    flow_c = ConfigFlow()
    form2c = await flow_c.async_step_user(_step1_input(**{CONF_HEATER_SWITCH: None}))
    assert form2c["step_id"] == "cooling"
    assert form2c["last_step"] is True
    assert form2c["description_placeholders"]["step_num"] == "2"
    assert form2c["description_placeholders"]["total_steps"] == "2"
    res_c = await flow_c.async_step_cooling(_cool_input())
    assert res_c["type"] == "create_entry"
    assert res_c["data"][CONF_HEATER_SWITCH] is None


async def test_config_flow_validations() -> None:
    flow = ConfigFlow()
    r1 = await flow.async_step_user(
        _step1_input(**{CONF_HEATER_SWITCH: None, CONF_COOLER_SWITCH: None})
    )
    assert r1["errors"]["base"] == "no_relay_configured"

    r2 = await flow.async_step_user(
        _step1_input(**{CONF_HEATER_SWITCH: "switch.same", CONF_COOLER_SWITCH: "switch.same"})
    )
    assert r2["errors"][CONF_COOLER_SWITCH] == "same_heater_and_cooler"

    r3 = await flow.async_step_user(_step1_input(**{CONF_MIN_TEMP: 50.0, CONF_MAX_TEMP: 40.0}))
    assert r3["errors"]["base"] == "invalid_temp_range"

    await flow.async_step_user(_step1_input())
    r4 = await flow.async_step_heating(
        _heat_input(**{CONF_HEAT_RUN_LIMIT_MINUTES: 3, CONF_HEAT_MIN_CYCLE_MINUTES: 5})
    )
    assert r4["errors"]["base"] == "run_limit_below_min_cycle"


async def test_options_flow_preserves_live_number_values_and_clears_gates() -> None:
    hass = _HomeAssistant()
    entry = _ConfigEntry(
        entry_id="e1",
        data={
            CONF_TEMPERATURE_SENSOR: "sensor.water_tank_temperature",
            CONF_HEATER_SWITCH: "switch.water_heater",
            CONF_COOLER_SWITCH: "switch.water_cooler",
            CONF_MIN_TEMP: 10.0,
            CONF_MAX_TEMP: 60.0,
            CONF_TARGET_TEMP_STEP: 0.5,
            CONF_KEEP_ALIVE_INTERVAL_SECONDS: 30,
            CONF_HEAT_START_BELOW_TARGET: 2.0,
            CONF_HEAT_STOP_ABOVE_TARGET: 0.5,
            CONF_HEAT_MIN_CYCLE_MINUTES: 5,
            CONF_HEAT_RUN_LIMIT_MINUTES: 10,
            CONF_HEAT_COOLDOWN_MINUTES: 30,
            CONF_HEAT_SUN_ENTITY: "sun.sun",
            CONF_HEAT_WEATHER_ENTITY: "weather.home",
            CONF_HEAT_ALLOWED_WEATHER_STATES: ["sunny"],
        },
        options={
            CONF_HEAT_RUN_LIMIT_MINUTES: 15,  # adjusted live by number slider
            CONF_HEAT_COOLDOWN_MINUTES: 25,
        },
    )
    hass.config_entries._entries.append(entry)

    flow = OptionsFlowHandler()
    flow.hass = hass
    flow.config_entry = entry

    form2 = await flow.async_step_init(_step1_input(is_options=True))
    assert form2["step_id"] == "heating"
    assert form2["last_step"] is False

    # Rejects min_cycle > existing live run_limit (15)
    bad = await flow.async_step_heating(
        _heat_input(is_options=True, **{CONF_HEAT_MIN_CYCLE_MINUTES: 20})
    )
    assert bad["errors"]["base"] == "run_limit_below_min_cycle"

    # Clear optional gates and proceed to cooling
    form3 = await flow.async_step_heating(_heat_input(is_options=True, gates={}))
    assert form3["step_id"] == "cooling"
    assert form3["last_step"] is True

    res = await flow.async_step_cooling(_cool_input(is_options=True))
    assert res["type"] == "create_entry"
    # Live number slider values preserved!
    assert res["data"][CONF_HEAT_RUN_LIMIT_MINUTES] == 15
    assert res["data"][CONF_HEAT_COOLDOWN_MINUTES] == 25
    # Cleared gates explicitly nulled out!
    assert res["data"][CONF_HEAT_SUN_ENTITY] is None
    assert res["data"][CONF_HEAT_WEATHER_ENTITY] is None
    assert res["data"][CONF_HEAT_ALLOWED_WEATHER_STATES] == []


async def test_unique_id_abort_direct() -> None:
    flow = ConfigFlow()
    flow._data = {
        CONF_NAME: "Tank",
        CONF_TEMPERATURE_SENSOR: "sensor.t",
        CONF_HEATER_SWITCH: "switch.h",
        CONF_COOLER_SWITCH: None,
    }
    entry = _ConfigEntry(unique_id="sensor.t__switch.h__")
    flow.hass.config_entries._entries.append(entry)
    with pytest.raises(AbortFlow, match="already_configured"):
        await flow._async_finish()
