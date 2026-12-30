"""Layout/consistency tests for the bundled HA custom component in this repo.

Ensures custom_components/iotawatt is directly copyable into HA /config/custom_components
on a new install, with the bundled iotawattpy library matching the repo's library.

Runs with pytest or plain `python tests/test_custom_component_layout.py` (stdlib only).
"""
import json
import os

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_LIB = os.path.join(REPO_ROOT, "iotawattpy")
CC_DIR = os.path.join(REPO_ROOT, "custom_components", "iotawatt")
BUNDLED_LIB = os.path.join(CC_DIR, "iotawattpy")


def test_bundled_library_matches_root_library():
    root_py = sorted(f for f in os.listdir(ROOT_LIB) if f.endswith(".py"))
    bundled_py = sorted(f for f in os.listdir(BUNDLED_LIB) if f.endswith(".py"))
    assert root_py == bundled_py, f"Library file list differs: {root_py} vs {bundled_py}"

    for fname in root_py:
        a = open(os.path.join(ROOT_LIB, fname), "rb").read()
        b = open(os.path.join(BUNDLED_LIB, fname), "rb").read()
        assert a == b, f"Bundled library file {fname} is out of sync with root iotawattpy/{fname}"


def test_manifest_and_json_files_valid():
    cc_readme = os.path.join(REPO_ROOT, "custom_components", "iotawatt_readme.md")
    assert os.path.isfile(cc_readme), "custom_components/iotawatt_readme.md provenance doc missing"
    readme_text = open(cc_readme).read()
    assert "mmiller7/home-assistant-core" in readme_text
    assert "mmiller7/iotawattpy" in readme_text

    manifest = json.load(open(os.path.join(CC_DIR, "manifest.json")))
    assert manifest["domain"] == "iotawatt"
    assert isinstance(manifest.get("version"), str) and manifest["version"]
    assert manifest["requirements"] == []

    json.load(open(os.path.join(CC_DIR, "strings.json")))
    trans_dir = os.path.join(CC_DIR, "translations")
    en_file = os.path.join(trans_dir, "en.json")
    assert os.path.isfile(en_file), "translations/en.json missing for custom component"
    for fname in os.listdir(trans_dir):
        if fname.endswith(".json"):
            json.load(open(os.path.join(trans_dir, fname)))


def test_integration_sources_compile_and_use_bundled_imports():
    integration_py = [
        f for f in os.listdir(CC_DIR)
        if f.endswith(".py") and os.path.isfile(os.path.join(CC_DIR, f))
    ]
    assert sorted(integration_py) == [
        "__init__.py", "config_flow.py", "const.py", "coordinator.py", "sensor.py",
    ]

    for fname in integration_py:
        path = os.path.join(CC_DIR, fname)
        text = open(path).read()
        compile(text, path, "exec")
        assert "from iotawattpy" not in text, f"Absolute iotawattpy import in {fname}"
        assert "import iotawattpy" not in text, f"Absolute iotawattpy import in {fname}"

    sensor_text = open(os.path.join(CC_DIR, "sensor.py")).read()
    assert "from .iotawattpy.sensor import Sensor" in sensor_text
    # Preserve custom unique_id scheme (zero entity-registry churn on upgrades)
    assert "f\"{data.hub_mac_address}-input-{data.getChannel()}-{data.getUnit()}\"" in sensor_text
    assert "f\"{data.hub_mac_address}-output-{data.getSourceName()}\"" in sensor_text

    coord_text = open(os.path.join(CC_DIR, "coordinator.py")).read()
    assert "from .iotawattpy.iotawatt import Iotawatt" in coord_text
    assert "REFRESH_RATE = 5" in coord_text


if __name__ == "__main__":
    for name, func in sorted(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"PASS {name}")
