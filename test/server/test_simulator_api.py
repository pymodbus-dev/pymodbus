"""Test simulator API."""

import json

import pytest
from aiohttp import ClientSession

from pymodbus import AsyncModbusTcpClient, ModbusIOException
from pymodbus.constants import ExcCodes
from pymodbus.server import ModbusSimulatorServer
from pymodbus.server.simulator import http_server


class TestSimulatorApi:
    """Integration tests for the pymodbus.SimutorServer module."""

    default_config = {
        "server_list": {
            "test-device-server": {
                # The test does not care about the server configuration, but
                # they must be present for the simulator to start.
                "comm": "tcp",
                "host": "0.0.0.0",
                "port": 25020,
                "framer": "socket",
            }
        },
        "device_list": {
            "test-device": {
                "setup": {
                    "co size": 100,
                    "di size": 150,
                    "hr size": 200,
                    "ir size": 250,
                    "shared blocks": True,
                    "type exception": False,
                    "defaults": {
                        "value": {
                            "bits": 0x0708,
                            "uint16": 1,
                            "uint32": 45000,
                            "float32": 127.4,
                            "float64": 42.43,
                            "string": "X",
                        },
                        "action": {
                            "bits": None,
                            "uint16": None,
                            "uint32": None,
                            "float32": None,
                            "float64": None,
                            "string": None,
                        },
                    },
                },
                "invalid": [
                    1,
                    [3, 4],
                ],
                "write": [
                    5,
                    [7, 8],
                    [16, 18],
                    [21, 26],
                    [33, 38],
                ],
                "bits": [
                    5,
                    [7, 8],
                    {"addr": 10, "value": 0x81},
                    {"addr": [11, 12], "value": 0x04342},
                    {"addr": 13, "action": "random"},
                    {"addr": 14, "value": 15, "action": "reset"},
                ],
                "uint16": [
                    {"addr": 16, "value": 3124},
                    {"addr": [17, 18], "value": 5678},
                    {
                        "addr": [19, 20],
                        "value": 14661,
                        "action": "increment",
                        "args": {"minval": 1, "maxval": 100},
                    },
                ],
                "uint32": [
                    {"addr": [21, 22], "value": 3124},
                    {"addr": [23, 26], "value": 5678},
                    {"addr": [27, 30], "value": 345000, "action": "increment"},
                    {
                        "addr": [31, 32],
                        "value": 50,
                        "action": "random",
                        "parameters": {"minval": 10, "maxval": 80},
                    },
                ],
                "float32": [
                    {"addr": [33, 34], "value": 3124.5},
                    {"addr": [35, 38], "value": 5678.19},
                    {"addr": [39, 42], "value": 345000.18, "action": "increment"},
                ],
                "float64": [
                    {"addr": [43, 46], "value": -3.145142},
                ],
                "string": [
                    {"addr": [47, 48], "value": "Str"},
                    {"addr": [49, 52], "value": "Strxyz12"},
                ],
                "repeat": [{"addr": [0, 58], "to": [59, 175]}],
            }
        },
    }

    # Fixture to set up the aiohttp app
    @pytest.fixture
    async def client(self, aiohttp_client, tmp_path):
        """Fixture to provide usable aiohttp client for testing."""
        async with ClientSession() as session:
            yield session

    @pytest.fixture
    async def simulator(self, tmp_path):
        """Fixture to provide a standard simulator for testing."""
        config_path = tmp_path / "config.json"
        # Dump the config to a json file for the simulator
        with open(config_path, "w") as file:
            json.dump(self.default_config, file)

        simulator = ModbusSimulatorServer(
            modbus_server="test-device-server",
            modbus_device="test-device",
            http_host="localhost",
            http_port=18080,
            log_file="simulator.log",
            json_file=str(config_path),
        )

        # this will finish almost immediately; no need to keep a task
        await simulator.run_forever(only_start=True)

        # wait for the simulator to start
        await simulator.ready_event.wait()

        try:
            yield simulator
        finally:
            await simulator.stop()

    async def test_registers_json_valid(self, client, simulator):
        """Test the /restapi/registers endpoint with valid parameters."""
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/registers"
        data = {
            "submit": "Registers",
            "range_start": 16,
            "range_stop": 16,
        }

        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()

            assert "result" in json_response
            assert "footer" in json_response
            assert "register_types" in json_response
            assert "register_actions" in json_response
            assert "register_rows" in json_response

            assert json_response["result"] == "ok"

            # Check that we got the correct register and correct fields. Ignore
            # the contents of the ones that haven't been explicitly set in
            # config, just make sure they are present.
            assert json_response["register_rows"][0]["index"] == "16"
            assert json_response["register_rows"][0]["type"] == "uint16"
            assert json_response["register_rows"][0]["value"] == "3124"
            assert "action" in json_response["register_rows"][0]
            assert "access" in json_response["register_rows"][0]
            assert "count_read" in json_response["register_rows"][0]
            assert "count_write" in json_response["register_rows"][0]

    async def test_registers_json_invalid_params(self, client, simulator):
        """Test the /restapi/registers endpoint with invalid parameters."""
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/registers"
        data = {
            "submit": "Registers",
            "range_start": "invalid",
            "range_stop": 5,
        }

        async with client.post(url, json=data) as resp:
            # At the moment, errors are stored in the data. Only malformed
            # requests or bad endpoints will return a non-200 status code.
            assert resp.status == 200

            json_response = await resp.json()

            assert "error" in json_response
            assert json_response["error"] == "Invalid range parameters"

    async def test_registers_json_non_existent_range(self, client, simulator):
        """Test the /restapi/registers endpoint with a non-existent range."""
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/registers"
        data = {
            "submit": "Registers",
            "range_start": 5,
            "range_stop": 7,
        }

        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()
            assert json_response["result"] == "ok"

            # The simulator should respond with all of the ranges, but the ones that
            # do not exist are marked as "invalid"
            assert len(json_response["register_rows"]) == 3

            assert json_response["register_rows"][0]["index"] == "5"
            assert json_response["register_rows"][0]["type"] == "bits"
            assert json_response["register_rows"][1]["index"] == "6"
            assert json_response["register_rows"][1]["type"] == "invalid"
            assert json_response["register_rows"][2]["index"] == "7"
            assert json_response["register_rows"][2]["type"] == "bits"

    async def test_registers_json_set_value(self, client, simulator):
        """Test the /restapi/registers endpoint with a set value request."""
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/registers"
        data = {
            "submit": "Set",
            "register": 16,
            "value": 1234,
            # The range parameters are her edue to the API not being properly
            # formed (yet). They are equivalent of form fields that should not
            # be present in a smark json request.
            "range_start": 16,
            "range_stop": 16,
        }

        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()

            assert "result" in json_response
            assert json_response["result"] == "ok"

            # Check that the value was set correctly
            assert json_response["register_rows"][0]["index"] == "16"
            assert json_response["register_rows"][0]["value"] == "1234"

        # Double check that the value was set correctly, not just the response
        data2 = {
            "submit": "Registers",
            "range_start": 16,
            "range_stop": 16,
        }
        async with client.post(url, json=data2) as resp:
            assert resp.status == 200

            json_response = await resp.json()
            assert json_response["result"] == "ok"

            assert json_response["register_rows"][0]["index"] == "16"
            assert json_response["register_rows"][0]["value"] == "1234"

    @pytest.mark.parametrize(("register", "value"), [(16, 0), (0, 1234)])
    async def test_registers_json_set_zero(self, client, simulator, register, value):
        """Test the /restapi/registers endpoint with 0 as value and as register."""
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/registers"
        data = {
            "submit": "Set",
            "register": register,
            "value": value,
            "range_start": register,
            "range_stop": register,
        }

        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()
            assert json_response["result"] == "ok"
            assert json_response["register_rows"][0]["index"] == str(register)
            assert json_response["register_rows"][0]["value"] == str(value)

    @pytest.mark.parametrize(
        ("value", "result", "stored_value", "access"),
        [
            (-32769, "Register value out of range", "14661", "False"),
            (65536, "Register value out of range", "14661", "False"),
            (-7, "ok", "65529", "True"),
            (-32768, "ok", "32768", "True"),
            (65535, "ok", "65535", "True"),
        ],
    )
    async def test_registers_json_set_value_range(
        self, client, simulator, value, result, stored_value, access
    ):
        """Test the register value bounds on the /restapi/registers endpoint."""
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/registers"
        data = {
            "submit": "Set",
            "register": 19,
            "value": value,
            "writeable": True,
            "range_start": 19,
            "range_stop": 19,
        }

        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()
            assert json_response["result"] == result
            assert json_response["register_rows"][0]["value"] == stored_value
            assert json_response["register_rows"][0]["access"] == access

    async def test_registers_json_set_invalid_value(self, client, simulator):
        """Test the /restapi/registers endpoint with an invalid set value request."""
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/registers"
        data = {
            "submit": "Set",
            "register": 16,
            "value": "invalid",
        }

        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()

            assert "error" in json_response
            # Do not check for error content. It is currently
            # unhandled, so it is not guaranteed to be consistent.

    @pytest.mark.parametrize(
        "response_type",
        [
            http_server.RESPONSE_NORMAL,
            http_server.RESPONSE_ERROR,
            http_server.RESPONSE_EMPTY,
            http_server.RESPONSE_JUNK,
        ],
    )
    @pytest.mark.parametrize(
        "call",
        [
            ("split_delay", 1),
            ("response_cr_pct", 1),
            ("response_delay", 1),
            ("response_error", 1),
            ("response_junk_datalen", 1),
            ("response_clear_after", 1),
        ],
    )
    async def test_calls_json_simulate(self, client, simulator, response_type, call):
        """
        Test the /restapi/calls endpoint to make sure simulations are set without errors.

        Some have extra parameters, others don't
        """
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/calls"

        # The default arguments which must be present in the request
        data = {
            "submit": "Simulate",
            "response_type": response_type,
            "response_split": "nomatter",
            "split_delay": 0,
            "response_cr": "nomatter",
            "response_cr_pct": 0,
            "response_delay": 0,
            "response_error": 0,
            "response_junk_datalen": 0,
            "response_clear_after": 0,
        }

        # Change the value of one call based on the parameter
        data[call[0]] = call[1]

        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()
            assert json_response["result"] == "ok"

    async def test_calls_json_simulate_reset_no_simulation(self, client, simulator):
        """
        Test the /restapi/calls endpoint with a reset request.

        Just make sure that there will be no error when resetting without triggering
        a simulation.
        """
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/calls"

        data = {
            "submit": "Reset",
        }

        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()
            assert json_response["result"] == "ok"

    async def test_calls_json_simulate_reset_with_simulation(self, client, simulator):
        """Test the /restapi/calls endpoint with a reset request after a simulation."""
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/calls"

        data = {
            "submit": "Simulate",
            "response_type": http_server.RESPONSE_EMPTY,
            "response_split": "nomatter",
            "split_delay": 0,
            "response_cr": "nomatter",
            "response_cr_pct": 0,
            "response_delay": 100,
            "response_error": 0,
            "response_junk_datalen": 0,
            "response_clear_after": 0,
        }

        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()
            assert json_response["result"] == "ok"

        data = {
            "submit": "Reset",
        }

        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()
            assert json_response["result"] == "ok"

    async def simulate(self, client, simulator, response_type, **kwargs):
        """Activate simulation of responses."""
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/calls"
        data = {
            "submit": "Simulate",
            "response_type": response_type,
            "response_delay": 0,
            "response_error": 0,
            "response_junk_datalen": 0,
            "response_clear_after": 1,
        }
        async with client.post(url, json=data | kwargs) as resp:
            assert (await resp.json())["simulation_action"] == "ACTIVE"

    async def monitor(self, client, simulator, **kwargs):
        """Activate monitoring of calls."""
        url = f"http://{simulator.http_host}:{simulator.http_port}/api/calls"
        params = {"submit": "Monitor", "function": -1} | kwargs
        async with client.get(url, params=params) as resp:
            assert resp.status == 200

    @pytest.fixture
    async def modbus_client(self, simulator):
        """Fixture to provide a modbus client connected to the simulator."""
        port = simulator.modbus_server.comm_params.source_address[1]
        async with AsyncModbusTcpClient(
            "127.0.0.1", port=port, timeout=0.5, retries=0
        ) as modbus_client:
            yield modbus_client

    async def test_simulate_error(self, client, simulator, modbus_client):
        """Test that error responses are sent, until cleared."""
        await self.simulate(
            client,
            simulator,
            http_server.RESPONSE_ERROR,
            response_error=ExcCodes.DEVICE_BUSY,
            response_clear_after=2,
        )
        for _ in range(2):
            response = await modbus_client.read_holding_registers(16)
            assert response.isError()
            assert response.exception_code == ExcCodes.DEVICE_BUSY
        response = await modbus_client.read_holding_registers(16)
        assert response.registers == [3124]

    @pytest.mark.parametrize(
        "response_type", [http_server.RESPONSE_EMPTY, http_server.RESPONSE_JUNK]
    )
    async def test_simulate_no_valid_response(
        self, client, simulator, modbus_client, response_type
    ):
        """Test that the client does not get a valid response, until cleared."""
        await self.simulate(client, simulator, response_type, response_junk_datalen=5)
        with pytest.raises(ModbusIOException):
            await modbus_client.read_holding_registers(16)
        response = await modbus_client.read_holding_registers(16)
        assert response.registers == [3124]

    async def test_simulate_junk_length(self, client, simulator):
        """Test that junk replaces the response with the requested length."""
        await self.simulate(
            client, simulator, http_server.RESPONSE_JUNK, response_junk_datalen=50
        )
        assert simulator._trace_packet(False, b"request") == b"request"
        assert len(simulator._trace_packet(True, b"response")) == 50
        assert simulator._trace_packet(True, b"response") == b"response"

    async def test_simulate_reset(self, client, simulator, modbus_client):
        """Test that reset stops the simulation."""
        await self.simulate(client, simulator, http_server.RESPONSE_ERROR)
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/calls"
        async with client.post(url, json={"submit": "Reset"}) as resp:
            assert not (await resp.json())["simulation_action"]
        response = await modbus_client.read_holding_registers(16)
        assert response.registers == [3124]

    async def test_error_codes(self, client, simulator):
        """Test that the listed error codes have the correct names."""
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/calls"
        async with client.post(url, json={"submit": "Reset"}) as resp:
            errors = (await resp.json())["function_error"]
        assert {entry["value"]: entry["text"] for entry in errors} == {
            code.value: code.name for code in ExcCodes
        }

    async def test_monitor(self, client, simulator, modbus_client):
        """Test that calls are listed when monitored."""
        await modbus_client.read_holding_registers(16)
        assert not simulator.call_list
        await self.monitor(client, simulator)
        await modbus_client.read_holding_registers(16, count=2)
        await self.simulate(client, simulator, http_server.RESPONSE_ERROR)
        await modbus_client.read_coils(1)
        assert [(call.call, call.fc) for call in simulator.call_list] == [
            (True, 3),
            (False, 3),
            (True, 1),
            (False, 0x81),
        ]
        assert simulator.call_list[0].address == 16
        assert simulator.call_list[0].count == 2

    async def test_monitor_filter(self, client, simulator, modbus_client):
        """Test that only calls matching the filter are listed."""
        await self.monitor(client, simulator, function=3, range_start=17, range_stop=18)
        for address in (16, 17, 18, 19):
            await modbus_client.read_holding_registers(address)
        await modbus_client.read_input_registers(17)
        assert [call.address for call in simulator.call_list if call.call] == [17, 18]
        assert len(simulator.call_list) == 4

    async def test_log_json_download(self, client, simulator):
        """
        Test the /restapi/log endpoint with a download request.

        This test is just a placeholder at the moment to make sure the endpoint
        is reachable. The actual functionality is not implemented.
        """
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/log"
        data = {
            "submit": "Download",
        }

        # The call is undefined. Just make sure it returns 200
        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()
            assert json_response["error"] == "log endpoint not implemented"

    async def test_log_json_monitor(self, client, simulator):
        """
        Test the /restapi/log endpoint with a monitor request.

        This test is just a placeholder at the moment to make sure the endpoint
        is reachable. The actual functionality is not implemented.
        """
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/log"
        data = {
            "submit": "Monitor",
        }

        # The call is undefined. Just make sure it returns 200
        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()
            assert json_response["error"] == "log endpoint not implemented"

    async def test_log_json_clear(self, client, simulator):
        """
        Test the /restapi/log endpoint with a clear request.

        This test is just a placeholder at the moment to make sure the endpoint
        is reachable. The actual functionality is not implemented.
        """
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/log"
        data = {
            "submit": "Clear",
        }

        # The call is undefined. Just make sure it returns 200
        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()
            assert json_response["error"] == "log endpoint not implemented"

    async def test_server_json_restart(self, client, simulator):
        """
        Test the /restapi/server endpoint with a restart request.

        This test is just a placeholder at the moment to make sure the endpoint
        is reachable. The actual functionality is not implemented.
        """
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/server"
        data = {
            "submit": "Restart",
        }

        # The call is undefined. Just make sure it returns 200
        async with client.post(url, json=data) as resp:
            assert resp.status == 200

            json_response = await resp.json()
            assert json_response["error"] == "server endpoint not implemented"

    @pytest.mark.parametrize(
        "headers",
        [
            {"Sec-Fetch-Site": "cross-site"},
            {"Sec-Fetch-Site": "same-site"},
            {"Origin": "http://attacker.example"},
            {"Origin": "null"},
            {"Host": "attacker.example"},
        ],
    )
    async def test_api_rejects_foreign_request(self, client, simulator, headers):
        """Test that cross-site and DNS rebinding requests cannot change state."""
        base = f"http://{simulator.http_host}:{simulator.http_port}"
        params = {
            "submit": "Set",
            "register": 16,
            "value": 1234,
            "range_start": 16,
            "range_stop": 16,
        }
        async with client.post(
            f"{base}/restapi/registers", json=params, headers=headers
        ) as resp:
            assert resp.status == 403
        async with client.get(
            f"{base}/api/registers",
            params={key: str(value) for key, value in params.items()},
            headers=headers,
        ) as resp:
            assert resp.status == 403

        data = {"submit": "Registers", "range_start": 16, "range_stop": 16}
        async with client.post(f"{base}/restapi/registers", json=data) as resp:
            json_response = await resp.json()
            assert json_response["register_rows"][0]["value"] == "3124"

    async def test_api_accepts_same_origin_request(self, client, simulator):
        """Test that requests from the web interface itself are accepted."""
        base = f"http://{simulator.http_host}:{simulator.http_port}"
        data = {
            "submit": "Set",
            "register": 16,
            "value": 1234,
            "range_start": 16,
            "range_stop": 16,
        }
        headers = {"Sec-Fetch-Site": "same-origin", "Origin": base}
        async with client.post(
            f"{base}/restapi/registers", json=data, headers=headers
        ) as resp:
            assert resp.status == 200
            json_response = await resp.json()
            assert json_response["register_rows"][0]["value"] == "1234"

    async def test_api_host_not_checked_on_all_interfaces(self, client, simulator):
        """Test that any Host header is accepted when not bound to loopback."""
        url = f"http://{simulator.http_host}:{simulator.http_port}/restapi/registers"
        simulator.http_host = "0.0.0.0"
        data = {"submit": "Registers", "range_start": 16, "range_stop": 16}
        async with client.post(
            url, json=data, headers={"Host": "simulator.example"}
        ) as resp:
            assert resp.status == 200

    async def test_default_http_host(self, tmp_path):
        """Test that the http server binds to localhost by default, as documented."""
        config_path = tmp_path / "config.json"
        with open(config_path, "w", encoding="utf-8") as file:
            json.dump(self.default_config, file)
        simulator = ModbusSimulatorServer(
            modbus_server="test-device-server",
            modbus_device="test-device",
            json_file=str(config_path),
        )
        assert simulator.http_host == "localhost"
