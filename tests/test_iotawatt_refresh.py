"""Tests for custom metadata caching and null-hold patches (stdlib-only runner).

Runs with `pytest tests/test_iotawatt_custom.py` or plain Python
(`python tests/test_iotawatt_custom.py`), no pytest-asyncio or respx required.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from urllib.parse import parse_qsl, urlsplit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx

from iotawattpy import iotawatt as iotawatt_module
from iotawattpy.iotawatt import Iotawatt


class FakeWebsession:
    """Routes library URLs to simulated IoTaWatt responses."""

    def __init__(self, inputs, outputs, series):
        self.inputs = inputs
        self.outputs = outputs
        self.series = series
        self.current_values = {
            "ac_9v_ref.volts": 120.1,
            "l1_main.watts": 100.5,
            "total_power.watts": 250.0,
            "total_amps.amps": 2.5,
        }
        self.current_override = None  # explicit raw response object when set
        self.integrate_total_override = None
        self.http_errors = {}  # url substring -> status code
        self.requests = []

    async def get(self, url, headers=None, params=None, auth=None):
        self.requests.append(url)
        for needle, code in self.http_errors.items():
            if needle in url:
                return httpx.Response(
                    code,
                    text="<html>error</html>",
                    request=httpx.Request("GET", url),
                )

        def resp(payload):
            return httpx.Response(
                200, json=payload, request=httpx.Request("GET", url)
            )

        if "/status?wifi=yes" in url:
            return resp({"wifi": {"mac": "AA:BB:CC:DD:EE:FF"}})
        if "/status?inputs=yes&outputs=yes" in url:
            return resp({"inputs": self.inputs, "outputs": self.outputs})
        if "/query?show=series" in url:
            return resp({"series": self.series})

        query_params = dict(parse_qsl(urlsplit(url).query))
        if url.startswith("http://fake.local/query") and "select" in query_params:
            select_part = query_params["select"].strip("[]")
            if select_part.startswith("time.iso"):
                if self.integrate_total_override is not None:
                    return resp(self.integrate_total_override)
                names = [n for n in select_part.split(",") if n and n != "time.iso"]
                row = ["2026-12-30T00:00:00+00:00"] + [
                    1000.0 + i for i in range(len(names))
                ]
                return resp([row])
            if self.current_override is not None:
                return resp(self.current_override)
            names = [n for n in select_part.split(",") if n]
            defaults = {"watts": 500.0, "volts": 120.0, "amps": 2.0}
            vals = [
                self.current_values.get(n, defaults.get(n.rsplit(".", 1)[-1], 1.0))
                for n in names
            ]
            return resp([vals])
        raise AssertionError(f"Unexpected URL: {url}")


def make_sensor_fixture():
    watts = [
        "dishwasher", "downstairs_furnace", "downstairs_heatpump", "dryer",
        "dryer_l1", "dryer_l2", "garage", "l1_main", "l2_main", "misc_power",
        "misc_power_l1", "misc_power_l2", "stove", "sump_pump", "total_power",
        "upstairs_furnace", "upstairs_heatpump", "washer", "water_heater",
    ]
    amps = [
        "garage_amps", "l1_amps", "l2_amps", "misc_amps", "misc_amps_l1",
        "misc_amps_l2", "total_amps",
    ]
    inputs = [{"channel": 0}, {"channel": 1}, {"channel": 2}, {"channel": 3}, {"channel": 4}]
    series = [
        {"name": "ac_9v_ref", "unit": "Volts"},
        {"name": "l1_main", "unit": "Watts"},
        {"name": "l2_main", "unit": "Watts"},
        {"name": "garage_amps", "unit": "Amps"},
        {"name": "l1_amps", "unit": "Amps"},
    ]
    outputs = [
        {"name": w, "units": "Watts"} for w in watts if w not in ("l1_main", "l2_main")
    ] + [
        {"name": a, "units": "Amps"} for a in amps if a not in ("garage_amps", "l1_amps")
    ]
    series += [{"name": o["name"], "unit": o["units"]} for o in outputs]
    return inputs, outputs, series


def custom_unique_id(sensor):
    """Exact unique_id formula from the custom integration sensor.py."""
    if sensor.getType() == "Input":
        return f"{sensor.hub_mac_address}-input-{sensor.getChannel()}-{sensor.getUnit()}"
    return f"{sensor.hub_mac_address}-output-{sensor.getSourceName()}"


def test_46_channel_unique_ids_preserved_and_distinct():
    async def scenario():
        inputs, outputs, series = make_sensor_fixture()
        ws = FakeWebsession(inputs, outputs, series)
        api = Iotawatt(
            "test", "fake.local", ws, integratedInterval="d", includeNonTotalSensors=False
        )
        await api.update(timespan=5)
        sensors = api.getSensors()["sensors"]
        assert len(sensors) == 46
        uids = [custom_unique_id(s) for s in sensors.values()]
        assert len(set(uids)) == 46, f"Duplicate unique_ids: {uids}"
        # Spot-check exact format strings
        assert any(u.endswith("-output-dishwasher") for u in uids)
        assert any(u.endswith("-output-dishwasher.wh") for u in uids)
        assert sensors["input_1"].getValue() == 100.5  # l1_main.watts fixture value

    asyncio.run(scenario())


def test_metadata_cached_and_two_gets_per_poll():
    async def scenario():
        inputs = [{"channel": 0}, {"channel": 1}]
        outputs = [{"name": "total_power", "units": "Watts"}]
        series = [
            {"name": "ac_9v_ref", "unit": "Volts"},
            {"name": "l1_main", "unit": "Watts"},
            {"name": "total_power", "unit": "Watts"},
        ]
        ws = FakeWebsession(inputs, outputs, series)
        api = Iotawatt(
            "test", "fake.local", ws, integratedInterval="d", includeNonTotalSensors=False
        )
        for poll in range(1, 5):
            ws.requests.clear()
            await api.update(timespan=5)
            metadata_calls = [
                u for u in ws.requests if "show=series" in u or "status?inputs=yes" in u
            ]
            data_queries = [u for u in ws.requests if "/query?select=" in u]
            assert len(data_queries) == 2  # current values + integrate-today only
            if poll == 1:
                assert len(metadata_calls) == 2
            else:
                assert metadata_calls == []
                assert len(ws.requests) == 2

    asyncio.run(scenario())


def test_null_and_empty_rows_hold_last_good_values():
    async def scenario():
        inputs = [{"channel": 0}, {"channel": 1}]
        outputs = [{"name": "total_power", "units": "Watts"}]
        series = [
            {"name": "ac_9v_ref", "unit": "Volts"},
            {"name": "l1_main", "unit": "Watts"},
            {"name": "total_power", "unit": "Watts"},
        ]
        ws = FakeWebsession(inputs, outputs, series)
        ws.current_values = {
            "ac_9v_ref.volts": 120.5,
            "l1_main.watts": 1000.0,
            "total_power.watts": 2000.0,
        }
        api = Iotawatt(
            "test", "fake.local", ws, integratedInterval="d", includeNonTotalSensors=False
        )
        await api.update(timespan=5)
        s = api.getSensors()["sensors"]
        assert s["input_1"].getValue() == 1000.0
        assert s["input_1_total_energy"].getValue() is not None

        # All null current values -> hold
        ws.current_override = [[None, None, None]]
        await api.update(timespan=5)
        assert s["input_0"].getValue() == 120.5
        assert s["input_1"].getValue() == 1000.0

        # Empty current result -> hold without IndexError
        ws.current_override = []
        await api.update(timespan=5)
        assert s["input_1"].getValue() == 1000.0

        # Empty integrate total result -> Wh holds
        wh_before = s["input_1_total_energy"].getValue()
        ws.integrate_total_override = []
        ws.current_override = None
        await api.update(timespan=5)
        assert s["input_1_total_energy"].getValue() == wh_before

        # Mixed null + numeric row
        ws.integrate_total_override = None
        ws.current_override = [[None, 1234.5, 2222.0]]
        await api.update(timespan=5)
        assert s["input_0"].getValue() == 120.5  # index 0 None held
        assert s["input_1"].getValue() == 1234.5  # index 1 updated

    asyncio.run(scenario())


def test_periodic_metadata_refresh_and_warm_fallback():
    original = iotawatt_module.METADATA_REFRESH_POLLS
    iotawatt_module.METADATA_REFRESH_POLLS = 2

    async def scenario():
        inputs = [{"channel": 1}]
        outputs = [{"name": "old_out", "units": "Watts"}]
        series = [
            {"name": "l1_main", "unit": "Watts"},
            {"name": "old_out", "unit": "Watts"},
        ]
        ws = FakeWebsession(inputs, outputs, series)
        ws.current_values = {"l1_main.watts": 100.0, "old_out.watts": 50.0, "new_out.watts": 77.0}
        api = Iotawatt(
            "test", "fake.local", ws, integratedInterval="d", includeNonTotalSensors=False
        )
        await api.update(timespan=5)
        assert "output_new_out" not in api.getSensors()["sensors"]

        ws.outputs.append({"name": "new_out", "units": "Watts"})
        ws.series.append({"name": "new_out", "unit": "Watts"})

        # Poll 2 triggers metadata refresh (counter reaches 2)
        await api.update(timespan=5)
        assert "output_new_out" in api.getSensors()["sensors"]

        # Warm-cache metadata HTTP 500 falls back to cached metadata and still updates values
        ws.http_errors = {"status?inputs=yes": 500}
        api._metadata_polls_since_refresh = iotawatt_module.METADATA_REFRESH_POLLS
        await api.update(timespan=5)
        assert "output_new_out" in api.getSensors()["sensors"]
        assert api.getSensors()["sensors"]["input_1"].getValue() == 100.0

    try:
        asyncio.run(scenario())
    finally:
        iotawatt_module.METADATA_REFRESH_POLLS = original


if __name__ == "__main__":
    for name, func in sorted(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"PASS {name}")
