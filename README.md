# iotawattpy / ha-iotawattpy — mmiller7 custom fork

Python client library for IoTaWatt electricity monitors, plus a self-contained Home Assistant custom component.

## Branches in this repo

- **`main`** — `iotawattpy` `0.1.2` library line and the `custom_components/iotawatt` currently deployed on live HA.
- **`ha-iotawattpy-0.3.0-custom`** — pure library branch based on upstream `home-assistant-libs/iotawattpy` `v0.3.0` (`ha-iotawattpy` `0.3.0.post1`, imported as `iotawattpy`), adding metadata HTTP caching and `None`-hold value updates. Suitable for `pip install git+...` on the core-embedded integration.
- **`ha2026.12.4`** (this branch) — carries both forward onto upstream HA `2026.12.4` and `ha-iotawattpy` `0.3.0.post1`:
  - root `iotawattpy/` library (`pyproject.toml` `hatchling` package `ha-iotawattpy` `0.3.0.post1`, wheel package `iotawattpy`), and
  - `custom_components/iotawatt/` self-contained custom component (bundled library inside, `requirements: []`, output `unique_id` preserved, 5s polling).

## Install as Home Assistant custom component (recommended on HAOS)

Copy `custom_components/iotawatt` from this branch into HA's `/config/custom_components/iotawatt` and restart Home Assistant. No `pip install` is needed and HA updates will not wipe it.

## Install as Python library

```bash
pip install .
```

Installs distribution `ha-iotawattpy` version `0.3.0.post1` (import package `iotawattpy`). Requires Python >= 3.13.

See `custom_components/iotawatt_readme.md` for full provenance, patch list, and rebuild/sync instructions.
