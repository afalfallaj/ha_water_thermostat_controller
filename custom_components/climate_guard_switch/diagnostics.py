"""Diagnostics support for Water Thermostat Controller."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import (
    CONF_COOL_SUN_ENTITY,
    CONF_COOL_WEATHER_ENTITY,
    CONF_COOLER_SWITCH,
    CONF_HEAT_SUN_ENTITY,
    CONF_HEAT_WEATHER_ENTITY,
    CONF_HEATER_SWITCH,
    CONF_TEMPERATURE_SENSOR,
)
from .coordinator import ClimateGuardCoordinator
from .history import entry_config

if TYPE_CHECKING:
    from . import WaterThermostatConfigEntry

TO_REDACT = {CONF_HEATER_SWITCH, CONF_COOLER_SWITCH, "unique_id"}


def _state_dict(hass: HomeAssistant, entity_id: str | None) -> dict[str, Any] | None:
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None:
        return None
    return state.as_dict()


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: WaterThermostatConfigEntry,
) -> dict[str, Any]:
    """Return redacted diagnostics for a Water Thermostat Controller config entry."""
    coordinator: ClimateGuardCoordinator | None = entry.runtime_data
    merged = entry_config(entry)

    related_states: dict[str, Any] = {
        "temperature_sensor": _state_dict(hass, merged.get(CONF_TEMPERATURE_SENSOR)),
        "heater_switch": "**REDACTED**" if merged.get(CONF_HEATER_SWITCH) else None,
        "cooler_switch": "**REDACTED**" if merged.get(CONF_COOLER_SWITCH) else None,
        "heat_sun_entity": _state_dict(hass, merged.get(CONF_HEAT_SUN_ENTITY)),
        "heat_weather_entity": _state_dict(hass, merged.get(CONF_HEAT_WEATHER_ENTITY)),
        "cool_sun_entity": _state_dict(hass, merged.get(CONF_COOL_SUN_ENTITY)),
        "cool_weather_entity": _state_dict(hass, merged.get(CONF_COOL_WEATHER_ENTITY)),
    }

    coordinator_snapshot: dict[str, Any] | None = None
    if coordinator is not None:
        channels = {
            ch_key: {
                "is_active": st.is_active,
                "run_start": st.run_start.isoformat() if st.run_start else None,
                "last_run": st.last_run.isoformat() if st.last_run else None,
                "run_limit_locked": st.run_limit_locked,
                "cooldown_bypassed": st.cooldown_bypassed,
                "pending_stop_reason": st.pending_stop_reason,
                "off_confirmed": st.off_confirmed,
            }
            for ch_key, st in coordinator.channels.items()
        }
        snapshot = dict(coordinator.data or {})
        snapshot.pop("active_relay", None)
        coordinator_snapshot = {
            **snapshot,
            "channels": channels,
        }

    return {
        "entry": {
            "title": entry.title,
            "version": entry.version,
            "unique_id": "**REDACTED**" if entry.unique_id else None,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT),
        },
        "coordinator": coordinator_snapshot,
        "related_states": related_states,
    }
