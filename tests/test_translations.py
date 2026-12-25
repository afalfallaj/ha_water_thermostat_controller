"""Translation coverage: strings.json and translations/en.json must stay in sync and complete."""
from __future__ import annotations

import json
import pathlib
import re

from custom_components.climate_guard_switch.config_flow import (
    _channel_schema,
    _step1_schema,
)
from custom_components.climate_guard_switch.const import (
    ALL_REASON_VALUES,
    ALL_STATUS_VALUES,
    CHANNEL_COOL,
    CHANNEL_HEAT,
    CONF_COOLER_SWITCH,
    CONF_HEATER_SWITCH,
    CONF_TEMPERATURE_SENSOR,
    WEATHER_STATES,
)
from custom_components.climate_guard_switch.coordinator import ClimateGuardCoordinator
from custom_components.climate_guard_switch.number import _limit_numbers
from custom_components.climate_guard_switch.sensor import _chart_sensors

from conftest import _ConfigEntry, _FlowSection, _HomeAssistant  # type: ignore[import]

PACKAGE = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "climate_guard_switch"

STRINGS = json.loads((PACKAGE / "strings.json").read_text(encoding="utf-8"))
EN = json.loads((PACKAGE / "translations" / "en.json").read_text(encoding="utf-8"))

HA_RAISED_ABORTS = {"already_configured", "already_in_progress"}


def _schema_fields_and_sections(schema) -> tuple[set[str], dict[str, set[str]]]:
    fields: set[str] = set()
    sections: dict[str, set[str]] = {}
    for marker, validator in schema.schema.items():
        key = str(marker.schema)
        if isinstance(validator, _FlowSection):
            sections[key] = {str(m.schema) for m in validator.schema.schema}
        else:
            fields.add(key)
    return fields, sections


def _leaf_strings(node, path=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _leaf_strings(value, f"{path}.{key}" if path else key)
    else:
        yield path, node


def test_strings_json_and_en_json_are_identical() -> None:
    assert STRINGS == EN


def test_no_translation_is_an_empty_string() -> None:
    empty = [path for path, text in _leaf_strings(EN) if not str(text).strip()]
    assert empty == []


def test_every_form_and_section_field_has_label_and_valid_description() -> None:
    forms = {
        ("config", "user"): _step1_schema(is_options=False),
        ("config", "heating"): _channel_schema(CHANNEL_HEAT, is_options=False),
        ("config", "cooling"): _channel_schema(CHANNEL_COOL, is_options=False),
        ("options", "init"): _step1_schema(is_options=True),
        ("options", "heating"): _channel_schema(CHANNEL_HEAT, is_options=True),
        ("options", "cooling"): _channel_schema(CHANNEL_COOL, is_options=True),
    }
    for (category, step_id), schema in forms.items():
        step = EN[category]["step"][step_id]
        assert step["title"], f"{category}.{step_id} has no title"
        # HA does not interpolate {placeholders} in step titles
        assert "{" not in step["title"] and "}" not in step["title"], (
            f"{category}.{step_id}: title must not contain placeholders"
        )
        fields, sections = _schema_fields_and_sections(schema)
        for field in fields:
            assert step["data"].get(field), f"{category}.{step_id}: field {field!r} missing label"
        assert set(step.get("data_description", {})) <= set(step.get("data", {})), (
            category,
            step_id,
        )
        for sec_name, sec_fields in sections.items():
            sec = step["sections"][sec_name]
            assert sec["name"], f"{category}.{step_id}.sections.{sec_name} missing name"
            for field in sec_fields:
                assert sec["data"].get(field), (
                    f"{category}.{step_id}.sections.{sec_name}: field {field!r} missing label"
                )
            assert set(sec.get("data_description", {})) <= set(sec["data"]), (
                category,
                step_id,
                sec_name,
            )


def test_every_error_and_abort_key_is_translated() -> None:
    expected_errors = {
        "no_relay_configured",
        "same_heater_and_cooler",
        "invalid_temp_range",
        "relay_already_configured",
        "run_limit_below_min_cycle",
    }
    for category in ("config", "options"):
        for err in expected_errors:
            assert EN[category]["error"].get(err), f"{category}.error.{err} missing"

    for reason in HA_RAISED_ABORTS:
        assert EN["config"]["abort"].get(reason), f"abort reason {reason!r} missing"

    assert "history_view_removed" not in EN["config"]["abort"]
    assert "reconfigure" not in EN["config"]["step"]


def test_weather_selector_and_status_enum_states_are_translated() -> None:
    weather_opts = EN["selector"]["weather_state"]["options"]
    assert set(WEATHER_STATES) == set(weather_opts)

    status_states = EN["entity"]["sensor"]["status"]["state"]
    assert set(ALL_STATUS_VALUES) == set(status_states)

    reason_states = EN["entity"]["sensor"]["reason"]["state"]
    assert set(ALL_REASON_VALUES) == set(reason_states)


def test_every_entity_translation_key_has_a_name() -> None:
    hass = _HomeAssistant()
    entry = _ConfigEntry(
        entry_id="e1",
        data={
            CONF_TEMPERATURE_SENSOR: "sensor.tank",
            CONF_HEATER_SWITCH: "switch.h",
            CONF_COOLER_SWITCH: "switch.c",
        },
    )
    coord = ClimateGuardCoordinator(hass, entry)

    sensor_source = (PACKAGE / "sensor.py").read_text(encoding="utf-8")
    sensor_keys = set(re.findall(r'translation_key\s*=\s*"([^"]+)"', sensor_source))
    sensor_keys.update(s._attr_translation_key for s in _chart_sensors(coord, entry))

    number_keys = {n._attr_translation_key for n in _limit_numbers(coord, entry)}

    assert {
        "status",
        "reason",
        "target_temperature",
        "temperature_while_heating",
        "temperature_while_cooling",
    } <= sensor_keys
    assert {"heat_run_limit", "heat_cooldown", "cool_run_limit", "cool_cooldown"} == number_keys

    for key in sensor_keys:
        assert EN["entity"]["sensor"].get(key, {}).get("name"), f"sensor.{key} missing name"
    for key in number_keys:
        assert EN["entity"]["number"].get(key, {}).get("name"), f"number.{key} missing name"
