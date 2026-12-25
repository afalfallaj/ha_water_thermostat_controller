"""Tests for WaterThermostatEntity (climate.py)."""
from __future__ import annotations

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ATTR_TEMPERATURE,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import SERVICE_TURN_OFF, SERVICE_TURN_ON
from unittest.mock import AsyncMock

from custom_components.climate_guard_switch.climate import (
    WaterThermostatEntity,
    WaterThermostatExtraStoredData,
    async_setup_entry,
)
from custom_components.climate_guard_switch.const import (
    CONF_COOLER_SWITCH,
    CONF_HEATER_SWITCH,
    CONF_KEEP_ALIVE_INTERVAL_SECONDS,
    CONF_MAX_TEMP,
    CONF_MIN_TEMP,
    CONF_TARGET_TEMP_STEP,
    CONF_TEMPERATURE_SENSOR,
)
from custom_components.climate_guard_switch.coordinator import ClimateGuardCoordinator

from conftest import _ConfigEntry, _HomeAssistant, _State  # type: ignore[import]


def _make_entity(heater: str | None, cooler: str | None) -> tuple[_HomeAssistant, WaterThermostatEntity]:
    hass = _HomeAssistant()
    hass.states.set("sensor.tank", "27.0", {"unit_of_measurement": "°C"})
    if heater:
        hass.states.set(heater, "off")
    if cooler:
        hass.states.set(cooler, "off")

    async def _svc(domain, service, data, blocking=False):
        if domain == "switch":
            hass.states.set(data["entity_id"], "on" if service == SERVICE_TURN_ON else "off")

    hass.services.async_call = AsyncMock(side_effect=_svc)
    entry = _ConfigEntry(
        entry_id="tank_1",
        title="Water Tank",
        data={
            CONF_TEMPERATURE_SENSOR: "sensor.tank",
            CONF_HEATER_SWITCH: heater,
            CONF_COOLER_SWITCH: cooler,
            CONF_MIN_TEMP: 15.0,
            CONF_MAX_TEMP: 55.0,
            CONF_TARGET_TEMP_STEP: 0.5,
            CONF_KEEP_ALIVE_INTERVAL_SECONDS: 30,
        },
    )
    coord = ClimateGuardCoordinator(hass, entry)
    entry.runtime_data = coord
    added = []
    return hass, WaterThermostatEntity(coord)


def test_dynamic_hvac_modes_and_supported_features() -> None:
    _, heat_only = _make_entity("switch.h", None)
    assert heat_only.hvac_modes == [HVACMode.OFF, HVACMode.HEAT]
    assert heat_only.supported_features == (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    _, cool_only = _make_entity(None, "switch.c")
    assert cool_only.hvac_modes == [HVACMode.OFF, HVACMode.COOL]

    _, dual = _make_entity("switch.h", "switch.c")
    assert dual.hvac_modes == [HVACMode.OFF, HVACMode.HEAT, HVACMode.COOL]
    assert dual.unique_id == "tank_1_climate"
    assert dual.native_temperature_unit == "°C"
    assert dual.native_current_temperature == 27.0
    assert dual.native_target_temperature == 30.0
    # Ensure deprecated HA <2026.11 properties are NOT overridden on the class
    assert "temperature_unit" not in WaterThermostatEntity.__dict__
    assert "current_temperature" not in WaterThermostatEntity.__dict__
    assert "target_temperature" not in WaterThermostatEntity.__dict__


async def test_restore_extra_data_and_controls() -> None:
    hass, entity = _make_entity("switch.h", "switch.c")
    entity._mock_last_extra_data = WaterThermostatExtraStoredData(
        hvac_mode="heat",
        target_temperature=32.0,
        demand_active=True,
        heat_last_run=None,
        cool_last_run=None,
        active_run_start=None,
    )
    await entity.async_added_to_hass()
    assert entity.hvac_mode == HVACMode.HEAT
    assert entity.native_target_temperature == 32.0
    assert entity.hvac_action == HVACAction.HEATING
    attrs = entity.extra_state_attributes
    assert attrs["reason"] == "demand"
    assert attrs["blocked_reasons"] == []
    assert "heat_start_at" in attrs
    assert "heat_stop_at" in attrs
    assert "cooldown_remaining_seconds" in attrs
    # Must NOT duplicate native ClimateEntity properties
    for native_key in ("status", "hvac_mode", "hvac_action", "current_temperature", "target_temperature"):
        assert native_key not in attrs

    # Clamps temperature above max_temp
    await entity.async_set_temperature(**{ATTR_TEMPERATURE: 99.0})
    assert entity.native_target_temperature == 55.0

    # Turn off / turn on restores last active mode
    await entity.async_turn_off()
    assert entity.hvac_mode == HVACMode.OFF
    await entity.async_turn_on()
    assert entity.hvac_mode == HVACMode.HEAT

    # set_temperature with optional hvac_mode switches mode cleanly
    await entity.async_set_temperature(**{ATTR_HVAC_MODE: "cool", ATTR_TEMPERATURE: 25.0})
    assert entity.hvac_mode == HVACMode.COOL
    assert entity.native_target_temperature == 25.0

    # Serialization round-trip
    restored = WaterThermostatExtraStoredData.from_dict(entity.extra_restore_state_data.as_dict())
    assert restored is not None
    assert restored.hvac_mode == "cool"
    assert restored.target_temperature == 25.0


async def test_restore_fallback_to_last_state_and_setup_entry() -> None:
    hass, entity = _make_entity("switch.h", None)
    entity._mock_last_state = _State("heat", {ATTR_TEMPERATURE: 35.0})
    await entity.async_added_to_hass()
    assert entity.hvac_mode == HVACMode.HEAT
    assert entity.native_target_temperature == 35.0

    added = []
    await async_setup_entry(hass, entity.coordinator.config_entry, added.extend)
    assert len(added) == 1
    assert isinstance(added[0], WaterThermostatEntity)
