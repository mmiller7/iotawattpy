# IoTaWatt custom component for Home Assistant

`iotawatt/` in this directory is a self-contained Home Assistant **custom component**.
Copy the `iotawatt` folder itself into HA's `/config/custom_components/` directory (so it becomes
`/config/custom_components/iotawatt/`) and restart Home Assistant. Do not copy anything into
Python `site-packages` and do not `pip install` anything: the client library is bundled inside
`iotawatt/iotawattpy/` and loaded via relative imports.

This file is named `custom_components/iotawatt_readme.md` (next to `iotawatt/`, not inside
`iotawatt/`) so it pairs by name with the `iotawatt` folder and is not copied into HA's
integration directory during deployment.

## Provenance — exact forks and commits this came from

- **Integration code** originally forked from Home Assistant core `iotawatt` (codeowners
  `@gtdiehl`, `@jyavenard`) in **`mmiller7/home-assistant-core`**, branch `dev`:
  - Base commit: `b589d60f58921ee6e7cb5feb420c052b7c4951ee` (May 2023), including:
    - `76001d61` — restore Output `unique_id` as `<mac>-output-<getSourceName()>`
      (inputs are `<mac>-input-<channel>-<unit>`; both formats are preserved unchanged).
    - `c4647730` — configurable `REFRESH_RATE` (`REFRESH_RATE = 5` in `coordinator.py`).
  - Custom-component packaging conventions (present in live `/config/custom_components/iotawatt`
    and required for `custom_components`): `"version"` field in `manifest.json` (`"0.0.1"`),
    `translations/` JSON files alongside `strings.json`, and relative `.iotawattpy` imports
    (`config_flow.py`, `coordinator.py`, `sensor.py`).
