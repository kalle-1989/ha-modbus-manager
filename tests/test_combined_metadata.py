"""Combined sensors keep their metadata while the source has no value."""

import asyncio
from pathlib import Path
from types import SimpleNamespace

import yaml

import custom_components.modbus_manager as integration
from custom_components.modbus_manager import sensor
from custom_components.modbus_manager.combined_specs import COMBINED_SENSOR_METRIC_SPECS
from custom_components.modbus_manager.const import (
    CONF_ENTRY_TYPE,
    ENTRY_TYPE_COMBINED_DEVICE,
)

TEMPLATES = Path(integration.__file__).parent / "device_templates"


def _hub(template_file, device_type):
    text = (TEMPLATES / template_file).read_text(encoding="utf-8")
    name = yaml.safe_load(text)["name"]
    return SimpleNamespace(data={"devices": [{"template": name, "type": device_type}]})


def _setup(monkeypatch, hubs):
    """Run the real platform setup while no source has a value."""
    entry = SimpleNamespace(
        entry_id="combined",
        title="Combined",
        data={
            CONF_ENTRY_TYPE: ENTRY_TYPE_COMBINED_DEVICE,
            "source_entry_id_a": "inverter",
            "source_entry_id_b": "ihm",
        },
    )
    hass = SimpleNamespace(config_entries=SimpleNamespace(async_get_entry=hubs.get))
    runtime = SimpleNamespace(coordinator=SimpleNamespace(data=None))

    async def no_icons(_hass):
        return None

    monkeypatch.setattr(sensor, "async_load_icons_json_keys", no_icons)
    monkeypatch.setattr(sensor, "runtime_from_entry", lambda _entry: runtime)
    monkeypatch.setattr(sensor, "combination_type_for_entry", lambda *_: "inverter_ihm")

    added = []
    asyncio.run(sensor.async_setup_entry(hass, entry, added.extend))
    return {item._key: item for item in added if hasattr(item, "_key")}


def test_metadata_without_source_values(monkeypatch):
    sensors = _setup(
        monkeypatch,
        {
            "inverter": _hub("sungrow_shx_dynamic.yaml", "inverter"),
            "ihm": _hub("sungrow_ihomemanager.yaml", "energy_manager"),
        },
    )

    assert set(sensors) == set(COMBINED_SENSOR_METRIC_SPECS["inverter_ihm"])
    for key, item in sensors.items():
        assert item.native_value is None, key
        assert item.device_class, key
        assert item.state_class, key

    energy = sensors["combined_ihm_grid_import_energy"]
    assert energy.native_unit_of_measurement == "kWh"
    assert energy.state_class == "total_increasing"
    assert sensors["combined_ihm_battery_level"].native_unit_of_measurement == "%"
    total = sensors["combined_inverter_total_pv_generation"]
    assert total.state_class == "total"


def test_fallback_matches_source_templates():
    """The static fallbacks must agree with the Sungrow templates."""
    registers = []
    for name in ("sungrow_shx_dynamic.yaml", "sungrow_ihomemanager.yaml"):
        data = yaml.safe_load((TEMPLATES / name).read_text(encoding="utf-8"))
        registers.append(data.get("sensors", []))
    by_role = {"inverter": registers[0], "ihm": registers[1]}
    for key, spec in COMBINED_SENSOR_METRIC_SPECS["inverter_ihm"].items():
        for register in by_role.get(spec.get("source"), []):
            if register.get("unique_id") in spec["source_candidates"]:
                meta = spec["fallback_meta"]
                assert register.get("unit_of_measurement") == meta["unit"], key
                assert register.get("device_class") == meta["device_class"], key
                assert register.get("state_class") == meta["state_class"], key
