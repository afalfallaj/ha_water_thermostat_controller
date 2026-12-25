"""Tests for live-adjustable ThermostatLimitNumber entities (number.py)."""
from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass
from homeassistant.const import EntityCategory

from custom_components.climate_guard_switch.const import (
    CONF_COOL_COOLDOWN_MINUTES,
    CONF_COOL_RUN_LIMIT_MINUTES,
    CONF_COOLER_SWITCH,
    CONF_HEAT_COOLDOWN_MINUTES,
    CONF_HEAT_RUN_LIMIT_MINUTES,
    CONF_HEATER_SWITCH,
    CONF_TEMPERATURE_SENSOR,
)
from custom_components.climate_guard_switch.coordinator import ClimateGuardCoordinator
from custom_components.climate_guard_switch.number import async_setup_entry

from conftest import _ConfigEntry, _HomeAssistant  # type: ignore[import]


async def test_dynamic_number_entity_counts() -> None:
    hass = _HomeAssistant()
    for heater, cooler, expected_count in (
        ("switch.h", None, 2),
        (None, "switch.c", 2),
        ("switch.h", "switch.c", 4),
    ):
        entry = _ConfigEntry(
            entry_id="e1",
            data={
                CONF_TEMPERATURE_SENSOR: "sensor.t",
                CONF_HEATER_SWITCH: heater,
                CONF_COOLER_SWITCH: cooler,
            },
        )
        entry.runtime_data = ClimateGuardCoordinator(hass, entry)
        added = []
        await async_setup_entry(hass, entry, added.extend)
        assert len(added) == expected_count
        assert all(ent._attr_entity_category == EntityCategory.CONFIG for ent in added)
        assert all(ent._attr_device_class == NumberDeviceClass.DURATION for ent in added)


async def test_set_native_value_updates_options_without_reload() -> None:
    hass = _HomeAssistant()
    entry = _ConfigEntry(
        entry_id="e1",
        data={
            CONF_TEMPERATURE_SENSOR: "sensor.t",
            CONF_HEATER_SWITCH: "switch.h",
            CONF_COOLER_SWITCH: "switch.c",
            CONF_HEAT_RUN_LIMIT_MINUTES: 10,
            CONF_HEAT_COOLDOWN_MINUTES: 30,
            CONF_COOL_RUN_LIMIT_MINUTES: 0,
            CONF_COOL_COOLDOWN_MINUTES: 0,
        },
        options={CONF_HEAT_COOLDOWN_MINUTES: 20},
    )
    coord = ClimateGuardCoordinator(hass, entry)
    entry.runtime_data = coord
    hass.config_entries._entries.append(entry)

    added = []
    await async_setup_entry(hass, entry, added.extend)
    by_key = {ent._attr_translation_key: ent for ent in added}

    assert by_key["heat_run_limit"].native_value == 10.0
    assert by_key["heat_cooldown"].native_value == 20.0

    await by_key["heat_run_limit"].async_set_native_value(15)
    assert entry.options[CONF_HEAT_RUN_LIMIT_MINUTES] == 15
    assert entry.options[CONF_HEAT_COOLDOWN_MINUTES] == 20
    assert by_key["heat_run_limit"].native_value == 15.0
    assert by_key["heat_run_limit"].state_writes >= 1
