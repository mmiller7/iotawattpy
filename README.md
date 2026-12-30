# iotawattpy / ha-iotawattpy — mmiller7 custom fork

Python client library for IoTaWatt electricity monitors, plus a self-contained Home Assistant custom component. Everything is consolidated on **`main`**.

## What `main` contains

- Root `iotawattpy/` library: based on upstream `home-assistant-libs/iotawattpy` **`v0.3.0`** with `mmiller7` metadata HTTP caching and `None`-hold value patches, packaged via `pyproject.toml` as distribution `ha-iotawattpy` version **`0.3.0.post1`** (import package `iotawattpy`, Python >= 3.13).
- `custom_components/iotawatt/`: self-contained Home Assistant **custom component** based on official Home Assistant **`2026.12.4`** `iotawatt` with `mmiller7` output `unique_id`, device info, and 5s polling patches, with that same library bundled inside (`iotawatt/iotawattpy/`).
- Previous `0.1.2` library / older custom component state is preserved at commit **`d9ade55675facd8d5674f155fffe9a26b8d563c2`**.

## Install as Home Assistant custom component (recommended on HAOS)

Copy `custom_components/iotawatt` from `main` into HA's `/config/custom_components/iotawatt` and restart Home Assistant. The library is already bundled inside (`iotawatt/iotawattpy/`), `manifest.json` has `"requirements": []`, and everything lives in `/config` so HA updates don't wipe it.

## Install as Python library (for core-embedded integration)

```bash
# From a local checkout:
pip install .

# Directly from GitHub main after pushing:
pip install "git+https://github.com/mmiller7/iotawattpy.git@main"
```

Installs distribution `ha-iotawattpy` version `0.3.0.post1` (import package `iotawattpy`), matching the `home-assistant-core` `dev` integration `manifest.json` requirement `ha-iotawattpy==0.3.0.post1`.

See `custom_components/iotawatt_readme.md` for full provenance, patch list, and rebuild/sync instructions.

## Tests

```bash
python tests/test_custom_component_layout.py   # stdlib only
python tests/test_iotawatt_refresh.py          # stdlib only (needs httpx installed)
pytest tests/                                  # full suite incl. upstream tests (needs pytest, respx, httpx)
```
