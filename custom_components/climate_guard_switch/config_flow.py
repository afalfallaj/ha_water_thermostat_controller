"""Config and Options flows for Water Thermostat Controller."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from .const import (
    CHANNEL_COOL,
    CHANNEL_HEAT,
    CHANNEL_KEYS,
    CONF_COOL_ALLOWED_WEATHER_STATES,
    CONF_COOL_COOLDOWN_MINUTES,
    CONF_COOL_MIN_CYCLE_MINUTES,
    CONF_COOL_RUN_LIMIT_MINUTES,
    CONF_COOL_START_ABOVE_TARGET,
    CONF_COOL_STOP_BELOW_TARGET,
    CONF_COOL_SUN_ENTITY,
    CONF_COOL_WEATHER_ENTITY,
    CONF_COOLER_SWITCH,
    CONF_HEAT_ALLOWED_WEATHER_STATES,
    CONF_HEAT_COOLDOWN_MINUTES,
    CONF_HEAT_MIN_CYCLE_MINUTES,
    CONF_HEAT_RUN_LIMIT_MINUTES,
    CONF_HEAT_START_BELOW_TARGET,
    CONF_HEAT_STOP_ABOVE_TARGET,
    CONF_HEAT_SUN_ENTITY,
    CONF_HEAT_WEATHER_ENTITY,
    CONF_HEATER_SWITCH,
    CONF_KEEP_ALIVE_INTERVAL_SECONDS,
    CONF_MAX_TEMP,
    CONF_MIN_TEMP,
    CONF_TARGET_TEMP_STEP,
    CONF_TEMPERATURE_SENSOR,
    DEFAULT_COOL_COOLDOWN_MINUTES,
    DEFAULT_COOL_MIN_CYCLE_MINUTES,
    DEFAULT_COOL_RUN_LIMIT_MINUTES,
    DEFAULT_COOL_START_ABOVE_TARGET,
    DEFAULT_COOL_STOP_BELOW_TARGET,
    DEFAULT_HEAT_COOLDOWN_MINUTES,
    DEFAULT_HEAT_MIN_CYCLE_MINUTES,
    DEFAULT_HEAT_RUN_LIMIT_MINUTES,
    DEFAULT_HEAT_START_BELOW_TARGET,
    DEFAULT_HEAT_STOP_ABOVE_TARGET,
    DEFAULT_KEEP_ALIVE_INTERVAL_SECONDS,
    DEFAULT_MAX_TEMP,
    DEFAULT_MIN_TEMP,
    DEFAULT_TARGET_TEMP,
    DEFAULT_TARGET_TEMP_STEP,
    DOMAIN,
    INTEGRATION_NAME,
    LIMIT_MAX_MINUTES,
    LIMIT_MIN_MINUTES,
    MAX_KEEP_ALIVE_INTERVAL_SECONDS,
    MAX_TEMP_OFFSET,
    MIN_CYCLE_MAX_MINUTES,
    MIN_CYCLE_MIN_MINUTES,
    MIN_KEEP_ALIVE_INTERVAL_SECONDS,
    MIN_TEMP_OFFSET,
    SECTION_GATES,
    SECTION_PROTECTION,
    SECTION_TEMPERATURE_BAND,
    SECTION_THERMOSTAT_LIMITS,
    WEATHER_STATES,
)
from .history import entry_config

_STEP1_SECTIONS = (SECTION_THERMOSTAT_LIMITS,)
_CHANNEL_SECTIONS = (SECTION_TEMPERATURE_BAND, SECTION_PROTECTION, SECTION_GATES)


def _optional_entity_field(key: str, default: str | None) -> vol.Optional:
    """Build an optional voluptuous key without passing None as a selector default."""
    if default:
        return vol.Optional(key, description={"suggested_value": default})
    return vol.Optional(key)


def _flatten_sections(
    user_input: dict[str, Any],
    section_names: tuple[str, ...],
) -> dict[str, Any]:
    """Flatten nested data_entry_flow.section dicts while still accepting flat dicts."""
    flat: dict[str, Any] = {}
    for key, value in user_input.items():
        if key in section_names and isinstance(value, dict):
            flat.update(value)
        else:
            flat[key] = value
    return flat


def _step1_schema(
    defaults: dict[str, Any] | None = None,
    *,
    is_options: bool = False,
    temp_unit: str = "°C",
) -> vol.Schema:
    """Build Step 1 schema (top-level entity bindings + grouped limits section)."""
    d = defaults or {}
    fields: dict[Any, Any] = {}
    if not is_options:
        fields[vol.Required(CONF_NAME, default=d.get(CONF_NAME, INTEGRATION_NAME))] = (
            selector.TextSelector()
        )

    fields[
        vol.Required(
            CONF_TEMPERATURE_SENSOR,
            default=d.get(CONF_TEMPERATURE_SENSOR),
        )
    ] = selector.EntitySelector(
        selector.EntitySelectorConfig(
            domain="sensor",
            device_class=SensorDeviceClass.TEMPERATURE,
        )
    )
    fields[_optional_entity_field(CONF_HEATER_SWITCH, d.get(CONF_HEATER_SWITCH))] = (
        selector.EntitySelector(selector.EntitySelectorConfig(domain="switch"))
    )
    fields[_optional_entity_field(CONF_COOLER_SWITCH, d.get(CONF_COOLER_SWITCH))] = (
        selector.EntitySelector(selector.EntitySelectorConfig(domain="switch"))
    )

    limits_fields: dict[Any, Any] = {
        vol.Required(
            CONF_MIN_TEMP, default=d.get(CONF_MIN_TEMP, DEFAULT_MIN_TEMP)
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=-20,
                max=100,
                step=0.5,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement=temp_unit,
            )
        ),
        vol.Required(
            CONF_MAX_TEMP, default=d.get(CONF_MAX_TEMP, DEFAULT_MAX_TEMP)
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=-20,
                max=120,
                step=0.5,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement=temp_unit,
            )
        ),
        vol.Required(
            CONF_TARGET_TEMP_STEP,
            default=d.get(CONF_TARGET_TEMP_STEP, DEFAULT_TARGET_TEMP_STEP),
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0.1,
                max=5.0,
                step=0.1,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement=temp_unit,
            )
        ),
        vol.Required(
            CONF_KEEP_ALIVE_INTERVAL_SECONDS,
            default=d.get(
                CONF_KEEP_ALIVE_INTERVAL_SECONDS, DEFAULT_KEEP_ALIVE_INTERVAL_SECONDS
            ),
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=MIN_KEEP_ALIVE_INTERVAL_SECONDS,
                max=MAX_KEEP_ALIVE_INTERVAL_SECONDS,
                step=1,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="s",
            )
        ),
    }
    fields[vol.Required(SECTION_THERMOSTAT_LIMITS)] = section(
        vol.Schema(limits_fields),
        {"collapsed": False},
    )
    return vol.Schema(fields)


def _channel_schema(
    channel: str,
    defaults: dict[str, Any] | None = None,
    *,
    is_options: bool = False,
    temp_unit: str = "°C",
) -> vol.Schema:
    """Build Step 2 (heating) or Step 3 (cooling) schema with grouped card sections."""
    d = defaults or {}
    if channel == CHANNEL_HEAT:
        start_key = CONF_HEAT_START_BELOW_TARGET
        stop_key = CONF_HEAT_STOP_ABOVE_TARGET
        min_cycle_key = CONF_HEAT_MIN_CYCLE_MINUTES
        run_limit_key = CONF_HEAT_RUN_LIMIT_MINUTES
        cooldown_key = CONF_HEAT_COOLDOWN_MINUTES
        sun_key = CONF_HEAT_SUN_ENTITY
        weather_key = CONF_HEAT_WEATHER_ENTITY
        states_key = CONF_HEAT_ALLOWED_WEATHER_STATES
        def_start = DEFAULT_HEAT_START_BELOW_TARGET
        def_stop = DEFAULT_HEAT_STOP_ABOVE_TARGET
        def_min_cycle = DEFAULT_HEAT_MIN_CYCLE_MINUTES
        def_run_limit = DEFAULT_HEAT_RUN_LIMIT_MINUTES
        def_cooldown = DEFAULT_HEAT_COOLDOWN_MINUTES
    else:
        start_key = CONF_COOL_START_ABOVE_TARGET
        stop_key = CONF_COOL_STOP_BELOW_TARGET
        min_cycle_key = CONF_COOL_MIN_CYCLE_MINUTES
        run_limit_key = CONF_COOL_RUN_LIMIT_MINUTES
        cooldown_key = CONF_COOL_COOLDOWN_MINUTES
        sun_key = CONF_COOL_SUN_ENTITY
        weather_key = CONF_COOL_WEATHER_ENTITY
        states_key = CONF_COOL_ALLOWED_WEATHER_STATES
        def_start = DEFAULT_COOL_START_ABOVE_TARGET
        def_stop = DEFAULT_COOL_STOP_BELOW_TARGET
        def_min_cycle = DEFAULT_COOL_MIN_CYCLE_MINUTES
        def_run_limit = DEFAULT_COOL_RUN_LIMIT_MINUTES
        def_cooldown = DEFAULT_COOL_COOLDOWN_MINUTES

    band_fields: dict[Any, Any] = {
        vol.Required(start_key, default=d.get(start_key, def_start)): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=MIN_TEMP_OFFSET,
                max=MAX_TEMP_OFFSET,
                step=0.1,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement=temp_unit,
            )
        ),
        vol.Required(stop_key, default=d.get(stop_key, def_stop)): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=MIN_TEMP_OFFSET,
                max=MAX_TEMP_OFFSET,
                step=0.1,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement=temp_unit,
            )
        ),
    }

    protection_fields: dict[Any, Any] = {
        vol.Required(
            min_cycle_key, default=d.get(min_cycle_key, def_min_cycle)
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=MIN_CYCLE_MIN_MINUTES,
                max=MIN_CYCLE_MAX_MINUTES,
                step=1,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="min",
            )
        ),
    }
    if not is_options:
        # In OptionsFlow these are omitted so live number.* slider values are never clobbered
        protection_fields[
            vol.Required(run_limit_key, default=d.get(run_limit_key, def_run_limit))
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=LIMIT_MIN_MINUTES,
                max=LIMIT_MAX_MINUTES,
                step=1,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="min",
            )
        )
        protection_fields[
            vol.Required(cooldown_key, default=d.get(cooldown_key, def_cooldown))
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=LIMIT_MIN_MINUTES,
                max=LIMIT_MAX_MINUTES,
                step=1,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="min",
            )
        )

    gate_fields: dict[Any, Any] = {
        _optional_entity_field(sun_key, d.get(sun_key)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sun")
        ),
        _optional_entity_field(weather_key, d.get(weather_key)): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="weather")
        ),
        vol.Optional(
            states_key,
            default=list(d.get(states_key) or []),
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=list(WEATHER_STATES),
                multiple=True,
                mode=selector.SelectSelectorMode.DROPDOWN,
                translation_key="weather_state",
            )
        ),
    }

    return vol.Schema(
        {
            vol.Required(SECTION_TEMPERATURE_BAND): section(
                vol.Schema(band_fields),
                {"collapsed": False},
            ),
            vol.Required(SECTION_PROTECTION): section(
                vol.Schema(protection_fields),
                {"collapsed": False},
            ),
            vol.Required(SECTION_GATES): section(
                vol.Schema(gate_fields),
                {
                    "collapsed": not bool(
                        d.get(sun_key) or d.get(weather_key) or d.get(states_key)
                    )
                },
            ),
        }
    )


def _validate_step1(
    flat_input: dict[str, Any],
    existing_entries: list[config_entries.ConfigEntry],
    *,
    exclude_entry_id: str | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    """Validate Step 1 inputs and check cross-entry relay collisions."""
    errors: dict[str, str] = {}
    placeholders: dict[str, str] = {}

    heater = flat_input.get(CONF_HEATER_SWITCH) or None
    cooler = flat_input.get(CONF_COOLER_SWITCH) or None
    min_temp = float(flat_input.get(CONF_MIN_TEMP, DEFAULT_MIN_TEMP))
    max_temp = float(flat_input.get(CONF_MAX_TEMP, DEFAULT_MAX_TEMP))

    if not heater and not cooler:
        errors["base"] = "no_relay_configured"
    elif heater and cooler and heater == cooler:
        errors[CONF_COOLER_SWITCH] = "same_heater_and_cooler"

    if min_temp >= max_temp:
        # Placed on "base" because min_temp/max_temp live inside a section
        errors["base"] = "invalid_temp_range"

    if not errors:
        used_relays: set[str] = set()
        for entry in existing_entries:
            if exclude_entry_id is not None and entry.entry_id == exclude_entry_id:
                continue
            merged = entry_config(entry)
            if merged.get(CONF_HEATER_SWITCH):
                used_relays.add(str(merged[CONF_HEATER_SWITCH]))
            if merged.get(CONF_COOLER_SWITCH):
                used_relays.add(str(merged[CONF_COOLER_SWITCH]))
        if heater and heater in used_relays:
            errors[CONF_HEATER_SWITCH] = "relay_already_configured"
            placeholders["relay_entity"] = heater
        elif cooler and cooler in used_relays:
            errors[CONF_COOLER_SWITCH] = "relay_already_configured"
            placeholders["relay_entity"] = cooler

    return errors, placeholders


def _normalize_step1(user_input: dict[str, Any], *, is_options: bool) -> dict[str, Any]:
    """Flatten Step 1 sections and explicitly set cleared optional relays to None."""
    flat = _flatten_sections(user_input, _STEP1_SECTIONS)
    cleaned: dict[str, Any] = {
        CONF_TEMPERATURE_SENSOR: flat[CONF_TEMPERATURE_SENSOR],
        CONF_HEATER_SWITCH: flat.get(CONF_HEATER_SWITCH) or None,
        CONF_COOLER_SWITCH: flat.get(CONF_COOLER_SWITCH) or None,
        CONF_MIN_TEMP: float(flat[CONF_MIN_TEMP]),
        CONF_MAX_TEMP: float(flat[CONF_MAX_TEMP]),
        CONF_TARGET_TEMP_STEP: float(flat[CONF_TARGET_TEMP_STEP]),
        CONF_KEEP_ALIVE_INTERVAL_SECONDS: int(flat[CONF_KEEP_ALIVE_INTERVAL_SECONDS]),
    }
    if not is_options:
        cleaned[CONF_NAME] = flat[CONF_NAME]
    return cleaned


def _normalize_channel_input(
    channel: str,
    user_input: dict[str, Any],
    *,
    is_options: bool,
) -> dict[str, Any]:
    """Flatten channel sections and null out cleared optional entities."""
    keys = CHANNEL_KEYS[channel]
    start_key = str(keys["start_offset"])
    stop_key = str(keys["stop_offset"])
    min_cycle_key = str(keys["min_cycle"])
    run_limit_key = str(keys["run_limit"])
    cooldown_key = str(keys["cooldown"])
    sun_key = str(keys["sun_entity"])
    weather_key = str(keys["weather_entity"])
    states_key = str(keys["allowed_weather_states"])

    flat = _flatten_sections(user_input, _CHANNEL_SECTIONS)
    cleaned: dict[str, Any] = {
        start_key: float(flat[start_key]),
        stop_key: float(flat[stop_key]),
        min_cycle_key: int(flat[min_cycle_key]),
        sun_key: flat.get(sun_key) or None,
        weather_key: flat.get(weather_key) or None,
        states_key: list(flat.get(states_key) or []),
    }
    if not is_options:
        cleaned[run_limit_key] = int(flat[run_limit_key])
        cleaned[cooldown_key] = int(flat[cooldown_key])
    return cleaned


def _validate_channel(
    channel: str,
    cleaned: dict[str, Any],
    *,
    existing_run_limit: int | None = None,
) -> dict[str, str]:
    """Validate that run_limit, when enabled, is not shorter than min_cycle."""
    errors: dict[str, str] = {}
    keys = CHANNEL_KEYS[channel]
    min_cycle_key = str(keys["min_cycle"])
    run_limit_key = str(keys["run_limit"])
    min_cycle = int(cleaned[min_cycle_key])
    run_limit = (
        int(cleaned[run_limit_key])
        if run_limit_key in cleaned
        else int(existing_run_limit if existing_run_limit is not None else keys["default_run_limit"])
    )
    if 0 < run_limit < min_cycle:
        # Placed on "base" because min_cycle/run_limit live inside a section
        errors["base"] = "run_limit_below_min_cycle"
    return errors


def _total_steps(data: dict[str, Any]) -> int:
    return 1 + int(bool(data.get(CONF_HEATER_SWITCH))) + int(bool(data.get(CONF_COOLER_SWITCH)))


def _channel_placeholders(
    channel: str,
    data: dict[str, Any],
    *,
    step_num: int,
    sample_target: float,
    temp_unit: str,
) -> dict[str, str]:
    """Build dynamic Markdown context & sample temperature-band preview placeholders."""
    keys = CHANNEL_KEYS[channel]
    relay = str(data.get(str(keys["relay"])) or "")
    start_offset = float(data.get(str(keys["start_offset"]), keys["default_start_offset"]))
    stop_offset = float(data.get(str(keys["stop_offset"]), keys["default_stop_offset"]))
    if channel == CHANNEL_HEAT:
        start_at = sample_target - start_offset
        stop_at = sample_target + stop_offset
    else:
        start_at = sample_target + start_offset
        stop_at = sample_target - stop_offset
    return {
        "step_num": str(step_num),
        "total_steps": str(_total_steps(data)),
        "relay_entity": relay,
        "sample_target": f"{sample_target:.1f}",
        "sample_start_at": f"{start_at:.1f}",
        "sample_stop_at": f"{stop_at:.1f}",
        "unit": temp_unit,
    }


def _make_unique_id(data: dict[str, Any]) -> str:
    sensor = data.get(CONF_TEMPERATURE_SENSOR) or ""
    heater = data.get(CONF_HEATER_SWITCH) or ""
    cooler = data.get(CONF_COOLER_SWITCH) or ""
    return f"{sensor}__{heater}__{cooler}"


def _temp_unit(hass: Any) -> str:
    try:
        return str(hass.config.units.temperature_unit)
    except AttributeError:
        return "°C"


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the initial 2-or-3-step config flow for Water Thermostat Controller."""

    VERSION = 1
    MINOR_VERSION = 1

    def __init__(self) -> None:
        super().__init__()
        self._data: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        temp_unit = _temp_unit(self.hass)
        placeholders: dict[str, str] = {"unit": temp_unit}
        defaults = dict(self._data)

        if user_input is not None:
            flat = _flatten_sections(user_input, _STEP1_SECTIONS)
            defaults.update(flat)
            errors, err_placeholders = _validate_step1(
                flat, list(self._async_current_entries())
            )
            placeholders.update(err_placeholders)
            if not errors:
                self._data = _normalize_step1(user_input, is_options=False)
                if self._data.get(CONF_HEATER_SWITCH):
                    return await self.async_step_heating()
                return await self.async_step_cooling()

        return self.async_show_form(
            step_id="user",
            data_schema=_step1_schema(defaults, is_options=False, temp_unit=temp_unit),
            errors=errors,
            description_placeholders=placeholders,
            last_step=False,
        )

    async def async_step_heating(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        temp_unit = _temp_unit(self.hass)
        defaults = dict(self._data)
        has_cooler = bool(self._data.get(CONF_COOLER_SWITCH))

        if user_input is not None:
            cleaned = _normalize_channel_input(CHANNEL_HEAT, user_input, is_options=False)
            defaults.update(cleaned)
            errors = _validate_channel(CHANNEL_HEAT, cleaned)
            if not errors:
                self._data.update(cleaned)
                if has_cooler:
                    return await self.async_step_cooling()
                return await self._async_finish()

        placeholders = _channel_placeholders(
            CHANNEL_HEAT,
            defaults,
            step_num=2,
            sample_target=DEFAULT_TARGET_TEMP,
            temp_unit=temp_unit,
        )
        return self.async_show_form(
            step_id="heating",
            data_schema=_channel_schema(
                CHANNEL_HEAT, defaults, is_options=False, temp_unit=temp_unit
            ),
            errors=errors,
            description_placeholders=placeholders,
            last_step=not has_cooler,
        )

    async def async_step_cooling(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        temp_unit = _temp_unit(self.hass)
        step_num = 3 if self._data.get(CONF_HEATER_SWITCH) else 2
        defaults = dict(self._data)

        if user_input is not None:
            cleaned = _normalize_channel_input(CHANNEL_COOL, user_input, is_options=False)
            defaults.update(cleaned)
            errors = _validate_channel(CHANNEL_COOL, cleaned)
            if not errors:
                self._data.update(cleaned)
                return await self._async_finish()

        placeholders = _channel_placeholders(
            CHANNEL_COOL,
            defaults,
            step_num=step_num,
            sample_target=DEFAULT_TARGET_TEMP,
            temp_unit=temp_unit,
        )
        return self.async_show_form(
            step_id="cooling",
            data_schema=_channel_schema(
                CHANNEL_COOL, defaults, is_options=False, temp_unit=temp_unit
            ),
            errors=errors,
            description_placeholders=placeholders,
            last_step=True,
        )

    async def _async_finish(self) -> config_entries.ConfigFlowResult:
        await self.async_set_unique_id(_make_unique_id(self._data))
        self._abort_if_unique_id_configured()
        title = str(self._data.pop(CONF_NAME, INTEGRATION_NAME))
        return self.async_create_entry(title=title, data=self._data)

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> OptionsFlowHandler:
        """Create the options flow handler."""
        return OptionsFlowHandler()


class OptionsFlowHandler(config_entries.OptionsFlowWithReload):
    """Handle options edits while preserving live number.* run-limit/cooldown values."""

    def __init__(self) -> None:
        super().__init__()
        self._pending: dict[str, Any] = {}

    def _current(self) -> dict[str, Any]:
        return {**entry_config(self.config_entry), **self._pending}

    def _sample_target(self) -> float:
        coord = getattr(self.config_entry, "runtime_data", None)
        if coord is not None and getattr(coord, "target_temperature", None) is not None:
            return float(coord.target_temperature)
        return DEFAULT_TARGET_TEMP

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        temp_unit = _temp_unit(self.hass)
        current = self._current()
        placeholders: dict[str, str] = {"unit": temp_unit}

        if user_input is not None:
            flat = _flatten_sections(user_input, _STEP1_SECTIONS)
            current.update(flat)
            errors, err_placeholders = _validate_step1(
                flat,
                list(self.hass.config_entries.async_entries(DOMAIN)),
                exclude_entry_id=self.config_entry.entry_id,
            )
            placeholders.update(err_placeholders)
            if not errors:
                self._pending = _normalize_step1(user_input, is_options=True)
                if self._pending.get(CONF_HEATER_SWITCH):
                    return await self.async_step_heating()
                return await self.async_step_cooling()

        return self.async_show_form(
            step_id="init",
            data_schema=_step1_schema(current, is_options=True, temp_unit=temp_unit),
            errors=errors,
            description_placeholders=placeholders,
            last_step=False,
        )

    async def async_step_heating(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        temp_unit = _temp_unit(self.hass)
        current = self._current()
        has_cooler = bool(self._pending.get(CONF_COOLER_SWITCH))

        if user_input is not None:
            cleaned = _normalize_channel_input(CHANNEL_HEAT, user_input, is_options=True)
            current.update(cleaned)
            existing_run_limit = entry_config(self.config_entry).get(
                CONF_HEAT_RUN_LIMIT_MINUTES, DEFAULT_HEAT_RUN_LIMIT_MINUTES
            )
            errors = _validate_channel(
                CHANNEL_HEAT, cleaned, existing_run_limit=int(existing_run_limit)
            )
            if not errors:
                self._pending.update(cleaned)
                if has_cooler:
                    return await self.async_step_cooling()
                return self._save_options()

        placeholders = _channel_placeholders(
            CHANNEL_HEAT,
            current,
            step_num=2,
            sample_target=self._sample_target(),
            temp_unit=temp_unit,
        )
        return self.async_show_form(
            step_id="heating",
            data_schema=_channel_schema(
                CHANNEL_HEAT, current, is_options=True, temp_unit=temp_unit
            ),
            errors=errors,
            description_placeholders=placeholders,
            last_step=not has_cooler,
        )

    async def async_step_cooling(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        temp_unit = _temp_unit(self.hass)
        current = self._current()
        step_num = 3 if self._pending.get(CONF_HEATER_SWITCH) else 2

        if user_input is not None:
            cleaned = _normalize_channel_input(CHANNEL_COOL, user_input, is_options=True)
            current.update(cleaned)
            existing_run_limit = entry_config(self.config_entry).get(
                CONF_COOL_RUN_LIMIT_MINUTES, DEFAULT_COOL_RUN_LIMIT_MINUTES
            )
            errors = _validate_channel(
                CHANNEL_COOL, cleaned, existing_run_limit=int(existing_run_limit)
            )
            if not errors:
                self._pending.update(cleaned)
                return self._save_options()

        placeholders = _channel_placeholders(
            CHANNEL_COOL,
            current,
            step_num=step_num,
            sample_target=self._sample_target(),
            temp_unit=temp_unit,
        )
        return self.async_show_form(
            step_id="cooling",
            data_schema=_channel_schema(
                CHANNEL_COOL, current, is_options=True, temp_unit=temp_unit
            ),
            errors=errors,
            description_placeholders=placeholders,
            last_step=True,
        )

    def _save_options(self) -> config_entries.ConfigFlowResult:
        # Merge onto existing options so live number.* slider values survive unchanged
        merged = {**self.config_entry.options, **self._pending}
        return self.async_create_entry(title="", data=merged)