- **Bundled client library** in `iotawatt/iotawattpy/` comes from **`mmiller7/iotawattpy`**
  (fork of **`gtdiehl/iotawattpy`** / PyPI `iotawattpy`), branch `main`:
  - Upstream base of fork: `a8f6be02d0014bcb2bdf9ca505653a614f39486c`
    (already includes `mmiller7`'s earlier PR #8 changes later merged upstream as `44de756`).
  - Patched library state included in `iotawatt/iotawattpy/` and in this repo's root `iotawattpy/`:
    commit **`b13132a381b79e5d9d3d0a0f89d2a7a6a562d5a9`** on `mmiller7/iotawattpy` (`setup.py` version `0.1.2`).

### Key differences vs stock upstream HA `iotawatt` today

- Output `unique_id`s are kept (`<mac>-output-<sourceName>`); upstream HA removed output `unique_id`s.
- Library is bundled (`custom_components/iotawatt/iotawattpy/`), with `manifest.json`
  `"requirements": []` — HA never pip-installs PyPI `iotawattpy==0.1.0` at startup and container
  site-packages resets on HA updates cannot wipe the library.
- Library behavior changes (in root `iotawattpy/iotawatt.py`, commit `b13132a`):
  - Poll interval `REFRESH_RATE = 5` (`coordinator.py`) with `integratedInterval="d"` for `*_wh`
    (Wh-today totals). Non-total interval energy (`*_energy` / `wh_last`) sensors are **not**
    created because they collided on `unique_id` with `_total_energy` and HA rejected 19 of them.
  - Metadata HTTP calls (`/status?inputs=yes&outputs=yes`, `/query?show=series`) are cached between
    polls (refreshed every `METADATA_REFRESH_POLLS = 60` polls / ~5 min and on startup, with fallback
    to cached metadata on transient failure). Steady-state polling drops from **5 HTTP GETs → 2**
    per cycle (interval-Wh integrate query removed as well).
  - Values never overwrite a last-known-good reading with JSON `null`, and tolerate empty/short
    result rows (prevents the simultaneous ~27-sensor `unknown` bursts when IoTaWatt returns `null`
    for an uncommitted 5s bucket). Real HTTP/JSON errors raise (`raise_for_status()` on all
    status/query helpers) and become `UpdateFailed` -> `unavailable` via `coordinator.py`.

## What this folder contains

```text
custom_components/
├── iotawatt_readme.md            # this file (not copied into HA)
└── iotawatt/                     # copy THIS folder into HA /config/custom_components/
    ├── __init__.py               # unchanged from b589d60f
    ├── config_flow.py            # b589d60f + from .iotawattpy.iotawatt import Iotawatt
    ├── const.py                  # unchanged from b589d60f (CONNECTION_ERRORS, DOMAIN, ...)
    ├── coordinator.py            # b589d60f + .iotawattpy import, REFRESH_RATE = 5, UpdateFailed wrapper
    ├── sensor.py                 # b589d60f + .iotawattpy.sensor import, unique_ids kept, None guard
    ├── manifest.json             # version "0.0.1", requirements: [], domain "iotawatt"
    ├── strings.json
    ├── translations/             # 15 language JSON files (custom components load these at runtime)
    └── iotawattpy/               # bundled library — byte-identical copy of repo root iotawattpy/*.py
        ├── __init__.py
        ├── connection.py
        ├── const.py
        ├── iotawatt.py
        └── sensor.py
```

Reference scratch files that used to sit in the live custom component (`official_diff_files/`,
`iotawattpy/ha_official_diff_files/`, `iotawattpy-main.zip`, `manifest.json.orig`) are **not**
part of the deploy tree and are not needed by Home Assistant.

## How to deploy

1. Copy `iotawatt/` from this `custom_components/` directory to HA's `/config/custom_components/iotawatt`
   (e.g. over SMB or via Samba/File Editor add-on), replacing existing files.
2. Restart Home Assistant (`ha core restart` or Settings -> System -> Restart).

## How to recreate / update it

### Routine sync after editing library code (in this repo)

Master library code lives in **repo-root `iotawattpy/`**. The bundled copy at
`custom_components/iotawatt/iotawattpy/` must always be byte-identical to it.

From the `mmiller7/iotawattpy` repo root (bash / Git Bash):

```bash
for f in __init__.py const.py connection.py iotawatt.py sensor.py; do
    cp "iotawattpy/$f" "custom_components/iotawatt/iotawattpy/$f"
done
python tests/test_custom_component_layout.py
```

### Integration-only edits

Edit integration files directly inside `custom_components/iotawatt/` (`sensor.py`, `coordinator.py`,
`config_flow.py`, `manifest.json`, etc.). Rules to preserve:

- Keep `manifest.json` valid strict JSON (no trailing commas), keep `"version"`, and keep
  `"requirements": []` (so HA never installs a different `iotawattpy` over the bundled one).
- Keep all integration imports of the library relative (`.iotawattpy...`) — never bare
  `from iotawattpy...` (that would load site-packages `iotawattpy` instead of the bundled copy).
- Do not change `unique_id` strings in `sensor.py` (`<mac>-input-<channel>-<unit>` and
  `<mac>-output-<sourceName>`) unless intentionally migrating entities.

Run verification from repo root:

```bash
python tests/test_custom_component_layout.py   # stdlib only: sync, JSON, imports, unique_ids
python tests/test_iotawatt_refresh.py          # library polling/None/null/id tests (needs httpx)
```

### Rebuilding this folder from upstream fork sources (clean rebuild)

If starting fresh rather than syncing an existing checkout:

1. Copy integration sources from **`mmiller7/home-assistant-core`** (`dev` @ `b589d60f`),
   path `homeassistant/components/iotawatt/`: `__init__.py`, `config_flow.py`, `const.py`,
   `coordinator.py`, `sensor.py`, `manifest.json`, `strings.json` into `custom_components/iotawatt/`.
   Add `translations/` (from HA's `iotawatt` `translations/` JSON files) for custom component UI strings.
2. Apply the custom component deltas:
   - `config_flow.py`, `coordinator.py`: `from .iotawattpy.iotawatt import Iotawatt`.
   - `sensor.py`: `from .iotawattpy.sensor import Sensor` (plus `native_value` `None` guard).
   - `coordinator.py`: `REFRESH_RATE = 5` and wrap `await self.api.update(...)` in
     `try/except CONNECTION_ERRORS` -> `raise UpdateFailed("Connection failed") from err`,
     plus `if updated is False: raise UpdateFailed(...)`.
   - `manifest.json`: add `"version": "0.0.1"` and set `"requirements": []`.
3. Copy the 5 library `.py` files from this repo's root `iotawattpy/` into
   `custom_components/iotawatt/iotawattpy/`.
4. Run the two test scripts above to verify the layout.
