"""Tests for redacted diagnostics output (diagnostics.py)."""
from __future__ import annotations

from custom_components.climate_guard_switch.const import (
    CONF_COOLER_SWITCH,
    CONF_HEAT_SUN_ENTITY,
    CONF_HEATER_SWITCH,
    CONF_TEMPERATURE_SENSOR,
)
from custom_components.climate_guard_switch.coordinator import ClimateGuardCoordinator
from custom_components.climate_guard_switch.diagnostics import async_get_config_entry_diagnostics

from conftest import _ConfigEntry, _HomeAssistant  # type: ignore[import]


async def test_diagnostics_redacts_relays_and_unique_id() -> None:
    hass = _HomeAssistant()
    hass.states.set("sensor.tank", "29.5", {"unit_of_measurement": "°C"})
    hass.states.set("sun.sun", "above_horizon")
    entry = _ConfigEntry(
        entry_id="e1",
        title="Water Tank",
        unique_id="secret_uid",
        data={
            CONF_TEMPERATURE_SENSOR: "sensor.tank",
            CONF_HEATER_SWITCH: "switch.secret_heater",
            CONF_COOLER_SWITCH: "switch.secret_cooler",
            CONF_HEAT_SUN_ENTITY: "sun.sun",
        },
    )
    entry.runtime_data = ClimateGuardCoordinator(hass, entry)

    diag = await async_get_config_entry_diagnostics(hass, entry)

    assert diag["entry"]["title"] == "Water Tank"
    assert diag["entry"]["unique_id"] == "**REDACTED**"
    assert diag["entry"]["data"][CONF_HEATER_SWITCH] == "**REDACTED**"
    assert diag["entry"]["data"][CONF_COOLER_SWITCH] == "**REDACTED**"
    assert diag["related_states"]["heater_switch"] == "**REDACTED**"
    assert diag["related_states"]["cooler_switch"] == "**REDACTED**"
    assert diag["related_states"]["temperature_sensor"]["state"] == "29.5"
    assert diag["related_states"]["heat_sun_entity"]["state"] == "above_horizon"
    assert "active_relay" not in diag["coordinator"]
    assert "channels" in diag["coordinator"]
    assert "heat" in diag["coordinator"]["channels"]
    assert "cool" in diag["coordinator"]["channels"]
