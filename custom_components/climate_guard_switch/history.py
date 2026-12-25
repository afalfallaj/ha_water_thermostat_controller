"""Shared helpers for device metadata, state reading, and chart traces."""
from __future__ import annotations

import math
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import DOMAIN, INTEGRATION_NAME


def device_info(entry: ConfigEntry) -> DeviceInfo:
    """Return the single Home Assistant device shared by all entities."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer=INTEGRATION_NAME,
        model="Guarded Water Thermostat",
    )


def entry_config(entry: ConfigEntry) -> dict[str, Any]:
    """Return merged config where options override data (explicit None clears data)."""
    return {**entry.data, **entry.options}


def parse_numeric(value: Any) -> float | None:
    """Parse a finite float, rejecting bools, NaN/Inf, and unavailable states."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and value.strip().lower() in (
        "",
        STATE_UNAVAILABLE,
        STATE_UNKNOWN,
        "none",
    ):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def read_temperature(hass: HomeAssistant, entity_id: str | None) -> float | None:
    """Read a temperature sensor and convert it to HA's configured unit."""
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    value = parse_numeric(state.state)
    if value is None:
        return None
    target_unit = hass.config.units.temperature_unit
    source_unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) or target_unit
    if source_unit != target_unit:
        try:
            value = TemperatureConverter.convert(value, source_unit, target_unit)
        except HomeAssistantError:
            return None
    if not math.isfinite(value):
        return None
    return value


def is_relay_available(hass: HomeAssistant, entity_id: str | None) -> bool:
    """Return True if the relay state exists and is neither unavailable nor unknown."""
    if not entity_id:
        return False
    state = hass.states.get(entity_id)
    if state is None:
        return False
    return state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)


def is_relay_on(hass: HomeAssistant, entity_id: str | None) -> bool:
    """Return True if the relay state is strictly 'on'."""
    if not entity_id:
        return False
    state = hass.states.get(entity_id)
    return state is not None and state.state == STATE_ON


def compute_trace_temperature(
    hass: HomeAssistant,
    relay_entity_id: str,
    temp_sensor_id: str,
) -> float | None:
    """Return rounded temperature only while the physical relay is ON, else None."""
    if not is_relay_on(hass, relay_entity_id):
        return None
    temp = read_temperature(hass, temp_sensor_id)
    if temp is None:
        return None
    return round(temp, 1)
