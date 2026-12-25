"""Global test fixtures — sys.modules stubs for the `homeassistant` package."""
from __future__ import annotations

import asyncio
import datetime as _dt
import enum
import pathlib
import sys
from typing import Any, Generic, TypeVar
from unittest.mock import AsyncMock, MagicMock

import pytest

# Make the repo root importable so tests can `import custom_components.climate_guard_switch...`
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))


# ---------------------------------------------------------------------------
# Deterministic fake clock & timer capture for tests
# ---------------------------------------------------------------------------


class FakeClock:
    """Controllable UTC clock used by coordinator tests."""

    def __init__(self, start: _dt.datetime | None = None) -> None:
        self.current = start or _dt.datetime(2026, 12, 25, 12, 0, 0, tzinfo=_dt.timezone.utc)

    def now(self) -> _dt.datetime:
        return self.current

    def advance(self, seconds: float) -> _dt.datetime:
        self.current = self.current + _dt.timedelta(seconds=seconds)
        return self.current


CLOCK = FakeClock()


class ScheduledTimer:
    """Captured async_call_later registration."""

    def __init__(self, delay: float, callback) -> None:
        self.delay = delay
        self.callback = callback
        self.cancelled = False
        self.fired = False

    def cancel(self) -> None:
        self.cancelled = True

    def fire(self) -> None:
        if self.cancelled or self.fired:
            return
        self.fired = True
        self.callback(CLOCK.now())


class IntervalTimer:
    """Captured async_track_time_interval registration."""

    def __init__(self, interval: _dt.timedelta, callback) -> None:
        self.interval = interval
        self.callback = callback
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True

    def tick(self) -> None:
        if not self.cancelled:
            self.callback(CLOCK.now())


SCHEDULED_TIMERS: list[ScheduledTimer] = []
INTERVAL_TIMERS: list[IntervalTimer] = []
STATE_LISTENERS: list[tuple[list[str], Any]] = []


# ---------------------------------------------------------------------------
# homeassistant.core
# ---------------------------------------------------------------------------


class _State:
    """Minimal stand-in for homeassistant.core.State."""

    def __init__(self, state: str, attributes: dict[str, Any] | None = None) -> None:
        self.state = state
        self.attributes = dict(attributes or {})

    def as_dict(self) -> dict[str, Any]:
        return {"state": self.state, "attributes": dict(self.attributes)}


class _Event:
    """Minimal stand-in for homeassistant.core.Event."""

    def __init__(self, event_type: str, data: dict[str, Any] | None = None) -> None:
        self.event_type = event_type
        self.data = data or {}


class _EventBus:
    """Minimal stand-in for homeassistant.core.EventBus."""

    def __init__(self) -> None:
        self._once: dict[str, list[Any]] = {}

    def async_listen_once(self, event_type: str, listener):
        self._once.setdefault(event_type, []).append(listener)

        def _unsub() -> None:
            lst = self._once.get(event_type, [])
            if listener in lst:
                lst.remove(listener)

        return _unsub

    def async_fire(self, event_type: str, data: dict[str, Any] | None = None) -> None:
        event = _Event(event_type, data)
        for listener in list(self._once.pop(event_type, [])):
            listener(event)


class _StateMachine:
    """Minimal stand-in for homeassistant.core.StateMachine."""

    def __init__(self) -> None:
        self._states: dict[str, _State] = {}

    def get(self, entity_id: str) -> _State | None:
        return self._states.get(entity_id)

    def set(
        self,
        entity_id: str,
        state: str,
        attributes: dict[str, Any] | None = None,
        *,
        fire_event: bool = False,
    ) -> None:
        old_state = self._states.get(entity_id)
        new_state = _State(state, attributes)
        self._states[entity_id] = new_state
        if fire_event:
            event = _Event(
                "state_changed",
                {"entity_id": entity_id, "old_state": old_state, "new_state": new_state},
            )
            for entity_ids, callback in list(STATE_LISTENERS):
                if entity_id in entity_ids:
                    callback(event)


