![Python package](https://github.com/gtdiehl/iotawattpy/workflows/Python%20package/badge.svg)

# iotawattpy
 Python interface for the IoTaWatt device

## Home Assistant custom component (self-contained)

A ready-to-copy Home Assistant custom component is included at `custom_components/iotawatt/`.
It bundles this `iotawattpy` library inside itself (`custom_components/iotawatt/iotawattpy/`),
includes `version` in `manifest.json` and `translations/`, and uses `"requirements": []` so Home
Assistant never pip-installs PyPI `iotawattpy` at startup. Everything lives in HA's `/config`
directory and survives HA core updates.

To install on a new or existing Home Assistant OS system:

1. Copy the `custom_components/iotawatt` folder from this repo into HA's `/config/custom_components/iotawatt` (so `/config/custom_components/iotawatt/iotawattpy/` exists with the library `.py` files inside it).
2. Restart Home Assistant (Settings -> System -> Restart, or `ha core restart`).
3. Add the integration via Settings -> Devices & Services if it is not already configured.

Notes:
- Existing `unique_id`s are unchanged (`<mac>-input-<channel>-<unit>` for inputs, `<mac>-output-<sourceName>` for outputs), so upgrades keep existing entities and history.
- Non-total interval energy (`wh_last`) sensors are not created (they collided on `unique_id` and HA rejected them). Today's Wh (`*_wh`) sensors are kept.
- When modifying library files in `iotawattpy/`, sync them into `custom_components/iotawatt/iotawattpy/` (keep byte-identical). Run `python tests/test_custom_component_layout.py` to verify they match.

## Python library use

```bash
pip install .
```
