# IoTaWatt custom component for Home Assistant (HA 2026.12.4 base)

`iotawatt/` in this directory is a self-contained Home Assistant **custom component** built on
official Home Assistant **`2026.12.4`** `iotawatt` integration code plus `mmiller7`'s IoTaWatt
patches, with a patched **`ha-iotawattpy` (`0.3.0.post1`)** library bundled inside it.

Copy the `iotawatt` folder itself into HA's `/config/custom_components/` directory (so it becomes
`/config/custom_components/iotawatt/`) and restart Home Assistant. Do not copy anything into
`site-packages` and do not `pip install` anything: the library is bundled inside
`iotawatt/iotawattpy/` and loaded via relative `.iotawattpy` imports, and `manifest.json` has
`"requirements": []` so Home Assistant never pip-installs a library over it.

This file sits at `custom_components/iotawatt_readme.md` (next to `iotawatt/`, not inside it)
so it pairs by name with the `iotawatt` folder and is not copied into HA's integration directory.

## Version note (merged on `main`)

- **`main`** is the consolidated line carrying BOTH the library and custom component on
  upstream `ha-iotawattpy` `0.3.0.post1` and Home Assistant `2026.12.4` while keeping `mmiller7`'s
  custom polling, `unique_id`, and `unknown`-flapping fixes. No feature branches are needed.
- The previous `0.1.2`-based custom component that was running live before this merge is
  preserved at commit **`d9ade55675facd8d5674f155fffe9a26b8d563c2`** (`d9ade55`).

## Provenance — exact upstreams and commits

- **Integration code**: official `home-assistant/core` tag **`2026.12.4`**,
  path `homeassistant/components/iotawatt/`, plus custom deltas (see below).
  Official `translations/` JSON files (41 languages) are taken from the official PyPI
  `homeassistant==2026.12.4` wheel (git tags do not store `translations/` in `homeassistant/components`).
- **Library code**: upstream **`home-assistant-libs/iotawattpy`** tag **`v0.3.0`**
  (commit `d3f372cd03657288fff63923cb6618410c9a8937`, PyPI package `ha-iotawattpy`, imported as
  `iotawattpy`) plus `mmiller7` patches in this repo (`main`, version
  `0.3.0.post1` in `pyproject.toml`), bundled into `iotawatt/iotawattpy/` and also present at repo root.
  Historical fork lineage: originally forked from `mmiller7/iotawattpy` (`gtdiehl/iotawattpy` fork).

## What is different from stock HA `2026.12.4` `iotawatt` + `ha-iotawattpy==0.3.0`

Stock `2026.12.4` already includes `includeNonTotalSensors=False` in `coordinator.py` (so `wh_last`
sensors are not created), `try/except CONNECTION_ERRORS` around `api.update()`, `raise_for_status()`
in the library, and `native_value` `None` guard. Our deltas on top are:

1. **Output `unique_id` and device attachment restored (`sensor.py`)**:
   - Outputs get `unique_id` = `f"{data.hub_mac_address}-output-{data.getSourceName()}"` (inputs keep
     `<mac>-input-<channel>-<unit>` — same as live custom component, so all 46 existing `unique_id`s
     are unchanged).
   - `_attr_device_info` is set for **all** sensors (not just Inputs) so outputs stay attached to the
     IoTaWatt device in the device registry.
2. **5s polling at IoTaWatt's log rate (`coordinator.py`)**:
   - `REFRESH_RATE = 5` sets `update_interval = timedelta(seconds=REFRESH_RATE)` instead of stock 30s.
   - Passes `timespan=REFRESH_RATE` (`5`) to `api.update(...)` so current values query the
     `begin=s-5s&end=s&group=5s` window instead of stock's default 30s window.
