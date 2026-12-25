"""Unified coordinator and safety state machine for Water Thermostat Controller."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.components.climate import HVACAction, HVACMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    EVENT_HOMEASSISTANT_STARTED,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CHANNEL_COOL,
    CHANNEL_HEAT,
    CHANNEL_KEYS,
    CONF_KEEP_ALIVE_INTERVAL_SECONDS,
    CONF_MAX_TEMP,
    CONF_MIN_TEMP,
    CONF_TARGET_TEMP_STEP,
    CONF_TEMPERATURE_SENSOR,
    DEFAULT_KEEP_ALIVE_INTERVAL_SECONDS,
    DEFAULT_MAX_TEMP,
    DEFAULT_MIN_TEMP,
    DEFAULT_TARGET_TEMP,
    DEFAULT_TARGET_TEMP_STEP,
    DOMAIN,
    REASON_COOLDOWN,
    REASON_DEMAND,
    REASON_INTERLOCK_BLOCKED,
    REASON_MIN_CYCLE_HOLD,
    REASON_MIN_CYCLE_WAIT,
    REASON_OFF,
    REASON_RELAY_OVERRIDE_OFF,
    REASON_RELAY_UNAVAILABLE,
    REASON_RUN_LIMIT_REACHED,
    REASON_SENSOR_UNAVAILABLE,
    REASON_SUN_AND_WEATHER_BLOCKED,
    REASON_SUN_BELOW_HORIZON,
    REASON_TARGET_REACHED,
    REASON_WEATHER_BLOCKED,
    REASON_WITHIN_BAND,
    SUN_ABOVE_HORIZON,
    TIMER_MARGIN_SECONDS,
)
from .history import entry_config, is_relay_available, is_relay_on, read_temperature

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChannelConfig:
    """Immutable configuration snapshot for a heating or cooling channel."""

    channel: str
    relay_entity: str
    start_offset: float
    stop_offset: float
    min_cycle_minutes: int
    run_limit_minutes: int
    cooldown_minutes: int
    sun_entity: str | None
    weather_entity: str | None
    allowed_weather_states: tuple[str, ...]


@dataclass
class ChannelState:
    """Mutable runtime state for a single heating or cooling channel."""

    is_active: bool = False
    run_start: datetime | None = None
    last_run: datetime | None = None
    run_limit_locked: bool = False
    cooldown_bypassed: bool = False
    pending_stop_reason: str | None = None
    off_confirmed: bool = False


class ClimateGuardCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Single-device guarded water thermostat coordinator."""

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN}_{config_entry.entry_id}",
            update_interval=None,
        )
        self.config_entry = config_entry
        self._eval_lock = asyncio.Lock()
        self._started = False
        self._shutting_down = False

        # Core thermostat state
        self.hvac_mode: HVACMode = HVACMode.OFF
        self._last_active_hvac_mode: HVACMode = (
            HVACMode.HEAT if self._channel_config(CHANNEL_HEAT) is not None else HVACMode.COOL
        )
        self.target_temperature: float = self._clamp_temp(DEFAULT_TARGET_TEMP)
        self.demand_active: bool = False
        self._reason: str = REASON_OFF
        self._blocked_reasons: list[str] = []

        # Independent per-channel runtime state
        self.channels: dict[str, ChannelState] = {
            CHANNEL_HEAT: ChannelState(),
            CHANNEL_COOL: ChannelState(),
        }

        # Listeners and 4 orthogonal timers
        self._unsub_state_listeners: list[Callable[[], None]] = []
        self._unsub_startup: Callable[[], None] | None = None
        self._unsub_keep_alive: Callable[[], None] | None = None
        self._unsub_run_limit: Callable[[], None] | None = None
        self._unsub_min_cycle: Callable[[], None] | None = None
        self._unsub_cooldown: Callable[[], None] | None = None

        self.data = self._build_snapshot()

    # ------------------------------------------------------------------
    # Live config properties (read from merged data + options)
    # ------------------------------------------------------------------

    @property
    def _cfg(self) -> dict[str, Any]:
        return entry_config(self.config_entry)

    @property
    def temperature_sensor(self) -> str | None:
        return self._cfg.get(CONF_TEMPERATURE_SENSOR)

    @property
    def min_temp(self) -> float:
        return float(self._cfg.get(CONF_MIN_TEMP, DEFAULT_MIN_TEMP))

    @property
    def max_temp(self) -> float:
        return float(self._cfg.get(CONF_MAX_TEMP, DEFAULT_MAX_TEMP))

    @property
    def target_temp_step(self) -> float:
        return float(self._cfg.get(CONF_TARGET_TEMP_STEP, DEFAULT_TARGET_TEMP_STEP))

    @property
    def keep_alive_interval_seconds(self) -> int:
        return max(
            0,
            int(self._cfg.get(CONF_KEEP_ALIVE_INTERVAL_SECONDS, DEFAULT_KEEP_ALIVE_INTERVAL_SECONDS)),
        )

    def _channel_config(self, channel: str) -> ChannelConfig | None:
        keys = CHANNEL_KEYS[channel]
        cfg = self._cfg
        relay = cfg.get(str(keys["relay"]))
        if not relay:
            return None
        allowed = cfg.get(str(keys["allowed_weather_states"])) or ()
        return ChannelConfig(
            channel=channel,
            relay_entity=str(relay),
            start_offset=float(cfg.get(str(keys["start_offset"]), keys["default_start_offset"])),
            stop_offset=float(cfg.get(str(keys["stop_offset"]), keys["default_stop_offset"])),
            min_cycle_minutes=max(
                0, int(cfg.get(str(keys["min_cycle"]), keys["default_min_cycle"]))
            ),
            run_limit_minutes=max(
                0, int(cfg.get(str(keys["run_limit"]), keys["default_run_limit"]))
            ),
            cooldown_minutes=max(
                0, int(cfg.get(str(keys["cooldown"]), keys["default_cooldown"]))
            ),
            sun_entity=cfg.get(str(keys["sun_entity"])) or None,
            weather_entity=cfg.get(str(keys["weather_entity"])) or None,
            allowed_weather_states=tuple(allowed),
        )

    @property
    def heat_config(self) -> ChannelConfig | None:
        return self._channel_config(CHANNEL_HEAT)

    @property
    def cool_config(self) -> ChannelConfig | None:
        return self._channel_config(CHANNEL_COOL)

    @property
    def available_hvac_modes(self) -> list[HVACMode]:
        modes = [HVACMode.OFF]
        if self.heat_config is not None:
            modes.append(HVACMode.HEAT)
        if self.cool_config is not None:
            modes.append(HVACMode.COOL)
        return modes

    @property
    def last_active_hvac_mode(self) -> HVACMode:
        if self._last_active_hvac_mode in self.available_hvac_modes and self._last_active_hvac_mode != HVACMode.OFF:
            return self._last_active_hvac_mode
        if self.heat_config is not None:
            return HVACMode.HEAT
        return HVACMode.COOL

    @property
    def current_temperature(self) -> float | None:
        return read_temperature(self.hass, self.temperature_sensor)

    @property
    def hvac_action(self) -> HVACAction:
        """Truthful hvac_action: HEATING/COOLING only when logical active AND physical relay ON."""
        if self.hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        if self.hvac_mode == HVACMode.HEAT:
            cfg = self.heat_config
            if (
                cfg is not None
                and self.channels[CHANNEL_HEAT].is_active
                and is_relay_on(self.hass, cfg.relay_entity)
            ):
                return HVACAction.HEATING
        elif self.hvac_mode == HVACMode.COOL:
            cfg = self.cool_config
            if (
                cfg is not None
                and self.channels[CHANNEL_COOL].is_active
                and is_relay_on(self.hass, cfg.relay_entity)
            ):
                return HVACAction.COOLING
        return HVACAction.IDLE

    @property
    def status(self) -> str:
        """Pure truthful thermostat phase: off | idle | heating | cooling."""
        return str(self.hvac_action)

    @property
    def reason(self) -> str:
        """Pure explanation of the current phase (including external relay override)."""
        active_key = self._active_channel_key()
        if active_key is not None:
            cfg = self._channel_config(active_key)
            if (
                cfg is not None
                and self.channels[active_key].is_active
                and is_relay_available(self.hass, cfg.relay_entity)
                and not is_relay_on(self.hass, cfg.relay_entity)
            ):
                return REASON_RELAY_OVERRIDE_OFF
        return self._reason

    def _active_channel_key(self) -> str | None:
        if self.hvac_mode == HVACMode.HEAT and self.heat_config is not None:
            return CHANNEL_HEAT
        if self.hvac_mode == HVACMode.COOL and self.cool_config is not None:
            return CHANNEL_COOL
        return None

    def _opposite_channel_key(self, channel: str) -> str:
        return CHANNEL_COOL if channel == CHANNEL_HEAT else CHANNEL_HEAT

    def _clamp_temp(self, value: float) -> float:
        return min(max(float(value), self.min_temp), self.max_temp)

    # ------------------------------------------------------------------
    # Timer management
    # ------------------------------------------------------------------

    def _cancel_timer(self, attr: str) -> None:
        unsub = getattr(self, attr)
        if unsub is not None:
            unsub()
            setattr(self, attr, None)

    def _cancel_channel_timers(self) -> None:
        self._cancel_timer("_unsub_run_limit")
        self._cancel_timer("_unsub_min_cycle")
        self._cancel_timer("_unsub_cooldown")

    def _cancel_all_timers(self) -> None:
        self._cancel_channel_timers()
        self._cancel_timer("_unsub_keep_alive")

    def _cancel_state_listeners(self) -> None:
        for unsub in self._unsub_state_listeners:
            unsub()
        self._unsub_state_listeners.clear()
        self._cancel_timer("_unsub_startup")

    def _schedule_timer(self, attr: str, delay_seconds: float, reason: str) -> None:
        self._cancel_timer(attr)
        delay = max(0.0, delay_seconds) + TIMER_MARGIN_SECONDS

        @callback
        def _on_fire(_now: datetime) -> None:
            setattr(self, attr, None)
            if not self._shutting_down:
                self.hass.async_create_task(self._async_evaluate_event(reason))

        setattr(self, attr, async_call_later(self.hass, delay, _on_fire))

    def _ensure_keep_alive_timer(self) -> None:
        self._cancel_timer("_unsub_keep_alive")
        interval = self.keep_alive_interval_seconds
        if interval <= 0:
            return

        @callback
        def _on_tick(_now: datetime) -> None:
            if not self._shutting_down:
                self.hass.async_create_task(self._async_keep_alive_tick())

        self._unsub_keep_alive = async_track_time_interval(
            self.hass, _on_tick, timedelta(seconds=interval)
        )

    def _register_state_listeners(self) -> None:
        self._cancel_state_listeners()
        watched: list[str] = []
        if self.temperature_sensor:
            watched.append(self.temperature_sensor)
        for ch_key in (CHANNEL_HEAT, CHANNEL_COOL):
            cfg = self._channel_config(ch_key)
            if cfg is None:
                continue
            watched.append(cfg.relay_entity)
            if cfg.sun_entity:
                watched.append(cfg.sun_entity)
            if cfg.weather_entity:
                watched.append(cfg.weather_entity)
        unique_watched = list(dict.fromkeys(watched))
        if unique_watched:
            self._unsub_state_listeners.append(
                async_track_state_change_event(
                    self.hass, unique_watched, self._on_watched_state_changed
                )
            )

    @callback
    def _on_watched_state_changed(self, event: Event) -> None:
        if self._shutting_down:
            return
        entity_id = event.data.get("entity_id")
        new_state = event.data.get("new_state")
        active_key = self._active_channel_key()

        # Check if this is a relay state change
        for ch_key in (CHANNEL_HEAT, CHANNEL_COOL):
            cfg = self._channel_config(ch_key)
            if cfg is None or cfg.relay_entity != entity_id:
                continue
            if ch_key == active_key and self.channels[ch_key].is_active:
                if new_state is None or new_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                    # Active relay dropped offline -> fail-safe stop
                    self.hass.async_create_task(self._async_evaluate_event("active_relay_unavailable"))
                elif new_state.state != "on":
                    # Active relay flipped off externally while available -> truthful IDLE + relay_override_off
                    self.async_set_updated_data(self._build_snapshot())
                else:
                    # Active relay returned ON while available -> refresh status/reason immediately
                    self.async_set_updated_data(self._build_snapshot())
                return
            # Inactive relay turned ON externally -> immediately command it OFF
            if new_state is not None and new_state.state == "on":
                self.channels[ch_key].off_confirmed = False
                self.hass.async_create_task(self._async_evaluate_event("inactive_relay_turned_on"))
            return

        # Sensor, sun, or weather changed
        self.hass.async_create_task(self._async_evaluate_event(f"state_change:{entity_id}"))

    # ------------------------------------------------------------------
    # Restore, startup reconciliation, and shutdown
    # ------------------------------------------------------------------

    async def async_restore_and_start(self, restored: dict[str, Any] | None) -> None:
        """Restore persisted thermostat state, register listeners, and start control loop."""
        async with self._eval_lock:
            if self._started or self._shutting_down:
                return
            self._started = True
            restored_run_start: datetime | None = None
            if restored:
                raw_mode = restored.get("hvac_mode")
                if raw_mode is not None:
                    try:
                        parsed_mode = HVACMode(raw_mode)
                    except ValueError:
                        parsed_mode = HVACMode.OFF
                    if parsed_mode in self.available_hvac_modes:
                        self.hvac_mode = parsed_mode
                        if parsed_mode != HVACMode.OFF:
                            self._last_active_hvac_mode = parsed_mode
                raw_target = restored.get("target_temperature")
                if raw_target is not None:
                    try:
                        self.target_temperature = self._clamp_temp(float(raw_target))
                    except (TypeError, ValueError):
                        pass
                self.demand_active = bool(restored.get("demand_active", False))
                heat_last = self._parse_iso(restored.get("heat_last_run"))
                cool_last = self._parse_iso(restored.get("cool_last_run"))
                if heat_last is not None:
                    self.channels[CHANNEL_HEAT].last_run = heat_last
                if cool_last is not None:
                    self.channels[CHANNEL_COOL].last_run = cool_last
                restored_run_start = self._parse_iso(restored.get("active_run_start"))

            self._register_state_listeners()
            self._ensure_keep_alive_timer()

            if getattr(self.hass, "is_running", True):
                await self._async_reconcile_startup_locked(restored_run_start)
            else:
                @callback
                def _on_ha_started(_event: Event) -> None:
                    self._unsub_startup = None
                    if not self._shutting_down:
                        self.hass.async_create_task(
                            self._async_reconcile_after_boot(restored_run_start)
                        )

                self._unsub_startup = self.hass.bus.async_listen_once(
                    EVENT_HOMEASSISTANT_STARTED, _on_ha_started
                )
                self.async_set_updated_data(self._build_snapshot())

    async def _async_reconcile_after_boot(self, restored_run_start: datetime | None) -> None:
        async with self._eval_lock:
            if self._shutting_down:
                return
            await self._async_reconcile_startup_locked(restored_run_start)

    async def _async_reconcile_startup_locked(self, restored_run_start: datetime | None) -> None:
        active_key = self._active_channel_key()
        for ch_key in (CHANNEL_HEAT, CHANNEL_COOL):
            cfg = self._channel_config(ch_key)
            if cfg is None:
                continue
            if ch_key == active_key and restored_run_start is not None and is_relay_on(self.hass, cfg.relay_entity):
                state = self.channels[ch_key]
                state.is_active = True
                state.run_start = restored_run_start
                state.off_confirmed = False
            else:
                if is_relay_on(self.hass, cfg.relay_entity):
                    await self._async_turn_off_relay(ch_key)
                else:
                    self.channels[ch_key].off_confirmed = True
        await self._async_evaluate_locked("startup")

    async def async_shutdown(self) -> None:
        """Stop all listeners/timers and turn off any active relay cleanly."""
        async with self._eval_lock:
            self._shutting_down = True
            self._cancel_state_listeners()
            self._cancel_all_timers()
            for ch_key in (CHANNEL_HEAT, CHANNEL_COOL):
                state = self.channels[ch_key]
                cfg = self._channel_config(ch_key)
                if state.is_active and cfg is not None:
                    await self._async_turn_off_relay(ch_key)
                    state.is_active = False
                    state.run_start = None
                    state.pending_stop_reason = None

    # ------------------------------------------------------------------
    # Public control commands
    # ------------------------------------------------------------------

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Switch HVAC mode with immediate break-before-make stop of departing channel."""
        if hvac_mode not in self.available_hvac_modes:
            _LOGGER.warning("Unsupported HVAC mode %s requested; ignoring", hvac_mode)
            return
        async with self._eval_lock:
            if hvac_mode == self.hvac_mode:
                return
            departing_key = self._active_channel_key()
            if departing_key is not None:
                await self._async_stop_channel_if_active(
                    departing_key, dt_util.now(), record_last_run=True
                )
            self._cancel_channel_timers()
            self.demand_active = False
            for state in self.channels.values():
                state.run_limit_locked = False
                state.cooldown_bypassed = False
                state.pending_stop_reason = None
            self.hvac_mode = hvac_mode
            if hvac_mode != HVACMode.OFF:
                self._last_active_hvac_mode = hvac_mode
            await self._async_evaluate_locked("hvac_mode_changed")

    async def async_set_target_temperature(self, temperature: float) -> None:
        """Update target temperature; moving toward demand bypasses cooldown ONLY."""
        async with self._eval_lock:
            old_target = self.target_temperature
            new_target = self._clamp_temp(temperature)
            self.target_temperature = new_target

            if self.hvac_mode == HVACMode.HEAT and new_target > old_target:
                heat_state = self.channels[CHANNEL_HEAT]
                heat_state.cooldown_bypassed = True
                heat_state.run_limit_locked = False
            elif self.hvac_mode == HVACMode.COOL and new_target < old_target:
                cool_state = self.channels[CHANNEL_COOL]
                cool_state.cooldown_bypassed = True
                cool_state.run_limit_locked = False

            await self._async_evaluate_locked("target_temperature_changed")

    async def async_notify_options_changed(self) -> None:
        """Reschedule active run-limit / cooldown timers live after a number slider change."""
        async with self._eval_lock:
            for ch_key in (CHANNEL_HEAT, CHANNEL_COOL):
                cfg = self._channel_config(ch_key)
                if cfg is None:
                    continue
                if cfg.run_limit_minutes == 0 or cfg.cooldown_minutes > 0:
                    self.channels[ch_key].run_limit_locked = False
            await self._async_evaluate_locked("options_changed")

    async def _async_evaluate_event(self, reason: str) -> None:
        async with self._eval_lock:
            if self._shutting_down:
                return
            await self._async_evaluate_locked(reason)

    async def _async_keep_alive_tick(self) -> None:
        """Keep-alive: always re-assert ON for active relay; state-gated OFF for inactive."""
        async with self._eval_lock:
            if self._shutting_down:
                return
            active_key = self._active_channel_key()
            for ch_key in (CHANNEL_HEAT, CHANNEL_COOL):
                cfg = self._channel_config(ch_key)
                if cfg is None:
                    continue
                state = self.channels[ch_key]
                if ch_key == active_key and state.is_active:
                    await self._async_call_switch(SERVICE_TURN_ON, cfg.relay_entity)
                else:
                    raw_state = self.hass.states.get(cfg.relay_entity)
                    assumed = bool(raw_state.attributes.get("assumed_state")) if raw_state else False
                    if is_relay_on(self.hass, cfg.relay_entity) or not state.off_confirmed or assumed:
                        await self._async_turn_off_relay(ch_key)

    # ------------------------------------------------------------------
    # Relay helpers & break-before-make interlock
    # ------------------------------------------------------------------

    async def _async_call_switch(self, service: str, entity_id: str) -> bool:
        try:
            await self.hass.services.async_call(
                "switch",
                service,
                {ATTR_ENTITY_ID: entity_id},
                blocking=True,
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.error("Failed to call switch.%s on %s: %s", service, entity_id, err)
            return False
        return True

    async def _async_turn_off_relay(self, channel: str) -> bool:
        cfg = self._channel_config(channel)
        if cfg is None:
            return True
        ok = await self._async_call_switch(SERVICE_TURN_OFF, cfg.relay_entity)
        self.channels[channel].off_confirmed = ok
        return ok

    async def _async_stop_channel_if_active(
        self,
        channel: str,
        now: datetime,
        *,
        record_last_run: bool,
    ) -> None:
        state = self.channels[channel]
        cfg = self._channel_config(channel)
        was_active = state.is_active
        if cfg is not None and (was_active or is_relay_on(self.hass, cfg.relay_entity) or not state.off_confirmed):
            await self._async_turn_off_relay(channel)
        state.is_active = False
        state.run_start = None
        state.pending_stop_reason = None
        if was_active and record_last_run:
            state.last_run = now

    async def _async_start_channel(self, channel: str, now: datetime) -> tuple[bool, str | None]:
        """Start channel only after confirming the opposite relay is safely OFF."""
        cfg = self._channel_config(channel)
        if cfg is None:
            return False, REASON_RELAY_UNAVAILABLE
        opp_key = self._opposite_channel_key(channel)
        opp_cfg = self._channel_config(opp_key)
        if opp_cfg is not None:
            opp_state = self.channels[opp_key]
            if (
                opp_state.is_active
                or is_relay_on(self.hass, opp_cfg.relay_entity)
                or not opp_state.off_confirmed
            ):
                off_ok = await self._async_turn_off_relay(opp_key)
                if not off_ok:
                    _LOGGER.error(
                        "Break-before-make interlock aborted starting %s because %s failed to turn off",
                        cfg.relay_entity,
                        opp_cfg.relay_entity,
                    )
                    return False, REASON_INTERLOCK_BLOCKED
                opp_state.is_active = False
                opp_state.run_start = None
                opp_state.pending_stop_reason = None

        ok = await self._async_call_switch(SERVICE_TURN_ON, cfg.relay_entity)
        if not ok:
            return False, REASON_RELAY_UNAVAILABLE
        state = self.channels[channel]
        state.is_active = True
        state.run_start = now
        state.off_confirmed = False
        state.cooldown_bypassed = False
        state.pending_stop_reason = None
        return True, None

    # ------------------------------------------------------------------
    # Latched Schmitt trigger & fail-closed environmental gates
    # ------------------------------------------------------------------

    def _thresholds(self, cfg: ChannelConfig) -> tuple[float, float]:
        if cfg.channel == CHANNEL_HEAT:
            start_at = round(self.target_temperature - cfg.start_offset, 4)
            stop_at = round(self.target_temperature + cfg.stop_offset, 4)
        else:
            start_at = round(self.target_temperature + cfg.start_offset, 4)
            stop_at = round(self.target_temperature - cfg.stop_offset, 4)
        return start_at, stop_at

    def _update_demand(self, cfg: ChannelConfig, temp: float) -> None:
        rounded_temp = round(temp, 4)
        start_at, stop_at = self._thresholds(cfg)
        state = self.channels[cfg.channel]

        if cfg.channel == CHANNEL_HEAT:
            if start_at == stop_at:
                new_demand = rounded_temp < start_at
            elif not self.demand_active and rounded_temp <= start_at:
                new_demand = True
            elif self.demand_active and rounded_temp >= stop_at:
                new_demand = False
            else:
                new_demand = self.demand_active
        else:
            if start_at == stop_at:
                new_demand = rounded_temp > start_at
            elif not self.demand_active and rounded_temp >= start_at:
                new_demand = True
            elif self.demand_active and rounded_temp <= stop_at:
                new_demand = False
            else:
                new_demand = self.demand_active

        self.demand_active = new_demand
        if not self.demand_active:
            state.run_limit_locked = False
            state.cooldown_bypassed = False

    def _check_gates(self, cfg: ChannelConfig) -> list[str]:
        """Fail-closed Sun and Weather checks (evaluates both, never short-circuits)."""
        blocked: list[str] = []
        if cfg.sun_entity:
            sun_state = self.hass.states.get(cfg.sun_entity)
            if sun_state is None or sun_state.state != SUN_ABOVE_HORIZON:
                blocked.append("sun")
        if cfg.weather_entity and cfg.allowed_weather_states:
            weather_state = self.hass.states.get(cfg.weather_entity)
            if (
                weather_state is None
                or weather_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
                or weather_state.state not in cfg.allowed_weather_states
            ):
                blocked.append("weather")
        return blocked

    @staticmethod
    def _gate_reason(blocked: list[str]) -> str:
        if "sun" in blocked and "weather" in blocked:
            return REASON_SUN_AND_WEATHER_BLOCKED
        if "sun" in blocked:
            return REASON_SUN_BELOW_HORIZON
        return REASON_WEATHER_BLOCKED

    # ------------------------------------------------------------------
    # 10-step evaluation priority
    # ------------------------------------------------------------------

    async def _async_evaluate_locked(self, reason: str) -> None:
        _LOGGER.debug("Evaluating %s (reason=%s, mode=%s)", self.name, reason, self.hvac_mode)
        now = dt_util.now()
        self._cancel_channel_timers()
        self._blocked_reasons = []

        active_key = self._active_channel_key()

        # Always keep inactive relays safely OFF if drifted ON or unconfirmed
        for ch_key in (CHANNEL_HEAT, CHANNEL_COOL):
            if ch_key == active_key:
                continue
            cfg = self._channel_config(ch_key)
            if cfg is None:
                continue
            state = self.channels[ch_key]
            if state.is_active or is_relay_on(self.hass, cfg.relay_entity) or not state.off_confirmed:
                await self._async_turn_off_relay(ch_key)
                if state.is_active:
                    state.last_run = now
                state.is_active = False
                state.run_start = None
                state.pending_stop_reason = None

        # Step 1: OFF mode
        if active_key is None:
            self._reason = REASON_OFF
            self.async_set_updated_data(self._build_snapshot(now))
            return

        cfg = self._channel_config(active_key)
        assert cfg is not None
        state = self.channels[active_key]

        # Step 2: Temperature sensor unavailable/invalid -> fail-safe stop (preserves demand_active!)
        temp = read_temperature(self.hass, self.temperature_sensor)
        if temp is None:
            if state.is_active:
                await self._async_stop_channel_if_active(active_key, now, record_last_run=True)
            self._reason = REASON_SENSOR_UNAVAILABLE
            self.async_set_updated_data(self._build_snapshot(now))
            return

        # Step 3: Active relay unavailable/unknown -> fail-safe stop
        if not is_relay_available(self.hass, cfg.relay_entity):
            if state.is_active:
                state.is_active = False
                state.run_start = None
                state.last_run = now
                state.pending_stop_reason = None
                state.off_confirmed = False
            self._reason = REASON_RELAY_UNAVAILABLE
            self.async_set_updated_data(self._build_snapshot(now))
            return

        # Step 4: Run limit exceeded ALWAYS overrides min_cycle
        if state.is_active and state.run_start is not None and cfg.run_limit_minutes > 0:
            run_limit_seconds = cfg.run_limit_minutes * 60.0
            elapsed = (now - state.run_start).total_seconds()
            if elapsed >= run_limit_seconds:
                await self._async_stop_channel_if_active(active_key, now, record_last_run=True)
                state.cooldown_bypassed = False
                if cfg.cooldown_minutes == 0 and cfg.min_cycle_minutes == 0:
                    state.run_limit_locked = True

        # Step 5: Update latched Schmitt-trigger demand + fail-closed Sun/Weather gates
        self._update_demand(cfg, temp)
        blocked_gates = self._check_gates(cfg)
        self._blocked_reasons = list(blocked_gates)

        # Step 6: If active, continue, hold for Min-ON, or stop (falling through to idle steps)
        if state.is_active:
            stop_reason: str | None = None
            if not self.demand_active:
                stop_reason = "target_reached"
            elif blocked_gates:
                stop_reason = "sun_and_weather" if len(blocked_gates) == 2 else blocked_gates[0]

            run_limit_seconds = cfg.run_limit_minutes * 60.0
            elapsed = (now - state.run_start).total_seconds() if state.run_start else 0.0

            if stop_reason is not None:
                min_cycle_seconds = cfg.min_cycle_minutes * 60.0
                min_on_rem = min_cycle_seconds - elapsed
                if min_on_rem > 0:
                    state.pending_stop_reason = stop_reason
                    self._schedule_timer("_unsub_min_cycle", min_on_rem, "min_cycle_on_elapsed")
                    if cfg.run_limit_minutes > 0:
                        rem_limit = run_limit_seconds - elapsed
                        if rem_limit > 0:
                            self._schedule_timer("_unsub_run_limit", rem_limit, "run_limit_elapsed")
                    self._reason = REASON_MIN_CYCLE_HOLD
                    self.async_set_updated_data(self._build_snapshot(now))
                    return
                # Min-ON satisfied (or 0) -> stop and fall through to idle status/timers
                await self._async_stop_channel_if_active(active_key, now, record_last_run=True)
            else:
                state.pending_stop_reason = None
                if cfg.run_limit_minutes > 0:
                    rem_limit = run_limit_seconds - elapsed
                    if rem_limit > 0:
                        self._schedule_timer("_unsub_run_limit", rem_limit, "run_limit_elapsed")
                self._reason = REASON_DEMAND
                self.async_set_updated_data(self._build_snapshot(now))
                return

        # Step 7: Idle — check demand & environmental gates
        if not self.demand_active:
            rounded_temp = round(temp, 4)
            _start_at, stop_at = self._thresholds(cfg)
            at_target = (
                rounded_temp >= stop_at
                if cfg.channel == CHANNEL_HEAT
                else rounded_temp <= stop_at
            )
            self._reason = REASON_TARGET_REACHED if at_target else REASON_WITHIN_BAND
            self.async_set_updated_data(self._build_snapshot(now))
            return

        if blocked_gates:
            state.cooldown_bypassed = False
            self._reason = self._gate_reason(blocked_gates)
            self.async_set_updated_data(self._build_snapshot(now))
            return

        # Step 8: Zero-rest run-limit lock (prevents 50ms bounce when cooldown=0 & min_cycle=0)
        if state.run_limit_locked:
            self._reason = REASON_RUN_LIMIT_REACHED
            self.async_set_updated_data(self._build_snapshot(now))
            return

        # Step 9: Rest gates (cooldown vs min_cycle Min-OFF; setpoint bypasses cooldown ONLY)
        if state.last_run is not None:
            since_stop = (now - state.last_run).total_seconds()
            cool_rem = (
                0.0
                if state.cooldown_bypassed or cfg.cooldown_minutes == 0
                else max(0.0, cfg.cooldown_minutes * 60.0 - since_stop)
            )
            min_off_rem = (
                0.0
                if cfg.min_cycle_minutes == 0
                else max(0.0, cfg.min_cycle_minutes * 60.0 - since_stop)
            )
            if cool_rem > 0 and cool_rem >= min_off_rem:
                self._schedule_timer("_unsub_cooldown", cool_rem, "cooldown_elapsed")
                self._reason = REASON_COOLDOWN
                self.async_set_updated_data(self._build_snapshot(now))
                return
            if min_off_rem > 0:
                self._schedule_timer("_unsub_min_cycle", min_off_rem, "min_cycle_off_elapsed")
                self._reason = REASON_MIN_CYCLE_WAIT
                self.async_set_updated_data(self._build_snapshot(now))
                return

        # Step 10: Break-before-make interlock + start channel
        started, fail_reason = await self._async_start_channel(active_key, now)
        if started:
            if cfg.run_limit_minutes > 0:
                self._schedule_timer(
                    "_unsub_run_limit", cfg.run_limit_minutes * 60.0, "run_limit_elapsed"
                )
            self._reason = REASON_DEMAND
        else:
            self._reason = fail_reason or REASON_RELAY_UNAVAILABLE
        self.async_set_updated_data(self._build_snapshot(now))

    # ------------------------------------------------------------------
    # Serialization & snapshot
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_iso(value: Any) -> datetime | None:
        if not value or not isinstance(value, str):
            return None
        try:
            parsed = dt_util.parse_datetime(value)
        except (TypeError, ValueError):
            return None
        return parsed

    def extra_stored_data(self) -> dict[str, Any]:
        """Serializable state persisted via RestoreEntity."""
        active_key = self._active_channel_key()
        active_run_start = (
            self.channels[active_key].run_start.isoformat()
            if active_key is not None
            and self.channels[active_key].is_active
            and self.channels[active_key].run_start is not None
            else None
        )
        heat_last = self.channels[CHANNEL_HEAT].last_run
        cool_last = self.channels[CHANNEL_COOL].last_run
        return {
            "hvac_mode": str(self.hvac_mode),
            "target_temperature": self.target_temperature,
            "demand_active": self.demand_active,
            "heat_last_run": heat_last.isoformat() if heat_last is not None else None,
            "cool_last_run": cool_last.isoformat() if cool_last is not None else None,
            "active_run_start": active_run_start,
        }

    def _build_snapshot(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or dt_util.now()
        active_key = self._active_channel_key()
        active_cfg = self._channel_config(active_key) if active_key is not None else None
        active_state = self.channels[active_key] if active_key is not None else None

        heat_cfg = self.heat_config
        cool_cfg = self.cool_config
        heat_start_at, heat_stop_at = self._thresholds(heat_cfg) if heat_cfg else (None, None)
        cool_start_at, cool_stop_at = self._thresholds(cool_cfg) if cool_cfg else (None, None)

        run_elapsed_seconds: int | None = None
        run_limit_ends_at: str | None = None
        cooldown_ends_at: str | None = None
        cooldown_remaining_seconds: int = 0
        min_cycle_ends_at: str | None = None
        min_cycle_remaining_seconds: int = 0

        if active_cfg is not None and active_state is not None:
            if active_state.is_active and active_state.run_start is not None:
                elapsed = max(0.0, (now - active_state.run_start).total_seconds())
                run_elapsed_seconds = int(elapsed)
                if active_cfg.run_limit_minutes > 0:
                    end_dt = active_state.run_start + timedelta(minutes=active_cfg.run_limit_minutes)
                    run_limit_ends_at = end_dt.isoformat()
                if active_cfg.min_cycle_minutes > 0:
                    min_end = active_state.run_start + timedelta(minutes=active_cfg.min_cycle_minutes)
                    rem = max(0.0, (min_end - now).total_seconds())
                    if rem > 0:
                        min_cycle_ends_at = min_end.isoformat()
                        min_cycle_remaining_seconds = int(rem)
            elif active_state.last_run is not None:
                if active_cfg.cooldown_minutes > 0 and not active_state.cooldown_bypassed:
                    cool_end = active_state.last_run + timedelta(minutes=active_cfg.cooldown_minutes)
                    rem = max(0.0, (cool_end - now).total_seconds())
                    if rem > 0:
                        cooldown_ends_at = cool_end.isoformat()
                        cooldown_remaining_seconds = int(rem)
                if active_cfg.min_cycle_minutes > 0:
                    min_end = active_state.last_run + timedelta(minutes=active_cfg.min_cycle_minutes)
                    rem = max(0.0, (min_end - now).total_seconds())
                    if rem > 0:
                        min_cycle_ends_at = min_end.isoformat()
                        min_cycle_remaining_seconds = int(rem)

        active_relay = active_cfg.relay_entity if active_cfg is not None else None
        active_relay_raw = self.hass.states.get(active_relay) if active_relay else None
        sun_raw = (
            self.hass.states.get(active_cfg.sun_entity)
            if active_cfg is not None and active_cfg.sun_entity
            else None
        )
        weather_raw = (
            self.hass.states.get(active_cfg.weather_entity)
            if active_cfg is not None and active_cfg.weather_entity
            else None
        )
        heat_last = self.channels[CHANNEL_HEAT].last_run
        cool_last = self.channels[CHANNEL_COOL].last_run

        return {
            "status": self.status,
            "reason": self.reason,
            "blocked_reasons": list(self._blocked_reasons),
            "sun_state": sun_raw.state if sun_raw is not None else None,
            "weather_state": weather_raw.state if weather_raw is not None else None,
            "cooldown_bypassed": bool(active_state.cooldown_bypassed) if active_state else False,
            "hvac_mode": str(self.hvac_mode),
            "hvac_action": str(self.hvac_action),
            "demand_active": self.demand_active,
            "current_temperature": self.current_temperature,
            "target_temperature": self.target_temperature,
            "heat_start_at": heat_start_at,
            "heat_stop_at": heat_stop_at,
            "cool_start_at": cool_start_at,
            "cool_stop_at": cool_stop_at,
            "active_relay": active_relay,
            "active_relay_state": active_relay_raw.state if active_relay_raw else None,
            "pending_stop_reason": active_state.pending_stop_reason if active_state else None,
            "run_elapsed_seconds": run_elapsed_seconds,
            "run_limit_ends_at": run_limit_ends_at,
            "cooldown_ends_at": cooldown_ends_at,
            "cooldown_remaining_seconds": cooldown_remaining_seconds,
            "min_cycle_ends_at": min_cycle_ends_at,
            "min_cycle_remaining_seconds": min_cycle_remaining_seconds,
            "heater_last_run": heat_last.isoformat() if heat_last else None,
            "cooler_last_run": cool_last.isoformat() if cool_last else None,
            "keep_alive_interval_seconds": self.keep_alive_interval_seconds,
            "active_start_offset": active_cfg.start_offset if active_cfg else None,
            "active_stop_offset": active_cfg.stop_offset if active_cfg else None,
            "active_min_cycle_minutes": active_cfg.min_cycle_minutes if active_cfg else None,
            "active_run_limit_minutes": active_cfg.run_limit_minutes if active_cfg else None,
            "active_cooldown_minutes": active_cfg.cooldown_minutes if active_cfg else None,
        }