class _HomeAssistant:
    """Minimal stand-in for homeassistant.core.HomeAssistant."""

    def __init__(self) -> None:
        self.states = _StateMachine()
        self.bus = _EventBus()
        self.services = MagicMock()
        self.services.async_call = AsyncMock()
        self.config_entries = _ConfigEntriesRegistry()
        self.config = MagicMock()
        self.config.units.temperature_unit = "°C"
        self.is_running = True
        self._tasks: list[asyncio.Task] = []

    def async_create_task(self, coro):
        task = asyncio.ensure_future(coro)
        self._tasks.append(task)
        return task

    async def async_block_till_done(self) -> None:
        while self._tasks:
            pending = [t for t in self._tasks if not t.done()]
            self._tasks = pending
            if not pending:
                break
            await asyncio.gather(*pending)


_ha_core = MagicMock()
_ha_core.HomeAssistant = _HomeAssistant
_ha_core.State = _State
_ha_core.Event = _Event
_ha_core.callback = lambda f: f


# ---------------------------------------------------------------------------
# homeassistant.const
# ---------------------------------------------------------------------------


class Platform(enum.StrEnum):
    CLIMATE = "climate"
    NUMBER = "number"
    SENSOR = "sensor"


class UnitOfTemperature(enum.StrEnum):
    CELSIUS = "°C"
    FAHRENHEIT = "°F"
    KELVIN = "K"


class UnitOfTime(enum.StrEnum):
    SECONDS = "s"
    MINUTES = "min"
    HOURS = "h"


class EntityCategory(enum.StrEnum):
    CONFIG = "config"
    DIAGNOSTIC = "diagnostic"


_ha_const = MagicMock()
_ha_const.ATTR_ENTITY_ID = "entity_id"
_ha_const.ATTR_TEMPERATURE = "temperature"
_ha_const.ATTR_UNIT_OF_MEASUREMENT = "unit_of_measurement"
_ha_const.CONF_NAME = "name"
_ha_const.EVENT_HOMEASSISTANT_STARTED = "homeassistant_started"
_ha_const.PRECISION_TENTHS = 0.1
_ha_const.SERVICE_TURN_OFF = "turn_off"
_ha_const.SERVICE_TURN_ON = "turn_on"
_ha_const.STATE_OFF = "off"
_ha_const.STATE_ON = "on"
_ha_const.STATE_UNAVAILABLE = "unavailable"
_ha_const.STATE_UNKNOWN = "unknown"
_ha_const.Platform = Platform
_ha_const.UnitOfTemperature = UnitOfTemperature
_ha_const.UnitOfTime = UnitOfTime
_ha_const.EntityCategory = EntityCategory


# ---------------------------------------------------------------------------
# homeassistant.exceptions / util.unit_conversion
# ---------------------------------------------------------------------------


class HomeAssistantError(Exception):
    """Stand-in for homeassistant.exceptions.HomeAssistantError."""


class ConfigEntryError(HomeAssistantError):
    """Stand-in for homeassistant.exceptions.ConfigEntryError."""

    def __init__(
        self,
        *args,
        translation_domain=None,
        translation_key=None,
        translation_placeholders=None,
    ) -> None:
        super().__init__(*args)
        self.translation_domain = translation_domain
        self.translation_key = translation_key
        self.translation_placeholders = translation_placeholders


_ha_exceptions = MagicMock()
_ha_exceptions.HomeAssistantError = HomeAssistantError
_ha_exceptions.ConfigEntryError = ConfigEntryError


class _TemperatureConverter:
    """Real C/F/K converter matching HA's error semantics."""

    _TO_CELSIUS = {
        "°C": lambda v: v,
        "°F": lambda v: (v - 32) / 1.8,
        "K": lambda v: v - 273.15,
    }
    _FROM_CELSIUS = {
        "°C": lambda v: v,
        "°F": lambda v: v * 1.8 + 32,
        "K": lambda v: v + 273.15,
    }

    @classmethod
    def convert(cls, value: float, from_unit: str | None, to_unit: str | None) -> float:
        if from_unit == to_unit:
            return value
        if from_unit not in cls._TO_CELSIUS or to_unit not in cls._FROM_CELSIUS:
            raise HomeAssistantError(f"{from_unit!r} is not a recognized temperature unit")
        return cls._FROM_CELSIUS[to_unit](cls._TO_CELSIUS[from_unit](value))


_ha_util_unit_conversion = MagicMock()
_ha_util_unit_conversion.TemperatureConverter = _TemperatureConverter


# ---------------------------------------------------------------------------
# Entity base classes & restore_state
# ---------------------------------------------------------------------------


