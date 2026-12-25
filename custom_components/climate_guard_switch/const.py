"""Constants for the Water Thermostat Controller integration."""
from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "climate_guard_switch"
INTEGRATION_NAME = "Water Thermostat Controller"

PLATFORMS: list[Platform] = [Platform.CLIMATE, Platform.NUMBER, Platform.SENSOR]

# Channels and collapsible form sections
CHANNEL_HEAT = "heat"
CHANNEL_COOL = "cool"
SECTION_THERMOSTAT_LIMITS = "thermostat_limits"
SECTION_TEMPERATURE_BAND = "temperature_band"
SECTION_PROTECTION = "protection"
SECTION_GATES = "gates"

# Core configuration keys (Step 1)
CONF_TEMPERATURE_SENSOR = "temperature_sensor"
CONF_HEATER_SWITCH = "heater_switch"
CONF_COOLER_SWITCH = "cooler_switch"
CONF_MIN_TEMP = "min_temp"
CONF_MAX_TEMP = "max_temp"
CONF_TARGET_TEMP_STEP = "target_temp_step"
CONF_KEEP_ALIVE_INTERVAL_SECONDS = "keep_alive_interval_seconds"

# Heating configuration / option keys (Step 2)
CONF_HEAT_START_BELOW_TARGET = "heat_start_below_target"
CONF_HEAT_STOP_ABOVE_TARGET = "heat_stop_above_target"
CONF_HEAT_MIN_CYCLE_MINUTES = "heat_min_cycle_minutes"
CONF_HEAT_RUN_LIMIT_MINUTES = "heat_run_limit_minutes"
CONF_HEAT_COOLDOWN_MINUTES = "heat_cooldown_minutes"
CONF_HEAT_SUN_ENTITY = "heat_sun_entity"
CONF_HEAT_WEATHER_ENTITY = "heat_weather_entity"
CONF_HEAT_ALLOWED_WEATHER_STATES = "heat_allowed_weather_states"

# Cooling configuration / option keys (Step 3)
CONF_COOL_START_ABOVE_TARGET = "cool_start_above_target"
CONF_COOL_STOP_BELOW_TARGET = "cool_stop_below_target"
CONF_COOL_MIN_CYCLE_MINUTES = "cool_min_cycle_minutes"
CONF_COOL_RUN_LIMIT_MINUTES = "cool_run_limit_minutes"
CONF_COOL_COOLDOWN_MINUTES = "cool_cooldown_minutes"
CONF_COOL_SUN_ENTITY = "cool_sun_entity"
CONF_COOL_WEATHER_ENTITY = "cool_weather_entity"
CONF_COOL_ALLOWED_WEATHER_STATES = "cool_allowed_weather_states"

# Defaults and ranges
DEFAULT_MIN_TEMP = 10.0
DEFAULT_MAX_TEMP = 60.0
DEFAULT_TARGET_TEMP = 30.0
DEFAULT_TARGET_TEMP_STEP = 0.5
DEFAULT_KEEP_ALIVE_INTERVAL_SECONDS = 30
MIN_KEEP_ALIVE_INTERVAL_SECONDS = 0
MAX_KEEP_ALIVE_INTERVAL_SECONDS = 3600

DEFAULT_HEAT_START_BELOW_TARGET = 2.0
DEFAULT_HEAT_STOP_ABOVE_TARGET = 0.5
DEFAULT_HEAT_MIN_CYCLE_MINUTES = 5
DEFAULT_HEAT_RUN_LIMIT_MINUTES = 10
DEFAULT_HEAT_COOLDOWN_MINUTES = 30

DEFAULT_COOL_START_ABOVE_TARGET = 2.0
DEFAULT_COOL_STOP_BELOW_TARGET = 0.5
DEFAULT_COOL_MIN_CYCLE_MINUTES = 5
DEFAULT_COOL_RUN_LIMIT_MINUTES = 0
DEFAULT_COOL_COOLDOWN_MINUTES = 0

MIN_TEMP_OFFSET = 0.0
MAX_TEMP_OFFSET = 15.0
MIN_CYCLE_MIN_MINUTES = 0
MIN_CYCLE_MAX_MINUTES = 60
LIMIT_MIN_MINUTES = 0
LIMIT_MAX_MINUTES = 1440

# Margin added to async_call_later delays so callbacks fire strictly past elapsed >= limit
TIMER_MARGIN_SECONDS = 0.05

# Sun entity active state required when a sun gate is configured
SUN_ABOVE_HORIZON = "above_horizon"

# Standard Home Assistant weather conditions
WEATHER_STATES: tuple[str, ...] = (
    "clear-night",
    "cloudy",
    "exceptional",
    "fog",
    "hail",
    "lightning",
    "lightning-rainy",
    "partlycloudy",
    "pouring",
    "rainy",
    "snowy",
    "snowy-rainy",
    "sunny",
    "windy",
    "windy-variant",
)

# Truthful phase values (sensor.<name>_status)
STATUS_OFF = "off"
STATUS_IDLE = "idle"
STATUS_HEATING = "heating"
STATUS_COOLING = "cooling"

ALL_STATUS_VALUES: tuple[str, ...] = (
    STATUS_OFF,
    STATUS_IDLE,
    STATUS_HEATING,
    STATUS_COOLING,
)

