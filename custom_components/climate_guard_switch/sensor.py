"""Status and long-term-statistics chart sensors for Water Thermostat Controller."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ALL_REASON_VALUES,
    ALL_STATUS_VALUES,
    CHANNEL_COOL,
    CHANNEL_HEAT,
    CHANNEL_TRACE_SUFFIX,
    CONF_COOLER_SWITCH,
    CONF_HEATER_SWITCH,
    CONF_TEMPERATURE_SENSOR,
)
from .coordinator import ClimateGuardCoordinator
from .history import compute_trace_temperature, device_info, entry_config

if TYPE_CHECKING:
    from . import WaterThermostatConfigEntry


class ThermostatStatusSensor(CoordinatorEntity[ClimateGuardCoordinator], SensorEntity):
    """Truthful status sensor exposing rich diagnostic attributes."""

    _attr_has_entity_name = True
    _attr_translation_key = "status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(ALL_STATUS_VALUES)
    _attr_icon = "mdi:water-thermometer"

    def __init__(self, coordinator: ClimateGuardCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_status"
        self._attr_device_info = device_info(entry)

    @property
    def native_value(self) -> str:
        return self.coordinator.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return dict(self.coordinator.data or {})


class ThermostatReasonSensor(CoordinatorEntity[ClimateGuardCoordinator], SensorEntity):
    """Dedicated enum sensor explaining the thermostat's current phase."""

    _attr_has_entity_name = True
    _attr_translation_key = "reason"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(ALL_REASON_VALUES)
    _attr_icon = "mdi:information-outline"

    def __init__(self, coordinator: ClimateGuardCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_reason"
        self._attr_device_info = device_info(entry)

    @property
    def native_value(self) -> str:
        return self.coordinator.reason


class HistoryTargetTemperatureSensor(
    CoordinatorEntity[ClimateGuardCoordinator],
    SensorEntity,
):
    """Read-only LTS sensor tracking the thermostat's target temperature."""

    _attr_has_entity_name = True
    _attr_translation_key = "target_temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:thermometer-check"

    def __init__(self, coordinator: ClimateGuardCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_target_temperature"
        self._attr_device_info = device_info(entry)

    @property
    def native_unit_of_measurement(self) -> str:
        return self.hass.config.units.temperature_unit

    @property
    def native_value(self) -> float | None:
        target = self.coordinator.target_temperature
        return round(target, 1) if target is not None else None


class HistoryTraceSensor(SensorEntity):
    """Read-only LTS sensor publishing temperature ONLY while physical relay is ON."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(
        self,
        entry: ConfigEntry,
        channel: str,
        relay_entity_id: str,
        temp_sensor_id: str,
    ) -> None:
        suffix = CHANNEL_TRACE_SUFFIX[channel]
        self._channel = channel
        self._relay_entity_id = relay_entity_id
        self._temp_sensor_id = temp_sensor_id
        self._attr_translation_key = suffix
        self._attr_unique_id = f"{entry.entry_id}_{suffix}"
        self._attr_icon = "mdi:fire" if channel == CHANNEL_HEAT else "mdi:snowflake"
        self._attr_device_info = device_info(entry)
        self._attr_native_value: float | None = None

    @property
    def native_unit_of_measurement(self) -> str:
        return self.hass.config.units.temperature_unit

    def _update_value(self) -> None:
        self._attr_native_value = compute_trace_temperature(
            self.hass, self._relay_entity_id, self._temp_sensor_id
        )

    @callback
    def _on_source_change(self, _event: Event) -> None:
        self._update_value()
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._update_value()
        sources = list(dict.fromkeys([self._relay_entity_id, self._temp_sensor_id]))
        self.async_on_remove(
            async_track_state_change_event(self.hass, sources, self._on_source_change)
        )


def _chart_sensors(
    coordinator: ClimateGuardCoordinator,
    entry: ConfigEntry,
) -> list[SensorEntity]:
    """Build the single target sensor plus per-channel relay trace sensors."""
    cfg = entry_config(entry)
    temp_sensor = cfg.get(CONF_TEMPERATURE_SENSOR)
    entities: list[SensorEntity] = [HistoryTargetTemperatureSensor(coordinator, entry)]
    if temp_sensor:
        heater = cfg.get(CONF_HEATER_SWITCH)
        cooler = cfg.get(CONF_COOLER_SWITCH)
        if heater:
            entities.append(HistoryTraceSensor(entry, CHANNEL_HEAT, heater, temp_sensor))
        if cooler:
            entities.append(HistoryTraceSensor(entry, CHANNEL_COOL, cooler, temp_sensor))
    return entities


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WaterThermostatConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up status and LTS chart sensors."""
    coordinator: ClimateGuardCoordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        ThermostatStatusSensor(coordinator, entry),
        ThermostatReasonSensor(coordinator, entry),
    ]
    entities.extend(_chart_sensors(coordinator, entry))
    async_add_entities(entities)
