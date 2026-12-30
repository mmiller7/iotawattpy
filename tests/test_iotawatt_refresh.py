"""Regression tests for Iotawatt._refreshSensors polling and unique_id behavior.

Runs with pytest (`pytest tests/test_iotawatt_refresh.py`) or plain Python
(`python tests/test_iotawatt_refresh.py`) without pytest-asyncio.
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx

from iotawattpy import iotawatt as iotawatt_module
from iotawattpy.iotawatt import Iotawatt


class FakeResponse:
    def __init__(self, payload=None, status_code=200, raw_text=None):
        self._payload = payload
        self.status_code = status_code
        self.text = raw_text if raw_text is not None else json.dumps(payload)

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(f"HTTP status {self.status_code}")


class FakeIoTaWattWebsession:
    """Simulates the IoTaWatt HTTP endpoints used by iotawattpy."""

    def __init__(self):
        self.inputs = [{"channel": 0}, {"channel": 1}]
        self.outputs = [
            {"name": "total_power", "units": "Watts"},
            {"name": "total_amps", "units": "Amps"},
        ]
        # show=series lists input series first in matching order, then outputs
        self.series = [
            {"name": "ac_9v_ref", "unit": "Volts"},
            {"name": "l1_main", "unit": "Watts"},
            {"name": "total_power", "unit": "Watts"},
            {"name": "total_amps", "unit": "Amps"},
        ]
        # Values keyed by "<base>.<unit>" for current queries
        self.current_values = {
            "ac_9v_ref.volts": 120.1,
            "l1_main.watts": 100.5,
            "total_power.watts": 250.0,
            "total_amps.amps": 2.5,
        }
        # Scriptable overrides for current query: list of rows (list of lists)
        self.current_response_override = None
        self.integrate_total_response_override = None
        self.metadata_returns_none = False
        self.http_errors = {}  # url substring -> HTTP status code (HTML error body)
        self.requests = []

    async def get(self, url, headers=None, params=None, auth=None):
        self.requests.append(url)

        for needle, code in self.http_errors.items():
            if needle in url:
                return FakeResponse(
                    status_code=code,
                    raw_text="<html>Error</html>",
                )

        if self.metadata_returns_none and (
            "/status?inputs=yes" in url or "show=series" in url
        ):
            return None

        if "/status?wifi=yes" in url:
            return FakeResponse({"wifi": {"mac": "AA:BB:CC:DD:EE:FF"}})

        if "/status?inputs=yes&outputs=yes" in url:
            return FakeResponse({"inputs": self.inputs, "outputs": self.outputs})

        if "/query?show=series" in url:
            return FakeResponse({"series": self.series})

        if url.startswith("http://fake.local/query?select="):
            select_part = url.split("select=[", 1)[1].split("]", 1)[0]

            if "time.iso" in select_part:
                # Energy-today integrate query: [time.iso, val1, val2, ...]
                if self.integrate_total_response_override is not None:
                    return FakeResponse(self.integrate_total_response_override)
                names = [n for n in select_part.split(",") if n and n != "time.iso"]
                row = ["2026-12-30T00:00:00+00:00"] + [1000.0 + i for i in range(len(names))]
                return FakeResponse([row])

            # Current values query: no time.iso in select
            if self.current_response_override is not None:
                return FakeResponse(self.current_response_override)
            series_names = [n for n in select_part.split(",") if n]
            return FakeResponse([[self.current_values.get(n) for n in series_names]])

        raise AssertionError(f"Unexpected URL requested: {url}")


def make_unique_id(sensor):
    """Exact unique_id formula used by the custom iotawatt sensor.py."""
    if sensor.getType() == "Input":
        return f"{sensor.hub_mac_address}-input-{sensor.getChannel()}-{sensor.getUnit()}"
    return f"{sensor.hub_mac_address}-output-{sensor.getSourceName()}"


def run(coro):
    return asyncio.run(coro)


def test_unique_ids_are_all_distinct_and_no_interval_energy():
    async def scenario():
        ws = FakeIoTaWattWebsession()
        api = Iotawatt("test", "fake.local", ws, integratedInterval="d")
        assert await api.update(timespan=5) is True

        sensors = api.getSensors()["sensors"]
        # 4 non-WattHours sensors (2 Volts/Amps + 2 Watts) + 2 Watts *_total_energy
        assert len(sensors) == 6, f"Expected 6 sensors, got {sorted(sensors)}"
        for key in sensors:
            assert not key.endswith("_energy") or key.endswith("_total_energy"), key

        unique_ids = [make_unique_id(s) for s in sensors.values()]
        assert len(set(unique_ids)) == len(unique_ids), f"Duplicate unique_ids: {unique_ids}"

        names = [s.getName() for s in sensors.values()]
        assert len(set(names)) == len(names), f"Duplicate names: {names}"
        # Values populated on first poll
        assert sensors["input_1"].getValue() == 100.5
        assert sensors["output_total_power"].getValue() == 250.0
        assert sensors["input_1_total_energy"].getValue() == 1000.0

    run(scenario())


def test_metadata_cached_and_two_http_gets_per_cached_poll():
    async def scenario():
        ws = FakeIoTaWattWebsession()
        api = Iotawatt("test", "fake.local", ws, integratedInterval="d")

        for poll_num in range(1, 5):
            start = len(ws.requests)
            assert await api.update(timespan=5) is True
            urls = ws.requests[start:]

            metadata_urls = [
                u for u in urls if "show=series" in u or "status?inputs=yes" in u
            ]
            data_urls = [u for u in urls if "/query?select=" in u]

            if poll_num == 1:
                assert len(metadata_urls) == 2, urls
            else:
                assert metadata_urls == [], f"Poll {poll_num} re-fetched metadata: {urls}"

            # Always just 2 data queries (current + integrate-today), never 3
            assert len(data_urls) == 2, f"Poll {poll_num} made {len(data_urls)} data queries: {data_urls}"

    run(scenario())


def test_null_and_short_responses_never_overwrite_good_values():
    async def scenario():
        ws = FakeIoTaWattWebsession()
        api = Iotawatt("test", "fake.local", ws, integratedInterval="d")

        assert await api.update(timespan=5) is True
        sensors = api.getSensors()["sensors"]

        # Simulate the exact failure mode: IoTaWatt returns JSON nulls for current
        # values while integrate-total keeps returning real numbers
        ws.current_response_override = [[None, None, None, None]]
        assert await api.update(timespan=5) is True
        assert sensors["input_0"].getValue() == 120.1
        assert sensors["input_1"].getValue() == 100.5
        assert sensors["output_total_power"].getValue() == 250.0
        assert sensors["output_total_amps"].getValue() == 2.5

        # Empty response list (no committed log group): previously IndexError
        ws.current_response_override = []
        assert await api.update(timespan=5) is True
        assert sensors["input_1"].getValue() == 100.5

        # Partial row: only first series present and non-null
        ws.current_response_override = [[111.0]]
        assert await api.update(timespan=5) is True
        assert sensors["input_0"].getValue() == 111.0
        assert sensors["input_1"].getValue() == 100.5  # held, not None

        # Mixed null/numeric row: None slot held, numeric slot updated
        ws.current_response_override = [[None, 202.5, 2.7, 121.0]]
        # Note: current_query order is input_0, input_1, output_total_power, output_total_amps
        assert await api.update(timespan=5) is True
        assert sensors["input_0"].getValue() == 111.0  # index 0 was None -> held
        assert sensors["input_1"].getValue() == 202.5  # index 1 updated

        # Empty integrate-total response also must not wipe values or raise
        ws.integrate_total_response_override = []
        assert await api.update(timespan=5) is True
        assert sensors["input_1_total_energy"].getValue() is not None

        # Recovery with all-numeric row
        ws.current_response_override = None
        assert await api.update(timespan=5) is True
        assert sensors["input_0"].getValue() == 120.1
        assert sensors["input_1"].getValue() == 100.5

    run(scenario())


def test_periodic_metadata_refresh_discovers_new_output():
    original_interval = iotawatt_module.METADATA_REFRESH_POLLS
    iotawatt_module.METADATA_REFRESH_POLLS = 3

    async def scenario():
        ws = FakeIoTaWattWebsession()
        api = Iotawatt("test", "fake.local", ws, integratedInterval="d")

        assert await api.update(timespan=5) is True  # poll 1: fetches metadata
        assert "output_new_circuit" not in api.getSensors()["sensors"]

        ws.outputs.append({"name": "new_circuit", "units": "Watts"})
        ws.series.append({"name": "new_circuit", "unit": "Watts"})
        ws.current_values["new_circuit.watts"] = 42.0

        assert await api.update(timespan=5) is True  # poll 2: cached
        assert "output_new_circuit" not in api.getSensors()["sensors"]
        assert await api.update(timespan=5) is True  # poll 3: cached
        assert "output_new_circuit" not in api.getSensors()["sensors"]

        assert await api.update(timespan=5) is True  # poll 4: metadata refresh
        sensors = api.getSensors()["sensors"]
        assert "output_new_circuit" in sensors
        assert sensors["output_new_circuit"].getValue() == 42.0

    try:
        run(scenario())
    finally:
        iotawatt_module.METADATA_REFRESH_POLLS = original_interval


def test_cold_start_missing_metadata_returns_false():
    async def scenario():
        ws = FakeIoTaWattWebsession()
        api = Iotawatt("test", "fake.local", ws, integratedInterval="d")
        api._getMACFlag = True  # skip connect() path for this unit test
        api._macAddress = "AABBCCDDEEFF"
        ws.metadata_returns_none = True

        assert await api.update(timespan=5) is False

    run(scenario())


def test_connect_sets_mac_flag_and_no_duplicate_connect_on_first_update():
    async def scenario():
        ws = FakeIoTaWattWebsession()
        api = Iotawatt("test", "fake.local", ws, integratedInterval="d")

        assert await api.connect() is True
        assert api._getMACFlag is True
        assert api._macAddress == "AABBCCDDEEFF"

        # update() right after coordinator's connect() must NOT call /status?wifi=yes again
        ws.requests.clear()
        assert await api.update(timespan=5) is True
        assert not any("/status?wifi=yes" in u for u in ws.requests)
        assert len(ws.requests) == 4  # 2 metadata + 2 data queries

        ws.requests.clear()
        assert await api.update(timespan=5) is True
        assert len(ws.requests) == 2  # 2 data queries only

    run(scenario())


def test_http_500_raises_http_status_error_not_json_decode():
    async def scenario():
        ws = FakeIoTaWattWebsession()
        api = Iotawatt("test", "fake.local", ws, integratedInterval="d")
        assert await api.update(timespan=5) is True

        # Next poll (cached metadata): inject HTTP 500 HTML on the current values query
        ws.http_errors = {"begin=s-5s": 500}
        try:
            await api.update(timespan=5)
        except httpx.HTTPStatusError:
            pass  # expected: clean HTTP error, not JSONDecodeError on HTML body
        else:
            raise AssertionError("Expected httpx.HTTPStatusError on HTTP 500")

        # Metadata refresh with HTTP 500 and warm cache falls back to cached metadata
        ws.http_errors = {"status?inputs=yes": 500}
        api._metadata_polls_since_refresh = iotawatt_module.METADATA_REFRESH_POLLS
        assert await api.update(timespan=5) is True

        # Metadata HTTP 500 on cold start (no cached metadata) raises HTTPStatusError
        ws_cold = FakeIoTaWattWebsession()
        ws_cold.http_errors = {"status?inputs=yes": 500}
        api_cold = Iotawatt("test", "fake.local", ws_cold, integratedInterval="d")
        api_cold._getMACFlag = True
        try:
            await api_cold.update(timespan=5)
        except httpx.HTTPStatusError:
            pass
        else:
            raise AssertionError("Expected httpx.HTTPStatusError on cold-start metadata HTTP 500")

    run(scenario())


def test_401_connect_failure_returns_false_and_does_not_set_mac_flag():
    async def scenario():
        ws = FakeIoTaWattWebsession()
        ws.http_errors = {"/status?wifi=yes": 401}
        api = Iotawatt("test", "fake.local", ws, integratedInterval="d")

        assert await api.connect() is False
        assert api._getMACFlag is False
        # Fresh update() calling connect() internally must return False too
        assert await api.update(timespan=5) is False
        assert api._getMACFlag is False

    run(scenario())


def test_periodic_metadata_http_error_falls_back_to_cached_metadata():
    original_interval = iotawatt_module.METADATA_REFRESH_POLLS
    iotawatt_module.METADATA_REFRESH_POLLS = 2

    async def scenario():
        ws = FakeIoTaWattWebsession()
        api = Iotawatt("test", "fake.local", ws, integratedInterval="d")

        assert await api.update(timespan=5) is True  # poll 1: metadata cached
        # Poll 2 triggers metadata refresh (counter >= 2) with HTTP 500 on metadata
        ws.http_errors = {"status?inputs=yes": 500}
        assert await api.update(timespan=5) is True
        assert api.getSensors()["sensors"]["input_1"].getValue() == 100.5

    try:
        run(scenario())
    finally:
        iotawatt_module.METADATA_REFRESH_POLLS = original_interval


if __name__ == "__main__":
    for name, func in sorted(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"PASS {name}")
