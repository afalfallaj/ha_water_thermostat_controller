"""Water Thermostat Controller integration setup."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import (
    CHANNEL_COOL,
    CHANNEL_HEAT,
    CHANNEL_NUMBER_KEYS,
    CHANNEL_TRACE_SUFFIX,
    CONF_COOLER_SWITCH,
    CONF_HEATER_SWITCH,
    PLATFORMS,
)
from .coordinator import ClimateGuardCoordinator
from .history import entry_config

type WaterThermostatConfigEntry = ConfigEntry[ClimateGuardCoordinator]


def _prune_stale_channel_entities(
    hass: HomeAssistant,
    entry: WaterThermostatConfigEntry,
) -> None:
    """Remove orphaned channel entities when a heater or cooler relay is removed."""
    cfg = entry_config(entry)
    stale_unique_ids: set[str] = set()
    if not cfg.get(CONF_HEATER_SWITCH):
        for suffix, _ in CHANNEL_NUMBER_KEYS[CHANNEL_HEAT]:
            stale_unique_ids.add(f"{entry.entry_id}_{suffix}")
        stale_unique_ids.add(f"{entry.entry_id}_{CHANNEL_TRACE_SUFFIX[CHANNEL_HEAT]}")
    if not cfg.get(CONF_COOLER_SWITCH):
        for suffix, _ in CHANNEL_NUMBER_KEYS[CHANNEL_COOL]:
            stale_unique_ids.add(f"{entry.entry_id}_{suffix}")
        stale_unique_ids.add(f"{entry.entry_id}_{CHANNEL_TRACE_SUFFIX[CHANNEL_COOL]}")

    if not stale_unique_ids:
        return
    registry = er.async_get(hass)
    for reg_entry in list(er.async_entries_for_config_entry(registry, entry.entry_id)):
        if reg_entry.unique_id in stale_unique_ids:
            registry.async_remove(reg_entry.entity_id)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WaterThermostatConfigEntry,
) -> bool:
    """Set up Water Thermostat Controller from a config entry."""
    coordinator = ClimateGuardCoordinator(hass, entry)
    entry.runtime_data = coordinator
    _prune_stale_channel_entities(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant,
    entry: WaterThermostatConfigEntry,
) -> bool:
    """Unload a Water Thermostat Controller config entry cleanly."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok and entry.runtime_data is not None:
        await entry.runtime_data.async_shutdown()
    return unload_ok