3. **Bundled library patches (`iotawattpy/iotawatt.py`)**:
   - Caches `/status?inputs=yes&outputs=yes` and `/query?show=series` metadata between polls
     (`METADATA_REFRESH_POLLS = 60` ≈ 5 min, refreshed at startup and every 60 polls, falling back
     to cached metadata on transient metadata refresh failures when warm). With
     `includeNonTotalSensors=False` this cuts steady-state polling from **4 HTTP GETs → 2 HTTP GETs**
     per cycle (upstream `ha-iotawattpy` still fetches both metadata endpoints every poll).
   - `_setValuesFromRows()` applies the newest non-null value from query rows and skips `None`
     elements, empty results (`[]`), and short rows — so IoTaWatt returning JSON `null` for an
     uncommitted 5s bucket never overwrites good values with `None` (`unknown` flapping).
4. **`CONNECTION_ERRORS` covers both `httpx` and `httpx2` (`const.py`)**:
   - HA `2026.12.4` upstream lists `httpx2.HTTPError`, while `ha-iotawattpy` imports `httpx` and
     uses `websession` objects that may raise either family — both are included.
5. **Self-contained packaging**:
   - `sensor.py`, `coordinator.py`, `config_flow.py` import `from .iotawattpy...`.
   - `manifest.json` has `"version"` and `"requirements": []` and strict JSON (no trailing commas).

## Directory contents

```text
custom_components/
├── iotawatt_readme.md            # this file (not copied into HA)
└── iotawatt/                     # copy THIS folder into HA /config/custom_components/
    ├── __init__.py               # upstream HA 2026.12.4 (runtime_data coordinator)
    ├── config_flow.py            # upstream HA 2026.12.4 + .iotawattpy.iotawatt import
    ├── const.py                  # CONNECTION_ERRORS covering httpx + httpx2
    ├── coordinator.py            # upstream + REFRESH_RATE=5, timespan=5, .iotawattpy import
    ├── sensor.py                 # upstream + Output unique_id + device_info on all, .iotawattpy
    ├── manifest.json             # version "0.1.0", requirements: []
    ├── strings.json              # upstream HA 2026.12.4
    ├── translations/             # 41 language JSONs from official HA 2026.12.4 wheel
    └── iotawattpy/               # patched ha-iotawattpy 0.3.0.post1 (byte-identical to root)
        ├── __init__.py
        ├── connection.py
        ├── iotawatt.py
        └── sensor.py
```

## How to deploy

1. Copy `iotawatt/` into HA's `/config/custom_components/iotawatt` (merge/replace files).
2. Restart Home Assistant (`ha core restart` or Settings -> System -> Restart).
3. Verify: all 46 `sensor.iw_*` entities keep their `unique_id` and `entity_id`, `unknown` bursts
   do not recur, and poll spacing stays near 5s.

## How to recreate / update

### Routine library sync (after editing root `iotawattpy/`)

From repo root (bash / Git Bash):

```bash
for f in __init__.py connection.py iotawatt.py sensor.py; do
    cp "iotawattpy/$f" "custom_components/iotawatt/iotawattpy/$f"
done
python tests/test_custom_component_layout.py
```

### Rebuilding from clean upstream sources

1. Extract `homeassistant/components/iotawatt/` from official `home-assistant/core` tag `2026.12.4`
   (and `translations/*.json` from the PyPI `homeassistant==2026.12.4` wheel) into `custom_components/iotawatt/`.
2. Apply the integration deltas listed above (`.iotawattpy` imports, `const.py` dual `httpx`/`httpx2`
   errors, `coordinator.py` `REFRESH_RATE = 5` + `timespan=REFRESH_RATE`, `sensor.py` Output `unique_id`
   + `device_info` outside `if`, `manifest.json` `"version"` + `"requirements": []`).
3. Take library `iotawattpy/` and `pyproject.toml` from `main`
   (upstream `v0.3.0` + metadata caching + `_setValuesFromRows`), copy its `.py` files to root
   `iotawattpy/` and bundled `custom_components/iotawatt/iotawattpy/`.
4. Run verification from repo root:

```bash
python tests/test_custom_component_layout.py   # stdlib-only layout/sync checks
python tests/test_iotawatt_refresh.py          # stdlib-only custom library behavior tests
pytest tests/                                  # full suite incl. upstream tests (needs pytest, respx, httpx)
```