# Dedicated reason values (sensor.<name>_reason)
REASON_OFF = "off"
REASON_DEMAND = "demand"
REASON_MIN_CYCLE_HOLD = "min_cycle_hold"
REASON_TARGET_REACHED = "target_reached"
REASON_WITHIN_BAND = "within_band"
REASON_COOLDOWN = "cooldown"
REASON_MIN_CYCLE_WAIT = "min_cycle_wait"
REASON_RUN_LIMIT_REACHED = "run_limit_reached"
REASON_SUN_BELOW_HORIZON = "sun_below_horizon"
REASON_WEATHER_BLOCKED = "weather_blocked"
REASON_SUN_AND_WEATHER_BLOCKED = "sun_and_weather_blocked"
REASON_SENSOR_UNAVAILABLE = "sensor_unavailable"
REASON_RELAY_UNAVAILABLE = "relay_unavailable"
REASON_INTERLOCK_BLOCKED = "interlock_blocked"
REASON_RELAY_OVERRIDE_OFF = "relay_override_off"

ALL_REASON_VALUES: tuple[str, ...] = (
    REASON_OFF,
    REASON_DEMAND,
    REASON_MIN_CYCLE_HOLD,
    REASON_TARGET_REACHED,
    REASON_WITHIN_BAND,
    REASON_COOLDOWN,
    REASON_MIN_CYCLE_WAIT,
    REASON_RUN_LIMIT_REACHED,
    REASON_SUN_BELOW_HORIZON,
    REASON_WEATHER_BLOCKED,
    REASON_SUN_AND_WEATHER_BLOCKED,
    REASON_SENSOR_UNAVAILABLE,
    REASON_RELAY_UNAVAILABLE,
    REASON_INTERLOCK_BLOCKED,
    REASON_RELAY_OVERRIDE_OFF,
)

# Per-channel key mapping helper
CHANNEL_KEYS: dict[str, dict[str, str | float | int]] = {
    CHANNEL_HEAT: {
        "relay": CONF_HEATER_SWITCH,
        "start_offset": CONF_HEAT_START_BELOW_TARGET,
        "stop_offset": CONF_HEAT_STOP_ABOVE_TARGET,
        "min_cycle": CONF_HEAT_MIN_CYCLE_MINUTES,
        "run_limit": CONF_HEAT_RUN_LIMIT_MINUTES,
        "cooldown": CONF_HEAT_COOLDOWN_MINUTES,
        "sun_entity": CONF_HEAT_SUN_ENTITY,
        "weather_entity": CONF_HEAT_WEATHER_ENTITY,
        "allowed_weather_states": CONF_HEAT_ALLOWED_WEATHER_STATES,
        "default_start_offset": DEFAULT_HEAT_START_BELOW_TARGET,
        "default_stop_offset": DEFAULT_HEAT_STOP_ABOVE_TARGET,
        "default_min_cycle": DEFAULT_HEAT_MIN_CYCLE_MINUTES,
        "default_run_limit": DEFAULT_HEAT_RUN_LIMIT_MINUTES,
        "default_cooldown": DEFAULT_HEAT_COOLDOWN_MINUTES,
    },
    CHANNEL_COOL: {
        "relay": CONF_COOLER_SWITCH,
        "start_offset": CONF_COOL_START_ABOVE_TARGET,
        "stop_offset": CONF_COOL_STOP_BELOW_TARGET,
        "min_cycle": CONF_COOL_MIN_CYCLE_MINUTES,
        "run_limit": CONF_COOL_RUN_LIMIT_MINUTES,
        "cooldown": CONF_COOL_COOLDOWN_MINUTES,
        "sun_entity": CONF_COOL_SUN_ENTITY,
        "weather_entity": CONF_COOL_WEATHER_ENTITY,
        "allowed_weather_states": CONF_COOL_ALLOWED_WEATHER_STATES,
        "default_start_offset": DEFAULT_COOL_START_ABOVE_TARGET,
        "default_stop_offset": DEFAULT_COOL_STOP_BELOW_TARGET,
        "default_min_cycle": DEFAULT_COOL_MIN_CYCLE_MINUTES,
        "default_run_limit": DEFAULT_COOL_RUN_LIMIT_MINUTES,
        "default_cooldown": DEFAULT_COOL_COOLDOWN_MINUTES,
    },
}

# Number slider unique_id suffixes per channel
CHANNEL_NUMBER_KEYS: dict[str, tuple[tuple[str, str], ...]] = {
    CHANNEL_HEAT: (
        ("heat_run_limit", CONF_HEAT_RUN_LIMIT_MINUTES),
        ("heat_cooldown", CONF_HEAT_COOLDOWN_MINUTES),
    ),
    CHANNEL_COOL: (
        ("cool_run_limit", CONF_COOL_RUN_LIMIT_MINUTES),
        ("cool_cooldown", CONF_COOL_COOLDOWN_MINUTES),
    ),
}

# Trace sensor unique_id suffix per channel
CHANNEL_TRACE_SUFFIX: dict[str, str] = {
    CHANNEL_HEAT: "temperature_while_heating",
    CHANNEL_COOL: "temperature_while_cooling",
}
