"""HTTP server for modbus simulator."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import importlib
import json
import os
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit


with contextlib.suppress(ImportError):
    from aiohttp import web

from ...datastore import ModbusServerContext, ModbusSimulatorContext
from ...datastore.simulator import CellType, Label
from ...logging import Log
from ...pdu import DefinePDU, ModbusPdu, PDUexception
from ..server import (
    ModbusSerialServer,
    ModbusTcpServer,
    ModbusTlsServer,
    ModbusUdpServer,
)


if TYPE_CHECKING:
    from aiohttp import web

MAX_FILTER = 1000

LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "::1")

RESPONSE_INACTIVE = -1
RESPONSE_NORMAL = 0
RESPONSE_ERROR = 1
RESPONSE_EMPTY = 2
RESPONSE_JUNK = 3


@dataclasses.dataclass()
class CallTracer:
    """Define call/response traces."""

    call: bool = False
    fc: int = -1
    address: int = -1
    count: int = -1
    data: bytes = b""


@dataclasses.dataclass()
class CallTypeMonitor:
    """Define Request/Response monitor."""

    active: bool = False
    trace_response: bool = False
    range_start: int = -1
    range_stop: int = -1
    function: int = -1
    hex: bool = False
    decode: bool = False


@dataclasses.dataclass()
class CallTypeResponse:
    """Define Response manipulation."""

    active: int = RESPONSE_INACTIVE
    split: int = 0
    delay: int = 0
    junk_len: int = 10
    error_response: int = 0
    change_rate: int = 0
    clear_after: int = 1


class ModbusSimulatorServer:
    """**ModbusSimulatorServer**.

    :param modbus_server: Server name in json file (default: "server")
    :param modbus_device: Device name in json file (default: "client")
    :param http_host: TCP host for HTTP (default: "localhost")
    :param http_port: TCP port for HTTP (default: 8080)
    :param json_file: setup file (default: "setup.json")
    :param custom_actions_module: python module with custom actions (default: none)

    if either http_port or http_host is none, HTTP will not be started.
    This class starts a http server, that serves a couple of endpoints:

    - **"<addr>/"** static files
    - **"<addr>/api/log"** log handling, HTML with GET, REST-API with post
    - **"<addr>/api/registers"** register handling, HTML with GET, REST-API with post
    - **"<addr>/api/calls"** call (function code / message) handling, HTML with GET, REST-API with post
    - **"<addr>/api/server"** server handling, HTML with GET, REST-API with post

    api requests from another site (Sec-Fetch-Site or Origin header) are rejected,
    and when bound to a loopback address, so are requests with a non loopback Host header.

    Example::

        from pymodbus import ModbusSimulatorServer

        async def run():
            simulator = ModbusSimulatorServer(
                modbus_server="my server",
                modbus_device="my device",
                http_host="localhost",
                http_port=8080)
            await simulator.run_forever(only_start=True)
            ...
            await simulator.stop()
    """

    def __init__(
        self,
        modbus_server: str = "server",
        modbus_device: str = "device",
        http_host: str = "localhost",
        http_port: int = 8080,
        log_file: str = "server.log",
        json_file: str = "setup.json",
        custom_actions_module: str | None = None,
    ):
        """Initialize http interface."""
        self.refresh_rate: int = 0
        self.register_filter: list[int] = []
        self.call_list: list[CallTracer] = []
        self.call_monitor = CallTypeMonitor()
        self.call_response = CallTypeResponse()

        with open(json_file, encoding="utf-8") as file:
            setup = json.load(file)

        comm_class = {
            "serial": ModbusSerialServer,
            "tcp": ModbusTcpServer,
            "tls": ModbusTlsServer,
            "udp": ModbusUdpServer,
        }
        if custom_actions_module:
            actions_module = importlib.import_module(custom_actions_module)
            custom_actions_dict = actions_module.custom_actions_dict
        else:
            custom_actions_dict = {}
        server = setup["server_list"][modbus_server]
        if server["comm"] != "serial":  # pragma: no cover
            server["address"] = (server["host"], server["port"])
            del server["host"]
            del server["port"]
        device = setup["device_list"][modbus_device]
        self.datastore_context = ModbusSimulatorContext(
            device, custom_actions_dict or None
        )
        datastore = None
        if "device_id" in server:
            # Designated ModBus unit address. Will only serve data if the address matches
            datastore = ModbusServerContext(
                devices={int(server["device_id"]): self.datastore_context}, single=False
            )
            del server["device_id"]
        else:
            # Will server any request regardless of addressing
            datastore = ModbusServerContext(devices=self.datastore_context, single=True)

        comm = comm_class[server.pop("comm")]
        framer = server.pop("framer")
        self.modbus_server = comm(
            framer=framer,
            context=datastore,
            trace_packet=self._trace_packet,
            trace_pdu=self._trace_pdu,
            **server,
        )
        self.serving: asyncio.Future[bool] = asyncio.Future()
        self.log_file = log_file
        self.site: web.TCPSite | None = None
        self.runner: web.AppRunner
        self.http_host = http_host
        self.http_port = http_port
        self.web_path = os.path.join(os.path.dirname(__file__), "web")
        self.web_app = web.Application()
        self.web_app.add_routes(
            [
                web.get("/api/{tail:[a-z]*}", self.handle_html),
                web.post("/restapi/{tail:[a-z]*}", self.handle_json),
                web.get("/{tail:[a-z0-9_.]*}", self.handle_html_static),
                web.get("/", self.handle_html_static),
            ]
        )
        self.web_app.on_startup.append(self.start_modbus_server)
        self.web_app.on_shutdown.append(self.stop_modbus_server)
        self.generator_html: dict[str, list[Any]] = {
            "log": ["", self.build_html_log],
            "registers": ["", self.build_html_registers],
            "calls": ["", self.build_html_calls],
            "server": ["", self.build_html_server],
        }
        self.generator_json: dict[str, Any] = {
            "log": self.build_json_log,
            "registers": self.build_json_registers,
            "calls": self.build_json_calls,
            "server": self.build_json_server,
        }
        self.submit_html: dict[str, Any] = {
            "Clear": self.action_clear,
            "Stop": self.action_stop,
            "Reset": self.action_reset,
            "Add": self.action_add,
            "Monitor": self.action_monitor,
            "Set": self.action_set,
            "Simulate": self.action_simulate,
        }
        for entry in self.generator_html:  # pylint: disable=consider-using-dict-items
            html_file = os.path.join(self.web_path, "generator", entry)
            with open(html_file, encoding="utf-8") as handle:
                self.generator_html[entry][0] = handle.read()
        app_key = getattr(web, "AppKey", str)  # fall back to str for aiohttp < 3.9.0
        self.api_key: str = app_key("modbus_server")
        self.ready_event = asyncio.Event()

    async def start_modbus_server(self, app: web.Application) -> None:
        """Start Modbus server as asyncio task."""
        app[self.api_key] = asyncio.create_task(self.modbus_server.serve_forever())
        app[self.api_key].set_name("simulator modbus server")
        Log.info(
            "Modbus server started on {}", self.modbus_server.comm_params.source_address
        )

    async def stop_modbus_server(self, app: web.Application) -> None:
        """Stop modbus server."""
        Log.info("Stopping modbus server")
        await self.modbus_server.shutdown()
        app[self.api_key].cancel()
        with contextlib.suppress(asyncio.exceptions.CancelledError):
            await app[self.api_key]

        Log.info("Modbus server Stopped")

    async def run_forever(self, only_start: bool = False) -> None:
        """Start modbus and http servers."""
        try:
            self.runner = web.AppRunner(self.web_app)
            await self.runner.setup()
            self.site = web.TCPSite(self.runner, self.http_host, self.http_port)
            await self.site.start()
            self.ready_event.set()
        except Exception as exc:
            Log.error("Error starting http server, reason: {}", exc)
            raise exc
        Log.info("HTTP server started on ({}:{})", self.http_host, self.http_port)
        if only_start:
            return
        await self.serving

    async def stop(self) -> None:
        """Stop modbus and http servers."""
        await self.runner.cleanup()
        self.site = None
        if not self.serving.done():
            self.serving.set_result(True)
        await asyncio.sleep(0)

    async def handle_html_static(
        self, request: web.Request
    ) -> web.FileResponse:  # pragma: no cover
        """Handle static html."""
        if not (page := request.path[1:]):
            page = "index.html"
        file = os.path.normpath(os.path.join(self.web_path, page))
        if not file.startswith(self.web_path):
            raise ValueError(f"File access outside {self.web_path} not permitted.")
        try:
            with open(file, encoding="utf-8"):
                return web.FileResponse(file)
        except (FileNotFoundError, IsADirectoryError) as exc:
            raise web.HTTPNotFound(reason="File not found") from exc

    def check_request(self, request: web.Request) -> None:
        """Reject cross-site and DNS rebinding requests to the api."""
        if request.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
            raise web.HTTPForbidden(reason="Cross-site request rejected")
        origin = request.headers.get("Origin")
        if origin is not None and urlsplit(origin).netloc != request.host:
            raise web.HTTPForbidden(reason="Cross-origin request rejected")
        if self.http_host in LOOPBACK_HOSTS and request.url.host not in LOOPBACK_HOSTS:
            raise web.HTTPForbidden(reason="Host not allowed")

    async def handle_html(
        self, request: web.Request
    ) -> web.Response:  # pragma: no cover
        """Handle html."""
        self.check_request(request)
        page_type = request.path.split("/")[-1]
        params = dict(request.query)
        if refresh := params.pop("refresh", None):
            self.refresh_rate = int(refresh)
        if self.refresh_rate > 0:
            html = self.generator_html[page_type][0].replace(
                "<!--REFRESH-->",
                f'<meta http-equiv="refresh" content="{self.refresh_rate}">',
            )
        else:
            html = self.generator_html[page_type][0].replace("<!--REFRESH-->", "")
        new_page = self.generator_html[page_type][1](params, html)
        return web.Response(text=new_page, content_type="text/html")

    async def handle_json(self, request: web.Request) -> web.Response:
        """Handle api registers."""
        self.check_request(request)
        command = request.path.split("/")[-1]
        params = await request.json()
        try:
            result = self.generator_json[command](params)
        except (KeyError, ValueError, TypeError, IndexError) as exc:
            Log.error("Unhandled error during json request: {}", exc)
            return web.json_response(
                {"result": "error", "error": f"Unhandled error Error: {exc}"}
            )
        return web.json_response(result)

    def build_html_registers(
        self, params: dict[str, Any], html: str
    ) -> str:  # pragma: no cover
        """Build html registers page."""
        result_txt, foot = self.helper_handle_submit(params, self.submit_html)
        if not result_txt:
            result_txt = "ok"
        if not foot:
            if self.register_filter:
                foot = f"{len(self.register_filter)} register(s) monitored"
            else:
                foot = "Nothing selected"
        register_types = "".join(
            f"<option value={reg_id}>{CellType(reg_id).name}</option>"
            for reg_id in CellType
        )
        register_actions = "".join(
            f"<option value={action_id}>{name}</option>"
            for name, action_id in self.datastore_context.action_name_to_id.items()
        )
        rows = ""
        for i in self.register_filter:
            inx, reg = self.datastore_context.get_text_register(i)
            if reg.type == Label.next:
                continue
            row = "".join(
                f"<td>{entry}</td>"
                for entry in (
                    inx,
                    reg.type,
                    reg.access,
                    reg.action,
                    reg.value,
                    reg.count_read,
                    reg.count_write,
                )
            )
            rows += f"<tr>{row}</tr>"
        new_html = (
            html.replace("<!--REGISTER_ACTIONS-->", register_actions)
            .replace("<!--REGISTER_TYPES-->", register_types)
            .replace("<!--REGISTER_FOOT-->", foot)
            .replace("<!--REGISTER_ROWS-->", rows)
            .replace("<!--RESULT-->", result_txt)
        )
        return new_html

    def build_html_calls(
        self, params: dict[str, Any], html: str
    ) -> str:  # pragma: no cover
        """Build html calls page."""
        result_txt, foot = self.helper_handle_submit(params, self.submit_html)
        if not foot:
            foot = "Montitoring active" if self.call_monitor.active else "not active"
        if not result_txt:
            result_txt = "ok"

        function_error = ""
        for i, txt in (
            (1, "ILLEGAL_FUNCTION"),
            (2, "ILLEGAL_ADDRESS"),
            (3, "ILLEGAL_VALUE"),
            (4, "DEVICE_FAILURE"),
            (5, "ACKNOWLEDGE"),
            (6, "DEVICE_BUSY"),
            (7, "NEGATIVE_ACKNOWLEDGE"),
            (8, "MEMORY_PARITY_ERROR"),
            (10, "GATEWAY_PATH_UNAVIABLE"),
            (11, "GATEWAY_NO_RESPONSE"),
        ):
            selected = "selected" if i == self.call_response.error_response else ""
            function_error += f"<option value={i} {selected}>{txt}</option>"
        range_start_html = (
            str(self.call_monitor.range_start)
            if self.call_monitor.range_start != -1
            else ""
        )
        range_stop_html = (
            str(self.call_monitor.range_stop)
            if self.call_monitor.range_stop != -1
            else ""
        )
        function_codes = ""
        for function in DefinePDU.pdu_table:
            selected = "selected" if function == self.call_monitor.function else ""
            function_codes += (
                f"<option value={function} {selected}>function code name</option>"
            )
        simulation_action = (
            "ACTIVE" if self.call_response.active != RESPONSE_INACTIVE else ""
        )

        max_len = MAX_FILTER if self.call_monitor.active else 0
        while len(self.call_list) > max_len:
            del self.call_list[0]
        call_rows = ""
        for entry in reversed(self.call_list):
            call_rows += f"<tr><td>{entry.call} - {entry.fc}</td><td>{entry.address}</td><td>{entry.count}</td><td>{entry.data.decode()}</td></tr>"
        new_html = (
            html.replace("<!--SIMULATION_ACTIVE-->", simulation_action)
            .replace("FUNCTION_RANGE_START", range_start_html)
            .replace("FUNCTION_RANGE_STOP", range_stop_html)
            .replace("<!--FUNCTION_CODES-->", function_codes)
            .replace(
                "FUNCTION_SHOW_HEX_CHECKED", "checked" if self.call_monitor.hex else ""
            )
            .replace(
                "FUNCTION_SHOW_DECODED_CHECKED",
                "checked" if self.call_monitor.decode else "",
            )
            .replace(
                "FUNCTION_RESPONSE_NORMAL_CHECKED",
                "checked" if self.call_response.active == RESPONSE_NORMAL else "",
            )
            .replace(
                "FUNCTION_RESPONSE_ERROR_CHECKED",
                "checked" if self.call_response.active == RESPONSE_ERROR else "",
            )
            .replace(
                "FUNCTION_RESPONSE_EMPTY_CHECKED",
                "checked" if self.call_response.active == RESPONSE_EMPTY else "",
            )
            .replace(
                "FUNCTION_RESPONSE_JUNK_CHECKED",
                "checked" if self.call_response.active == RESPONSE_JUNK else "",
            )
            .replace(
                "FUNCTION_RESPONSE_SPLIT_CHECKED",
                "checked" if self.call_response.split > 0 else "",
            )
            .replace("FUNCTION_RESPONSE_SPLIT_DELAY", str(self.call_response.split))
            .replace(
                "FUNCTION_RESPONSE_CR_CHECKED",
                "checked" if self.call_response.change_rate > 0 else "",
            )
            .replace("FUNCTION_RESPONSE_CR_PCT", str(self.call_response.change_rate))
            .replace("FUNCTION_RESPONSE_DELAY", str(self.call_response.delay))
            .replace("FUNCTION_RESPONSE_JUNK", str(self.call_response.junk_len))
            .replace("<!--FUNCTION_ERROR-->", function_error)
            .replace(
                "FUNCTION_RESPONSE_CLEAR_AFTER", str(self.call_response.clear_after)
            )
            .replace("<!--FC_ROWS-->", call_rows)
            .replace("<!--FC_FOOT-->", foot)
        )
        return new_html

    def build_html_log(
        self, _params: dict[str, Any], html: str
    ) -> str:  # pragma: no cover
        """Build html log page."""
        return html

    def build_html_server(
        self, _params: dict[str, Any], html: str
    ) -> str:  # pragma: no cover
        """Build html server page."""
        return html

    def build_json_registers(self, params: dict[str, Any]) -> dict[str, Any]:
        """Build json registers response."""
        # Process params using the helper function
        result_txt, foot = self.helper_handle_submit(
            params,
            {
                "Set": self.action_set,
            },
        )

        if not result_txt:  # pragma: no cover
            result_txt = "ok"
        if not foot:  # pragma: no cover
            foot = "Operation completed successfully"

        # Extract necessary parameters
        try:
            range_start = int(params.get("range_start", 0))
            range_stop = int(params.get("range_stop", range_start))
        except ValueError:
            return {"result": "error", "error": "Invalid range parameters"}

        # Retrieve register details
        register_rows = []
        for i in range(range_start, range_stop + 1):
            inx, reg = self.datastore_context.get_text_register(i)
            row = {
                "index": inx,
                "type": reg.type,
                "access": reg.access,
                "action": reg.action,
                "value": reg.value,
                "count_read": reg.count_read,
                "count_write": reg.count_write,
            }
            register_rows.append(row)

        # Generate register types and actions (assume these are predefined mappings)
        register_types = {celltype.name: celltype.value for celltype in CellType}
        register_actions = dict(self.datastore_context.action_name_to_id)

        # Build the JSON response
        json_response = {
            "result": result_txt,
            "footer": foot,
            "register_types": register_types,
            "register_actions": register_actions,
            "register_rows": register_rows,
        }

        return json_response

    def build_json_calls(self, params: dict[str, Any]) -> dict[str, Any]:
        """Build json calls response."""
        result_txt, foot = self.helper_handle_submit(
            params,
            {
                "Reset": self.action_reset,
                "Add": self.action_add,
                "Simulate": self.action_simulate,
            },
        )
        if not foot:  # pragma: no cover
            foot = "Monitoring active" if self.call_monitor.active else "not active"
        if not result_txt:  # pragma: no cover
            result_txt = "ok"

        function_error = []
        for i, txt in (
            (1, "ILLEGAL_FUNCTION"),
            (2, "ILLEGAL_ADDRESS"),
            (3, "ILLEGAL_VALUE"),
            (4, "DEVICE_FAILURE"),
            (5, "ACKNOWLEDGE"),
            (6, "DEVICE_BUSY"),
            (7, "NEGATIVE_ACKNOWLEDGE"),
            (8, "MEMORY_PARITY_ERROR"),
            (10, "GATEWAY_PATH_UNAVIABLE"),
            (11, "GATEWAY_NO_RESPONSE"),
        ):
            function_error.append(
                {
                    "value": i,
                    "text": txt,
                    "selected": i == self.call_response.error_response,
                }
            )

        range_start = (
            self.call_monitor.range_start
            if self.call_monitor.range_start != -1
            else None
        )
        range_stop = (
            self.call_monitor.range_stop if self.call_monitor.range_stop != -1 else None
        )

        function_codes = []
        for function in DefinePDU.pdu_table:
            function_codes.append(
                {
                    "value": function,
                    "text": "function code name",
                    "selected": function == self.call_monitor.function,
                }
            )

        simulation_action = (
            "ACTIVE" if self.call_response.active != RESPONSE_INACTIVE else ""
        )

        max_len = MAX_FILTER if self.call_monitor.active else 0
        while len(self.call_list) > max_len:  # pragma: no cover
            del self.call_list[0]
        call_rows = []
        for entry in reversed(self.call_list):  # pragma: no cover
            call_rows.append(
                {
                    "call": entry.call,
                    "fc": entry.fc,
                    "address": entry.address,
                    "count": entry.count,
                    "data": entry.data.decode(),
                }
            )

        json_response = {
            "simulation_action": simulation_action,
            "range_start": range_start,
            "range_stop": range_stop,
            "function_codes": function_codes,
            "function_show_hex_checked": self.call_monitor.hex,
            "function_show_decoded_checked": self.call_monitor.decode,
            "function_response_normal_checked": self.call_response.active
            == RESPONSE_NORMAL,
            "function_response_error_checked": self.call_response.active
            == RESPONSE_ERROR,
            "function_response_empty_checked": self.call_response.active
            == RESPONSE_EMPTY,
            "function_response_junk_checked": self.call_response.active
            == RESPONSE_JUNK,
            "function_response_split_checked": self.call_response.split > 0,
            "function_response_split_delay": self.call_response.split,
            "function_response_cr_checked": self.call_response.change_rate > 0,
            "function_response_cr_pct": self.call_response.change_rate,
            "function_response_delay": self.call_response.delay,
            "function_response_junk": self.call_response.junk_len,
            "function_error": function_error,
            "function_response_clear_after": self.call_response.clear_after,
            "call_rows": call_rows,
            "foot": foot,
            "result": result_txt,
        }

        return json_response

    def build_json_log(self, params: dict[str, Any]) -> dict[str, Any]:
        """Build json log page."""
        return {
            "result": "error",
            "error": "log endpoint not implemented",
            "params": params,
        }

    def build_json_server(self, params: dict[str, Any]) -> dict[str, Any]:
        """Build html server page."""
        return {
            "result": "error",
            "error": "server endpoint not implemented",
            "params": params,
        }

    def helper_handle_submit(
        self,
        params: dict[str, Any],
        submit_actions: dict[
            str, Callable[[dict[str, Any], int, int], tuple[str | None, str | None]]
        ],
    ) -> tuple[str | None, str | None]:
        """Build html register submit."""
        try:
            range_start = int(params.get("range_start", -1))
        except ValueError:
            range_start = -1
        try:
            range_stop = int(params.get("range_stop", range_start))
        except ValueError:  # pragma: no cover
            range_stop = -1
        if (submit := params["submit"]) not in submit_actions:
            return None, None
        return submit_actions[submit](params, range_start, range_stop)

    def action_clear(
        self, _params: dict[str, Any], _range_start: int, _range_stop: int
    ) -> tuple[str | None, str | None]:  # pragma: no cover
        """Clear register filter."""
        self.register_filter = []
        return None, None

    def action_stop(
        self, _params: dict[str, Any], _range_start: int, _range_stop: int
    ) -> tuple[str | None, str | None]:  # pragma: no cover
        """Stop call monitoring."""
        self.call_monitor = CallTypeMonitor()
        return None, "Stopped monitoring"

    def action_reset(
        self, _params: dict[str, Any], _range_start: int, _range_stop: int
    ) -> tuple[str | None, str | None]:
        """Reset call simulation."""
        self.call_response = CallTypeResponse()
        return None, None

    def action_add(
        self, params: dict[str, Any], range_start: int, range_stop: int
    ) -> tuple[str | None, str | None]:  # pragma: no cover
        """Build list of registers matching filter."""
        reg_action = int(params.get("action", -1))
        reg_writeable = "writeable" in params
        reg_type = int(params.get("type", -1))
        filter_updated = 0
        if range_start != -1:
            steps = range(range_start, range_stop + 1)
        else:
            steps = range(self.datastore_context.register_count)
        for i in steps:
            if range_start != -1 and (i < range_start or i > range_stop):
                continue
            reg = self.datastore_context.registers[i]
            skip_filter = reg_writeable and not reg.access
            skip_filter |= reg_type not in (-1, reg.type)
            skip_filter |= reg_action not in (-1, reg.action)
            skip_filter |= i in self.register_filter
            if skip_filter:
                continue
            self.register_filter.append(i)
            filter_updated += 1
            if len(self.register_filter) >= MAX_FILTER:
                self.register_filter.sort()
                return None, f"Max. filter size {MAX_FILTER} exceeded!"
        self.register_filter.sort()
        return None, None

    def action_monitor(
        self, params: dict[str, Any], range_start: int, range_stop: int
    ) -> tuple[str | None, str | None]:  # pragma: no cover
        """Start monitoring calls."""
        self.call_monitor.range_start = range_start
        self.call_monitor.range_stop = range_stop
        self.call_monitor.function = (
            int(params["function"]) if params["function"] else -1
        )
        self.call_monitor.hex = "show_hex" in params
        self.call_monitor.decode = "show_decode" in params
        self.call_monitor.active = True
        return None, None

    def action_set(
        self, params: dict[str, Any], _range_start: int, _range_stop: int
    ) -> tuple[str | None, str | None]:  # pragma: no cover
        """Set register value."""
        if (register := params["register"]) in {"", None}:
            return "Missing register", None
        register = int(register)
        if (value := params["value"]) not in {"", None}:
            value = int(value)
            if not -32768 <= value <= 65535:
                return "Register value out of range", None
            self.datastore_context.registers[register].value = value & 0xFFFF
        if bool(params.get("writeable", False)):
            self.datastore_context.registers[register].access = True
        return None, None

    def action_simulate(
        self, params: dict[str, Any], _range_start: int, _range_stop: int
    ) -> tuple[str | None, str | None]:  # pragma: no cover
        """Simulate responses."""
        self.call_response.active = int(params["response_type"])
        if "response_split" in params:
            if params["split_delay"]:
                self.call_response.split = int(params["split_delay"])
            else:
                self.call_response.split = 1
        else:
            self.call_response.split = 0
        if "response_cr" in params:
            if params["response_cr_pct"]:
                self.call_response.change_rate = int(params["response_cr_pct"])
            else:
                self.call_response.change_rate = 0
        else:
            self.call_response.change_rate = 0
        if params["response_delay"]:
            self.call_response.delay = int(params["response_delay"])
        else:
            self.call_response.delay = 0
        if params["response_junk_datalen"]:
            self.call_response.junk_len = int(params["response_junk_datalen"])
        else:
            self.call_response.junk_len = 0
        self.call_response.error_response = int(params["response_error"])
        if params["response_clear_after"]:
            self.call_response.clear_after = int(params["response_clear_after"])
        else:
            self.call_response.clear_after = 1
        return None, None

    def _monitor_call(self, is_request: bool, pdu: ModbusPdu) -> None:
        """Add request/response to the call list."""
        self.call_list.append(
            CallTracer(
                call=is_request,
                fc=pdu.function_code,
                address=getattr(pdu, "address", -1),
                count=getattr(pdu, "count", -1),
                data=b"-",
            )
        )
        del self.call_list[:-MAX_FILTER]

    def _is_monitored(self, request: ModbusPdu) -> bool:
        """Check if the request matches the monitor filter."""
        monitor = self.call_monitor
        if not monitor.active or monitor.function not in (-1, request.function_code):
            return False
        address: int = getattr(request, "address", -1)
        if -1 in (monitor.range_start, address):
            return True
        return monitor.range_start <= address <= monitor.range_stop

    def _trace_pdu(self, sending: bool, pdu: ModbusPdu) -> ModbusPdu:
        """Monitor calls and simulate error responses."""
        if not sending:
            self.call_monitor.trace_response = self._is_monitored(pdu)
            if self.call_monitor.trace_response:
                self._monitor_call(True, pdu)
            return pdu
        if self.call_response.active == RESPONSE_ERROR:
            Log.warning("Simulator, sending error response")
            pdu = PDUexception(
                pdu.dev_id,
                pdu.function_code,
                self.call_response.error_response,
                transaction_id=pdu.transaction_id,
            )
        if self.call_monitor.trace_response:
            self._monitor_call(False, pdu)
            self.call_monitor.trace_response = False
        return pdu

    def _trace_packet(self, sending: bool, data: bytes) -> bytes:
        """Simulate empty and junk responses, and count the simulated responses."""
        if not sending or self.call_response.active == RESPONSE_INACTIVE:
            return data
        if self.call_response.active == RESPONSE_EMPTY:
            Log.warning("Simulator, sending empty response")
            data = b""
        elif self.call_response.active == RESPONSE_JUNK:
            Log.warning("Simulator, sending junk response")
            data = os.urandom(self.call_response.junk_len)
        self.call_response.clear_after -= 1
        if self.call_response.clear_after <= 0:
            Log.info("Simulator, response simulation ended due to clear_after")
            self.call_response.active = RESPONSE_INACTIVE
        return data