class _Entity:
    hass: Any = None
    state_writes = 0
    _attr_unique_id: str | None = None

    @property
    def unique_id(self) -> str | None:
        return self._attr_unique_id

    async def async_added_to_hass(self) -> None:
        return None

    def async_write_ha_state(self) -> None:
        self.state_writes = getattr(self, "state_writes", 0) + 1

    def async_on_remove(self, func) -> None:
        self.__dict__.setdefault("removers", []).append(func)


class ExtraStoredData:
    """Stand-in for homeassistant.helpers.restore_state.ExtraStoredData."""

    def as_dict(self) -> dict[str, Any]:
        raise NotImplementedError


class _RestoreEntity(_Entity):
    """Stand-in for homeassistant.helpers.restore_state.RestoreEntity."""

    _mock_last_state: _State | None = None
    _mock_last_extra_data: ExtraStoredData | None = None

    async def async_get_last_state(self) -> _State | None:
        return self._mock_last_state

    async def async_get_last_extra_data(self) -> ExtraStoredData | None:
        return self._mock_last_extra_data


_ha_restore_state = MagicMock()
_ha_restore_state.ExtraStoredData = ExtraStoredData
_ha_restore_state.RestoreEntity = _RestoreEntity

_ha_entity = MagicMock()
_ha_entity.Entity = _Entity
_ha_entity.EntityCategory = EntityCategory


# ---------------------------------------------------------------------------
# homeassistant.components.climate / number / sensor / diagnostics
# ---------------------------------------------------------------------------


class HVACMode(enum.StrEnum):
    OFF = "off"
    HEAT = "heat"
    COOL = "cool"
    HEAT_COOL = "heat_cool"
    AUTO = "auto"


class HVACAction(enum.StrEnum):
    OFF = "off"
    HEATING = "heating"
    COOLING = "cooling"
    IDLE = "idle"


class ClimateEntityFeature(enum.IntFlag):
    TARGET_TEMPERATURE = 1
    TURN_OFF = 128
    TURN_ON = 256


class ClimateEntity(_Entity):
    """Stand-in for homeassistant.components.climate.ClimateEntity."""

    _attr_supported_features: ClimateEntityFeature = ClimateEntityFeature(0)

    @property
    def supported_features(self) -> ClimateEntityFeature:
        return self._attr_supported_features


_ha_components_climate = MagicMock()
_ha_components_climate.ATTR_TEMPERATURE = "temperature"
_ha_components_climate.ATTR_CURRENT_TEMPERATURE = "current_temperature"
_ha_components_climate.ATTR_HVAC_MODE = "hvac_mode"
_ha_components_climate.HVACMode = HVACMode
_ha_components_climate.HVACAction = HVACAction
_ha_components_climate.ClimateEntityFeature = ClimateEntityFeature
_ha_components_climate.ClimateEntity = ClimateEntity


class NumberMode(enum.StrEnum):
    AUTO = "auto"
    BOX = "box"
    SLIDER = "slider"


class NumberDeviceClass(enum.StrEnum):
    DURATION = "duration"


class NumberEntity(_Entity):
    """Stand-in for homeassistant.components.number.NumberEntity."""


_ha_components_number = MagicMock()
_ha_components_number.NumberEntity = NumberEntity
_ha_components_number.NumberMode = NumberMode
_ha_components_number.NumberDeviceClass = NumberDeviceClass


class SensorDeviceClass(enum.StrEnum):
    TEMPERATURE = "temperature"
    ENUM = "enum"


class SensorStateClass(enum.StrEnum):
    MEASUREMENT = "measurement"


class SensorEntity(_Entity):
    """Stand-in for homeassistant.components.sensor.SensorEntity."""


_ha_components_sensor = MagicMock()
_ha_components_sensor.SensorEntity = SensorEntity
_ha_components_sensor.SensorDeviceClass = SensorDeviceClass
_ha_components_sensor.SensorStateClass = SensorStateClass

_ha_components_diagnostics = MagicMock()
_ha_components_diagnostics.async_redact_data = lambda data, to_redact: {
    key: ("**REDACTED**" if key in to_redact else value) for key, value in data.items()
}


# ---------------------------------------------------------------------------
# homeassistant.helpers.device_registry / entity_registry / entity_platform
# ---------------------------------------------------------------------------


_ha_device_registry = MagicMock()
_ha_device_registry.DeviceInfo = dict

