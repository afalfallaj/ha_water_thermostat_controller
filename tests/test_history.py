"""Tests for history helpers and LTS chart sensors."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass

from custom_components.climate_guard_switch.const import (
    ALL_REASON_VALUES,
    ALL_STATUS_VALUES,
    CONF_COOLER_SWITCH,
    CONF_HEATER_SWITCH,
    CONF_TEMPERATURE_SENSOR,
)
from custom_components.climate_guard_switch.coordinator import ClimateGuardCoordinator
from custom_components.climate_guard_switch.history import (
    compute_trace_temperature,
    parse_numeric,
    read_temperature,
)
from custom_components.climate_guard_switch.sensor import (
    HistoryTargetTemperatureSensor,
    HistoryTraceSensor,
    ThermostatReasonSensor,
    ThermostatStatusSensor,
    _chart_sensors,
    async_setup_entry,
)

from conftest import _ConfigEntry, _HomeAssistant  # type: ignore[import]


def test_parse_numeric_rejects_bad_values() -> None:
    assert parse_numeric("27.5") == 27.5
    assert parse_numeric(30) == 30.0
    assert parse_numeric(True) is None
    assert parse_numeric("unavailable") is None
    assert parse_numeric("unknown") is None
    assert parse_numeric("nan") is None
    assert parse_numeric("inf") is None
    assert parse_numeric(None) is None


def test_read_temperature_unit_conversion_and_invalid_unit() -> None:
    hass = _HomeAssistant()
    hass.config.units.temperature_unit = "°C"

    hass.states.set("sensor.f", "86", {"unit_of_measurement": "°F"})
    assert round(read_temperature(hass, "sensor.f"), 2) == 30.0

    hass.states.set("sensor.k", "300.15", {"unit_of_measurement": "K"})
    assert round(read_temperature(hass, "sensor.k"), 2) == 27.0

    hass.states.set("sensor.bad", "25", {"unit_of_measurement": "psi"})
    assert read_temperature(hass, "sensor.bad") is None

    hass.states.set("sensor.off", "unavailable", {"unit_of_measurement": "°C"})
    assert read_temperature(hass, "sensor.off") is None


def test_compute_trace_temperature_follows_physical_relay() -> None:
    hass = _HomeAssistant()
    hass.states.set("sensor.tank", "28.44", {"unit_of_measurement": "°C"})
    hass.states.set("switch.h", "off")
    assert compute_trace_temperature(hass, "switch.h", "sensor.tank") is None

    hass.states.set("switch.h", "on")
    assert compute_trace_temperature(hass, "switch.h", "sensor.tank") == 28.4

    hass.states.set("sensor.tank", "unavailable", {"unit_of_measurement": "°C"})
    assert compute_trace_temperature(hass, "switch.h", "sensor.tank") is None


async def test_chart_sensors_single_target_and_per_channel_traces() -> None:
    hass = _HomeAssistant()
    hass.states.set("sensor.tank", "29.2", {"unit_of_measurement": "°C"})
    hass.states.set("switch.h", "on")
    hass.states.set("switch.c", "off")
    entry = _ConfigEntry(
        entry_id="e1",
        data={
            CONF_TEMPERATURE_SENSOR: "sensor.tank",
            CONF_HEATER_SWITCH: "switch.h",
            CONF_COOLER_SWITCH: "switch.c",
        },
    )
    coord = ClimateGuardCoordinator(hass, entry)
    coord.target_temperature = 30.0
    sensors = _chart_sensors(coord, entry)

    assert len(sensors) == 3
    by_key = {s._attr_translation_key: s for s in sensors}
    assert set(by_key) == {
        "target_temperature",
        "temperature_while_heating",
        "temperature_while_cooling",
    }

    target_sensor = by_key["target_temperature"]
    assert isinstance(target_sensor, HistoryTargetTemperatureSensor)
    target_sensor.hass = hass
    assert target_sensor.native_value == 30.0

    heat_trace = by_key["temperature_while_heating"]
    cool_trace = by_key["temperature_while_cooling"]
    assert isinstance(heat_trace, HistoryTraceSensor)
    assert isinstance(cool_trace, HistoryTraceSensor)
    heat_trace.hass = hass
    cool_trace.hass = hass

    await heat_trace.async_added_to_hass()
    await cool_trace.async_added_to_hass()
    assert heat_trace._attr_native_value == 29.2
    assert cool_trace._attr_native_value is None

    # Physical relay change updates trace sensor
    hass.states.set("switch.h", "off", fire_event=True)
    assert heat_trace._attr_native_value is None


async def test_status_and_reason_sensors_enum_and_setup_entry() -> None:
    hass = _HomeAssistant()
    entry = _ConfigEntry(
        entry_id="e1",
        data={
            CONF_TEMPERATURE_SENSOR: "sensor.tank",
            CONF_HEATER_SWITCH: "switch.h",
            CONF_COOLER_SWITCH: "switch.c",
        },
    )
    coord = ClimateGuardCoordinator(hass, entry)
    entry.runtime_data = coord

    status_sensor = ThermostatStatusSensor(coord, entry)
    assert status_sensor._attr_device_class == SensorDeviceClass.ENUM
    assert status_sensor._attr_options == list(ALL_STATUS_VALUES)
    assert len(status_sensor._attr_options) == 4

    reason_sensor = ThermostatReasonSensor(coord, entry)
    assert reason_sensor._attr_device_class == SensorDeviceClass.ENUM
    assert reason_sensor._attr_options == list(ALL_REASON_VALUES)
    assert len(reason_sensor._attr_options) == 15

    added = []
    await async_setup_entry(hass, entry, added.extend)
    assert len(added) == 5
    keys = {s._attr_translation_key for s in added}
    assert keys == {
        "status",
        "reason",
        "target_temperature",
        "temperature_while_heating",
        "temperature_while_cooling",
    }
