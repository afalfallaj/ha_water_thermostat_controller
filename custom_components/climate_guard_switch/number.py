"""Live-adjustable run-limit and cooldown number entities."""
from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

if TYPE_CHECKING:
    from . import WaterThermostatConfigEntry

from .const import (
    CHANNEL_COOL,
    CHANNEL_HEAT,
    CHANNEL_KEYS,
    CHANNEL_NUMBER_KEYS,
    CONF_COOL_COOLDOWN_MINUTES,
    CONF_COOL_RUN_LIMIT_MINUTES,
    CONF_HEAT_COOLDOWN_MINUTES,
    CONF_HEAT_RUN_LIMIT_MINUTES,
    LIMIT_MAX_MINUTES,
    LIMIT_MIN_MINUTES,
)
from .coordinator import ClimateGuardCoordinator
from .history import device_info, entry_config

_ICONS: dict[str, str] = {
    CONF_HEAT_RUN_LIMIT_MINUTES: "mdi:timer-outline",
    CONF_HEAT_COOLDOWN_MINUTES: "mdi:timer-sand",
    CONF_COOL_RUN_LIMIT_MINUTES: "mdi:timer-outline",
    CONF_COOL_COOLDOWN_MINUTES: "mdi:timer-sand",
}


class ThermostatLimitNumber(CoordinatorEntity[ClimateGuardCoordinator], NumberEntity):
    """Zero-reload slider updating entry.options and rescheduling coordinator timers."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_device_class = NumberDeviceClass.DURATION
    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_native_min_value = LIMIT_MIN_MINUTES
    _attr_native_max_value = LIMIT_MAX_MINUTES
    _attr_native_step = 1

    def __init__(
        self,
        coordinator: ClimateGuardCoordinator,
        entry: ConfigEntry,
        translation_key: str,
        option_key: str,
        default_value: int,
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._option_key = option_key
        self._default_value = default_value
        self._attr_translation_key = translation_key
        self._attr_unique_id = f"{entry.entry_id}_{translation_key}"
        self._attr_icon = _ICONS[option_key]
        self._attr_device_info = device_info(entry)

    @property
    def native_value(self) -> float:
        return float(entry_config(self._entry).get(self._option_key, self._default_value))

    async def async_set_native_value(self, value: float) -> None:
        int_value = int(round(value))
        self.hass.config_entries.async_update_entry(
            self._entry,
            options={**self._entry.options, self._option_key: int_value},
        )
        await self.coordinator.async_notify_options_changed()
        self.async_write_ha_state()


def _limit_numbers(
    coordinator: ClimateGuardCoordinator,
    entry: ConfigEntry,
) -> list[ThermostatLimitNumber]:
    entities: list[ThermostatLimitNumber] = []
    for channel in (CHANNEL_HEAT, CHANNEL_COOL):
        if coordinator._channel_config(channel) is None:
            continue
        keys = CHANNEL_KEYS[channel]
        for translation_key, option_key in CHANNEL_NUMBER_KEYS[channel]:
            default_key = (
                "default_run_limit"
                if option_key in (CONF_HEAT_RUN_LIMIT_MINUTES, CONF_COOL_RUN_LIMIT_MINUTES)
                else "default_cooldown"
            )
            entities.append(
                ThermostatLimitNumber(
                    coordinator,
                    entry,
                    translation_key=translation_key,
                    option_key=option_key,
                    default_value=int(keys[default_key]),
                )
            )
    return entities


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WaterThermostatConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up live-adjustable run-limit and cooldown number entities."""
    coordinator: ClimateGuardCoordinator = entry.runtime_data
    async_add_entities(_limit_numbers(coordinator, entry))