_ha_entity_platform = MagicMock()


class _RegistryEntry:
    def __init__(self, entity_id: str, unique_id: str, config_entry_id: str) -> None:
        self.entity_id = entity_id
        self.unique_id = unique_id
        self.config_entry_id = config_entry_id


class _EntityRegistry:
    def __init__(self) -> None:
        self.entities: dict[str, _RegistryEntry] = {}

    def register(self, entity_id: str, unique_id: str, config_entry_id: str) -> _RegistryEntry:
        entry = _RegistryEntry(entity_id, unique_id, config_entry_id)
        self.entities[entity_id] = entry
        return entry

    def async_remove(self, entity_id: str) -> None:
        self.entities.pop(entity_id, None)


ENTITY_REGISTRY = _EntityRegistry()


_ha_entity_registry = MagicMock()
_ha_entity_registry.async_get = lambda _hass: ENTITY_REGISTRY
_ha_entity_registry.async_entries_for_config_entry = lambda registry, entry_id: [
    e for e in registry.entities.values() if e.config_entry_id == entry_id
]


# ---------------------------------------------------------------------------
# homeassistant.helpers.event
# ---------------------------------------------------------------------------


def _async_track_state_change_event(_hass, entity_ids, action):
    ids = list(entity_ids) if not isinstance(entity_ids, str) else [entity_ids]
    item = (ids, action)
    STATE_LISTENERS.append(item)

    def _unsub() -> None:
        if item in STATE_LISTENERS:
            STATE_LISTENERS.remove(item)

    return _unsub


def _async_track_time_interval(_hass, action, interval):
    timer = IntervalTimer(interval, action)
    INTERVAL_TIMERS.append(timer)
    return timer.cancel


def _async_call_later(_hass, delay, action):
    timer = ScheduledTimer(float(delay), action)
    SCHEDULED_TIMERS.append(timer)
    return timer.cancel


_ha_event = MagicMock()
_ha_event.async_track_state_change_event = _async_track_state_change_event
_ha_event.async_track_time_interval = _async_track_time_interval
_ha_event.async_call_later = _async_call_later


# ---------------------------------------------------------------------------
# homeassistant.helpers.config_validation / selector
# ---------------------------------------------------------------------------

class NumberSelectorMode(enum.StrEnum):
    BOX = "box"
    SLIDER = "slider"


class SelectSelectorMode(enum.StrEnum):
    LIST = "list"
    DROPDOWN = "dropdown"


_ha_cv = MagicMock()
_ha_selector = MagicMock()
_ha_selector.NumberSelectorMode = NumberSelectorMode
_ha_selector.SelectSelectorMode = SelectSelectorMode
_ha_selector.TextSelector = MagicMock()


# ---------------------------------------------------------------------------
# homeassistant.helpers.update_coordinator
# ---------------------------------------------------------------------------

_T = TypeVar("_T")


class _DataUpdateCoordinator(Generic[_T]):
    """Minimal stand-in for DataUpdateCoordinator."""

    def __init__(
        self,
        hass,
        logger,
        *,
        config_entry=None,
        name=None,
        update_interval=None,
        **kwargs,
    ) -> None:
        self.hass = hass
        self.logger = logger
        self.config_entry = config_entry
        self.name = name
        self.update_interval = update_interval
        self.data: _T | None = None
        self._listeners: list[Any] = []

    def async_set_updated_data(self, data: _T) -> None:
        self.data = data
        self.async_update_listeners()

    def async_update_listeners(self) -> None:
        for listener in list(self._listeners):
            listener()

    def async_add_listener(self, update_callback, context: Any = None):
        self._listeners.append(update_callback)

        def _remove() -> None:
            if update_callback in self._listeners:
                self._listeners.remove(update_callback)

        return _remove


class _CoordinatorEntity(_Entity, Generic[_T]):
    """Minimal stand-in for CoordinatorEntity."""

    def __init__(self, coordinator, context: Any = None) -> None:
        self.coordinator = coordinator
        self.hass = getattr(coordinator, "hass", None)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.async_add_listener(self.async_write_ha_state))


_ha_update_coordinator = MagicMock()
_ha_update_coordinator.DataUpdateCoordinator = _DataUpdateCoordinator
_ha_update_coordinator.CoordinatorEntity = _CoordinatorEntity


