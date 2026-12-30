from datetime import datetime, timedelta, timezone

import json
import logging

import httpx

from .connection import Connection
from .sensor import Sensor

LOGGER = logging.getLogger(__name__)

# Re-fetch input/output/series metadata every N polls (~5 min at a 5s poll interval)
# and once at startup. Value queries use cached metadata between refreshes.
METADATA_REFRESH_POLLS = 60


class Iotawatt:

    """Creates an Iotawatt object that represents the physical hardware"""

    """with sensors connected to it"""

    def __init__(
        self,
        device_name,
        ip,
        websession: httpx.AsyncClient,
        username=None,
        password=None,
        integratedInterval="y",
    ):
        self._device_name = device_name
        self._ip = ip
        self._connection = Connection(websession, self._ip)
        self._username = username
        self._password = password
        self._integratedInterval = integratedInterval
        self._lastUpdateTime = None

        self._cached_inputs = None
        self._cached_outputs = None
        self._cached_series = None
        self._metadata_polls_since_refresh = 0

        self._sensors = {}
        self._sensors["sensors"] = {}

        self._macAddress = ""
        self._getMACFlag = False

    """If Authentication is enabled, test the connection"""

    async def connect(self):
        url = "http://{}/status?wifi=yes".format(self._ip)
        results = await self._connection.get(url, self._username, self._password)
        if results == None:
            return False
        if results.status_code == httpx.codes.OK:
            try:
                jsonResults = results.json()
            except json.JSONDecodeError:
                raise

            try:
                self._macAddress = jsonResults["wifi"]["mac"].replace(":", "")
                LOGGER.debug("MAC: %s", self._macAddress)
            except KeyError:
                raise
            self._getMACFlag = True
            return True
        elif results.status_code == 401:
            return False
        else:
            results.raise_for_status()

    """Returns an array of Sensor objects"""

    def getSensors(self):
        return self._sensors

    """Retrieves sensor data and updates the Sensor objects"""

    async def update(self, timespan=30, lastUpdate=None):
        if not self._getMACFlag:
            if not await self.connect():
                return False
        return await self._refreshSensors(timespan, lastUpdate)

    """Retrieve the last update time"""

    def getLastUpdateTime(self):
        return self._lastUpdateTime

    """Private helper functions"""

    """Retrieves list of Inputs and Outputs and associated Status from the IoTaWatt"""

    async def _getInputsandOutputs(self):
        url = "http://{}/status?inputs=yes&outputs=yes".format(self._ip)
        response = await self._connection.get(url, self._username, self._password)
        if response is not None:
            response.raise_for_status()
        return response

    def _createOrUpdateSensor(
        self,
        sensors,
        entity,
        channel_nbr,
        base_name,
        type,
        unit,
        suffix=None,
        fromStart=False,
    ):
        if entity not in sensors:
            LOGGER.debug("%s: Creating Channel sensor %s", type, entity)
            sensors[entity] = Sensor(
                channel_nbr,
                base_name,
                suffix,
                type,
                unit,
                None,
                None,
                self._macAddress,
                fromStart,
            )
        else:
            sensor = sensors[entity]
            sensor.setBaseName(base_name)
            sensor.setSuffix(suffix)
            sensor.setUnit(unit)
            sensor.setSensorID(self._macAddress)
            sensor.setFromStart(fromStart)

    def _createOrUpdateSensorSet(
        self, sensors, entity, channel_nbr, base_name, type, unit
    ):
        self._createOrUpdateSensor(sensors, entity, channel_nbr, base_name, type, unit)

        # Also add an Energy-today sensor (integral of Power since start of day)
        # for all Power sensors. The former interval-based entity + "_energy"
        # sensor is intentionally not created: it shared the same unique_id as
        # _total_energy and HA rejects entities with duplicate unique_ids.
        if unit == "Watts":
            self._createOrUpdateSensor(
                sensors,
                entity + "_total_energy",
                channel_nbr,
                base_name,
                type,
                "WattHours",
                suffix=".wh",
                fromStart=True,
            )

    async def _refreshSensors(self, timespan, lastUpdate):
        sensors = self._sensors["sensors"]

        self._metadata_polls_since_refresh += 1
        needs_metadata = (
            self._cached_inputs is None
            or self._metadata_polls_since_refresh >= METADATA_REFRESH_POLLS
        )
        if needs_metadata:
            try:
                response = await self._getInputsandOutputs()
                query = (
                    await self._getQueryShowSeries()
                    if response is not None
                    else None
                )
            except httpx.HTTPError:
                if self._cached_inputs is None:
                    raise
                LOGGER.debug("Metadata refresh HTTP error; using cached", exc_info=True)
                response = query = None

            if response is not None and query is not None:
                results = json.loads(response.text)
                LOGGER.debug("IOResults: %s", results)
                query_json = json.loads(query.text)
                LOGGER.debug("Query: %s", query_json)

                self._cached_inputs = results["inputs"]
                self._cached_outputs = results["outputs"]
                self._cached_series = query_json["series"]
                self._metadata_polls_since_refresh = 0
            elif self._cached_inputs is None:
                return False

        inputs = self._cached_inputs
        outputs = self._cached_outputs
        series = self._cached_series

        # Check and remove a sensor if it exists in memory but not from the query
        series_names = {entry["name"] for entry in series}
        keys_to_be_removed = [
            entity
            for entity, sensor in sensors.items()
            if sensor.getBaseName() not in series_names
        ]
        for entity in keys_to_be_removed:
            LOGGER.debug("Removing stale entity: %s", entity)
            sensors.pop(entity)

        for i in range(min(len(inputs), len(series))):
            channel_nbr = inputs[i]["channel"]
            LOGGER.debug("In: Channel: %s - Name: %s", channel_nbr, series[i]["name"])

            channel_input_name = "input_" + str(channel_nbr)
            channel_unit = series[i]["unit"]
            self._createOrUpdateSensorSet(
                sensors,
                channel_input_name,
                channel_nbr,
                series[i]["name"],
                "Input",
                channel_unit,
            )

        for i in range(len(outputs)):
            channel_name = str(outputs[i]["name"])
            LOGGER.debug("Out: Name: %s", channel_name)

            channel_output_name = "output_" + str(channel_name)
            channel_unit = outputs[i]["units"]
            self._createOrUpdateSensorSet(
                sensors,
                channel_output_name,
                "N/A",
                channel_name,
                "Output",
                channel_unit,
            )

        # Update all entities, query depending on Unit
        current_query_entities = []
        integrated_total_query_entities = []
        for entity, sensor in sensors.items():
            if sensor.getUnit() == "WattHours" and sensor.getFromStart():
                integrated_total_query_entities.append(entity)
            elif sensor.getUnit() != "WattHours":
                current_query_entities.append(entity)

        # Current (as in right now) measurements
        current_query_names = []
        for entity in current_query_entities:
            current_query_names.append(
                f"{sensors[entity].getSourceName()}.{sensors[entity].getUnit().lower()}"
            )
        LOGGER.debug("Sen: %s", current_query_names)
        response = await self._getQuerySelectSeriesCurrent(
            current_query_names, timespan
        )
        if response == None:
            return False
        values = json.loads(response.text)
        LOGGER.debug("Val: %s", values)

        # Index matches current_query_entities/current_query_names. Never overwrite
        # a last known good value with None (IoTaWatt returns JSON null for groups
        # without a committed datalog sample, which HA displays as 'unknown'), and
        # tolerate empty or short response rows without raising IndexError.
        if isinstance(values, list):
            for idx in range(len(current_query_names)):
                sensor = sensors[current_query_entities[idx]]
                value = None
                for row in reversed(values):
                    if (
                        isinstance(row, list)
                        and len(row) > idx
                        and row[idx] is not None
                    ):
                        value = row[idx]
                        break
                if value is not None:
                    sensor.setValue(value)

        # Integrated (as in integral) measurements since beginning of period
        integrated_total_query_names = [
            sensors[entity].getSourceName() for entity in integrated_total_query_entities
        ]
        if integrated_total_query_names:
            LOGGER.debug("Sen: %s", integrated_total_query_names)
            response = await self._getQuerySelectSeriesIntegrate(
                integrated_total_query_names, self._integratedInterval
            )
            if response == None:
                return False
            values = json.loads(response.text)
            LOGGER.debug("Val: %s", values)

            # Row[0] is time.iso, series values start at index 1. Same None/bounds guard.
            if isinstance(values, list):
                for idx in range(len(integrated_total_query_names)):
                    sensor = sensors[integrated_total_query_entities[idx]]
                    for row in reversed(values):
                        if (
                            isinstance(row, list)
                            and len(row) > idx + 1
                            and row[idx + 1] is not None
                        ):
                            sensor.setValue(row[idx + 1])
                            if row[0] is not None:
                                sensor.setBegin(row[0])
                            break

        # Interval-based (.wh since last update) sensors are no longer created, so
        # the extra interval-integrate HTTP query is skipped. Keep _lastUpdateTime
        # rounded to 5s for callers of getLastUpdateTime().
        now = datetime.now(tz=timezone.utc)
        diff = now.second % 5
        now -= timedelta(seconds=diff, microseconds=now.microsecond)
        self._lastUpdateTime = now

        return True

    async def _getQueryShowSeries(self):
        url = "http://{}/query?show=series".format(self._ip)
        LOGGER.debug("URL: %s", url)
        response = await self._connection.get(url, self._username, self._password)
        if response is not None:
            response.raise_for_status()
        return response

    async def _getQuerySelectSeriesCurrent(self, sensor_names, timespan):
        """Get current values using Query API.

        @param: sensor_names List of sensors
        @param: timespan Interval in seconds. Returns an average over the provided period
        """
        url = "http://{}/query".format(self._ip)
        strSeries = ",".join(sensor_names)
        url = url + f"?select=[{strSeries}]&begin=s-{timespan}s&end=s&group={timespan}s"
        LOGGER.debug("Querying with URL %s", url)
        response = await self._connection.get(url, self._username, self._password)
        if response is not None:
            response.raise_for_status()
        return response

    async def _getQuerySelectSeriesIntegrate(
        self, sensor_names, start, end="s", group="all", precision=""
    ):
        """Get integrated (summed) values using Query API if group is set to "all"
        or discrete values otherwise; note that the iotawatt is unable to provide more than 100kB
        of data

        @param: sensor_names List of sensors
        @param: start Start time. ISO dates are supported. the following characters can be used as well:
        - y - Jan 1, of the current year
        - M - The first day of the current month
        - w - The first day of the current week (weeks start on Sunday)
        - d - The current day
        See also:https://docs.iotawatt.com/en/02_06_03/query.html#relative-time
        """
        if not sensor_names:
            return None
        url = "http://{}/query".format(self._ip)
        strSeries = f"{precision},".join(sensor_names) + precision
        url = (
            url
            + f"?select=[time.iso,{strSeries}]&begin={start}&end={end}&group={group}"
        )
        LOGGER.debug("Querying with URL %s", url)
        response = await self._connection.get(url, self._username, self._password)
        if response is not None:
            response.raise_for_status()
        return response
