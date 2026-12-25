"""Climate platform for Water Thermostat Controller."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ATTR_TEMPERATURE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import PRECISION_TENTHS
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import ExtraStoredData, RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import ClimateGuardCoordinator
from .history import device_info

if TYPE_CHECKING:
    from . import WaterThermostatConfigEntry


@dataclass
class WaterThermostatExtraStoredData(ExtraStoredData):
    """Extra state persisted across Home Assistant restarts."""

    hvac_mode: str
    target_temperature: float
    demand_active: bool
    heat_last_run: str | None
    cool_last_run: str | None
    active_run_start: str | None

    def as_dict(self) -> dict[str, Any]:
        """Serialize extra data for HA's restore store."""
        return {
            "hvac_mode": self.hvac_mode,
            "target_temperature": self.target_temperature,
            "demand_active": self.demand_active,
            "heat_last_run": self.heat_last_run,
            "cool_last_run": self.cool_last_run,
            "active_run_start": self.active_run_start,
        }

    @classmethod
    def from_dict(cls, restored: dict[str, Any]) -> WaterThermostatExtraStoredData | None:
        """Deserialize extra data safely."""
        if not isinstance(restored, dict):
            return None
        try:
            return cls(
                hvac_mode=str(restored.get("hvac_mode", HVACMode.OFF)),
                target_temperature=float(restored["target_temperature"]),
                demand_active=bool(restored.get("demand_active", False)),
                heat_last_run=restored.get("heat_last_run"),
                cool_last_run=restored.get("cool_last_run"),
                active_run_start=restored.get("active_run_start"),
            )
        except (KeyError, TypeError, ValueError):
            return None


_NATIVE_CLIMATE_ATTRS = frozenset(
    {
        "status",
        "hvac_mode",
        "hvac_action",
        "current_temperature",
        "target_temperature",
    }
)


class WaterThermostatEntity(
    CoordinatorEntity[ClimateGuardCoordinator],
    ClimateEntity,
    RestoreEntity,
):
    """Minimalist guarded water thermostat entity."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_precision = PRECISION_TENTHS
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, coordinator: ClimateGuardCoordinator) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_climate"
        self._attr_device_info = device_info(entry)

    @property
    def native_temperature_unit(self) -> str:
        return self.hass.config.units.temperature_unit

    @property
    def hvac_modes(self) -> list[HVACMode]:
        return self.coordinator.available_hvac_modes

    @property
    def hvac_mode(self) -> HVACMode:
        return self.coordinator.hvac_mode

    @property
    def hvac_action(self) -> HVACAction:
        return self.coordinator.hvac_action

    @property
    def native_current_temperature(self) -> float | None:
        return self.coordinator.current_temperature

    @property
    def native_target_temperature(self) -> float:
        return self.coordinator.target_temperature

    @property
    def min_temp(self) -> float:
        return self.coordinator.min_temp

    @property
    def max_temp(self) -> float:
        return self.coordinator.max_temp

    @property
    def target_temperature_step(self) -> float:
        return self.coordinator.target_temp_step

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose reason and timing/band/gate attributes without duplicating native fields."""
        return {
            key: value
            for key, value in (self.coordinator.data or {}).items()
            if key not in _NATIVE_CLIMATE_ATTRS
        }

    @property
    def extra_restore_state_data(self) -> WaterThermostatExtraStoredData:
        data = self.coordinator.extra_stored_data()
        return WaterThermostatExtraStoredData(**data)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        restored: dict[str, Any] = {}
        extra_data = await self.async_get_last_extra_data()
        if extra_data is not None:
            parsed = WaterThermostatExtraStoredData.from_dict(extra_data.as_dict())
            if parsed is not None:
                restored = parsed.as_dict()
        if not restored:
            last_state = await self.async_get_last_state()
            if last_state is not None:
                restored["hvac_mode"] = last_state.state
                if ATTR_TEMPERATURE in last_state.attributes:
                    restored["target_temperature"] = last_state.attributes[ATTR_TEMPERATURE]
        await self.coordinator.async_restore_and_start(restored or None)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        await self.coordinator.async_set_hvac_mode(hvac_mode)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if (hvac_mode := kwargs.get(ATTR_HVAC_MODE)) is not None:
            await self.coordinator.async_set_hvac_mode(HVACMode(hvac_mode))
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
            await self.coordinator.async_set_target_temperature(float(temperature))

    async def async_turn_on(self) -> None:
        await self.coordinator.async_set_hvac_mode(self.coordinator.last_active_hvac_mode)

    async def async_turn_off(self) -> None:
        await self.coordinator.async_set_hvac_mode(HVACMode.OFF)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WaterThermostatConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Water Thermostat Controller climate entity."""
    coordinator: ClimateGuardCoordinator = entry.runtime_data
    async_add_entities([WaterThermostatEntity(coordinator)])