# ---------------------------------------------------------------------------
# homeassistant.data_entry_flow & config_entries
# ---------------------------------------------------------------------------


class AbortFlow(Exception):
    """Minimal stand-in for homeassistant.data_entry_flow.AbortFlow."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _FlowSection:
    """Minimal stand-in for homeassistant.data_entry_flow.section()."""

    def __init__(self, schema, options: dict[str, Any] | None = None) -> None:
        self.schema = schema
        self.options = options or {}

    def __call__(self, value):
        return self.schema(value)


def section(schema, options: dict[str, Any] | None = None) -> _FlowSection:
    return _FlowSection(schema, options)


class _ConfigEntry:
    """Minimal stand-in for homeassistant.config_entries.ConfigEntry."""

    def __init__(
        self,
        data=None,
        options=None,
        entry_id="test_entry",
        title="Test",
        unique_id=None,
        version=1,
    ) -> None:
        self.data = dict(data or {})
        self.options = dict(options or {})
        self.entry_id = entry_id
        self.title = title
        self.unique_id = unique_id
        self.version = version
        self.runtime_data = None
        self.update_listeners: list[Any] = []

    def add_update_listener(self, listener):
        self.update_listeners.append(listener)
        return lambda: self.update_listeners.remove(listener)

    def async_on_unload(self, _unsub) -> None:
        return None


class _ConfigEntriesRegistry:
    """Minimal stand-in for hass.config_entries."""

    def __init__(self) -> None:
        self._entries: list[_ConfigEntry] = []
        self.async_forward_entry_setups = AsyncMock(return_value=True)
        self.async_unload_platforms = AsyncMock(return_value=True)

    def async_entries(self, _domain: str | None = None) -> list[_ConfigEntry]:
        return list(self._entries)

    def async_entry_for_domain_unique_id(self, _domain, unique_id):
        for entry in self._entries:
            if entry.unique_id == unique_id:
                return entry
        return None

    def async_update_entry(
        self,
        entry: _ConfigEntry,
        *,
        data=None,
        options=None,
        unique_id=None,
        version=None,
        title=None,
        **_kwargs,
    ) -> bool:
        changed = False
        if data is not None and entry.data != data:
            entry.data = dict(data)
            changed = True
        if options is not None and entry.options != options:
            entry.options = dict(options)
            changed = True
        if unique_id is not None and entry.unique_id != unique_id:
            entry.unique_id = unique_id
            changed = True
        if version is not None and entry.version != version:
            entry.version = version
            changed = True
        if title is not None and entry.title != title:
            entry.title = title
            changed = True
        return changed


class _FlowHandlerBase:
    """Shared bits of ConfigFlow/OptionsFlow."""

    def async_show_form(
        self,
        *,
        step_id,
        data_schema=None,
        errors=None,
        description_placeholders=None,
        last_step=None,
    ):
        return {
            "type": "form",
            "step_id": step_id,
            "data_schema": data_schema,
            "errors": errors or {},
            "description_placeholders": description_placeholders or {},
            "last_step": last_step,
        }

    def async_create_entry(self, *, title=None, data=None):
        entry = _ConfigEntry(data=data, title=title, unique_id=getattr(self, "_unique_id", None))
        if getattr(self, "hass", None) is not None and isinstance(self, _ConfigFlow):
            self.hass.config_entries._entries.append(entry)
        return {"type": "create_entry", "title": title, "data": data}

    def async_abort(self, *, reason):
        return {"type": "abort", "reason": reason}


class _ConfigFlow(_FlowHandlerBase):
    """Minimal stand-in for homeassistant.config_entries.ConfigFlow."""

    def __init_subclass__(cls, *, domain=None, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.domain = domain

    def __init__(self) -> None:
        self.hass = _HomeAssistant()
        self.context: dict[str, Any] = {}
        self._unique_id: str | None = None

    def _async_current_entries(self) -> list[_ConfigEntry]:
        return self.hass.config_entries.async_entries(getattr(self, "domain", None))

    async def async_set_unique_id(self, unique_id, *, raise_on_progress: bool = True):
        self._unique_id = unique_id
        self.context["unique_id"] = unique_id
        return None

    def _abort_if_unique_id_configured(self) -> None:
        if self._unique_id is None:
            return
        existing = self.hass.config_entries.async_entry_for_domain_unique_id(
            getattr(self, "domain", None), self._unique_id
        )
        if existing is not None:
            raise AbortFlow("already_configured")


class _OptionsFlow(_FlowHandlerBase):
    """Minimal stand-in for homeassistant.config_entries.OptionsFlow."""

    config_entry: _ConfigEntry
    hass: _HomeAssistant


class _OptionsFlowWithReload(_OptionsFlow):
    """Minimal stand-in for homeassistant.config_entries.OptionsFlowWithReload."""

    automatic_reload = True


_ha_config_entries = MagicMock()
_ha_config_entries.ConfigEntry = _ConfigEntry
_ha_config_entries.ConfigFlow = _ConfigFlow
_ha_config_entries.OptionsFlow = _OptionsFlow
_ha_config_entries.OptionsFlowWithReload = _OptionsFlowWithReload
_ha_config_entries.ConfigFlowResult = dict

_ha_data_entry_flow = MagicMock()
_ha_data_entry_flow.AbortFlow = AbortFlow
_ha_data_entry_flow.section = section
_ha_data_entry_flow.Section = _FlowSection


# ---------------------------------------------------------------------------
# homeassistant.util.dt
# ---------------------------------------------------------------------------

_ha_util_dt = MagicMock()
_ha_util_dt.now = lambda: CLOCK.now()
_ha_util_dt.parse_datetime = _dt.datetime.fromisoformat

_ha_util = MagicMock()
_ha_util.dt = _ha_util_dt
_ha_util.unit_conversion = _ha_util_unit_conversion


# ---------------------------------------------------------------------------
# Assemble sys.modules
# ---------------------------------------------------------------------------

_ha_helpers = MagicMock()
_ha_helpers.event = _ha_event
_ha_helpers.config_validation = _ha_cv
_ha_helpers.selector = _ha_selector
_ha_helpers.update_coordinator = _ha_update_coordinator
_ha_helpers.device_registry = _ha_device_registry
_ha_helpers.entity_platform = _ha_entity_platform
_ha_helpers.entity_registry = _ha_entity_registry
_ha_helpers.entity = _ha_entity
_ha_helpers.restore_state = _ha_restore_state

_ha_top = MagicMock()
_ha_top.config_entries = _ha_config_entries

_ha_components = MagicMock()
_ha_components.climate = _ha_components_climate
_ha_components.number = _ha_components_number
_ha_components.sensor = _ha_components_sensor
_ha_components.diagnostics = _ha_components_diagnostics

sys.modules.update(
    {
        "homeassistant": _ha_top,
        "homeassistant.core": _ha_core,
        "homeassistant.const": _ha_const,
        "homeassistant.exceptions": _ha_exceptions,
        "homeassistant.config_entries": _ha_config_entries,
        "homeassistant.data_entry_flow": _ha_data_entry_flow,
        "homeassistant.helpers": _ha_helpers,
        "homeassistant.helpers.event": _ha_event,
        "homeassistant.helpers.config_validation": _ha_cv,
        "homeassistant.helpers.selector": _ha_selector,
        "homeassistant.helpers.update_coordinator": _ha_update_coordinator,
        "homeassistant.helpers.device_registry": _ha_device_registry,
        "homeassistant.helpers.entity_platform": _ha_entity_platform,
        "homeassistant.helpers.entity_registry": _ha_entity_registry,
        "homeassistant.helpers.entity": _ha_entity,
        "homeassistant.helpers.restore_state": _ha_restore_state,
        "homeassistant.components": _ha_components,
        "homeassistant.components.climate": _ha_components_climate,
        "homeassistant.components.number": _ha_components_number,
        "homeassistant.components.sensor": _ha_components_sensor,
        "homeassistant.components.diagnostics": _ha_components_diagnostics,
        "homeassistant.util": _ha_util,
        "homeassistant.util.dt": _ha_util_dt,
        "homeassistant.util.unit_conversion": _ha_util_unit_conversion,
    }
)


@pytest.fixture(autouse=True)
def _reset_test_globals():
    """Reset fake clock, timers, listeners, and entity registry before every test."""
    CLOCK.current = _dt.datetime(2026, 12, 25, 12, 0, 0, tzinfo=_dt.timezone.utc)
    SCHEDULED_TIMERS.clear()
    INTERVAL_TIMERS.clear()
    STATE_LISTENERS.clear()
    ENTITY_REGISTRY.entities.clear()
    yield
