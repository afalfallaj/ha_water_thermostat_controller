"""Tests for integration setup, unload, and stale entity pruning (__init__.py)."""
from __future__ import annotations

from unittest.mock import AsyncMock

from custom_components.climate_guard_switch import async_setup_entry, async_unload_entry
from custom_components.climate_guard_switch.const import (
    CONF_COOLER_SWITCH,
    CONF_HEATER_SWITCH,
    CONF_TEMPERATURE_SENSOR,
    PLATFORMS,
)
from custom_components.climate_guard_switch.coordinator import ClimateGuardCoordinator

from conftest import ENTITY_REGISTRY, _ConfigEntry, _HomeAssistant  # type: ignore[import]


async def test_setup_no_update_listener_and_unload_shuts_down() -> None:
    hass = _HomeAssistant()
    entry = _ConfigEntry(
        entry_id="e1",
        data={
            CONF_TEMPERATURE_SENSOR: "sensor.tank",
            CONF_HEATER_SWITCH: "switch.h",
            CONF_COOLER_SWITCH: "switch.c",
        },
    )

    ok = await async_setup_entry(hass, entry)
    assert ok is True
    assert isinstance(entry.runtime_data, ClimateGuardCoordinator)
    # CRITICAL: must NOT register an update listener (OptionsFlowWithReload + live sliders)
    assert entry.update_listeners == []
    hass.config_entries.async_forward_entry_setups.assert_awaited_once_with(entry, PLATFORMS)

    entry.runtime_data.async_shutdown = AsyncMock()
    unloaded = await async_unload_entry(hass, entry)
    assert unloaded is True
    hass.config_entries.async_unload_platforms.assert_awaited_once_with(entry, PLATFORMS)
    entry.runtime_data.async_shutdown.assert_awaited_once()


async def test_setup_prunes_removed_channel_entities() -> None:
    hass = _HomeAssistant()
    entry = _ConfigEntry(
        entry_id="e1",
        data={
            CONF_TEMPERATURE_SENSOR: "sensor.tank",
            CONF_HEATER_SWITCH: "switch.h",
            CONF_COOLER_SWITCH: None,  # cooler removed!
        },
    )
    ENTITY_REGISTRY.register("climate.tank", "e1_climate", "e1")
    ENTITY_REGISTRY.register("number.tank_heat_run_limit", "e1_heat_run_limit", "e1")
    ENTITY_REGISTRY.register("number.tank_cool_run_limit", "e1_cool_run_limit", "e1")
    ENTITY_REGISTRY.register("number.tank_cool_cooldown", "e1_cool_cooldown", "e1")
    ENTITY_REGISTRY.register("sensor.tank_cooling", "e1_temperature_while_cooling", "e1")
    ENTITY_REGISTRY.register("sensor.tank_heating", "e1_temperature_while_heating", "e1")

    await async_setup_entry(hass, entry)

    assert "climate.tank" in ENTITY_REGISTRY.entities
    assert "number.tank_heat_run_limit" in ENTITY_REGISTRY.entities
    assert "sensor.tank_heating" in ENTITY_REGISTRY.entities
    assert "number.tank_cool_run_limit" not in ENTITY_REGISTRY.entities
    assert "number.tank_cool_cooldown" not in ENTITY_REGISTRY.entities
    assert "sensor.tank_cooling" not in ENTITY_REGISTRY.entities
