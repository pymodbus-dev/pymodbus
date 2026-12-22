"""Test transport."""

import asyncio
import contextlib
import os
import select
import sys
import time
from functools import partial
from unittest import mock

import pytest
import serial

from pymodbus.transport.serialtransport import (
    SerialTransport,
    create_serial_connection,
)


@mock.patch(
    "pymodbus.transport.serialtransport.serial.serial_for_url", mock.MagicMock()
)
class TestTransportSerial:
    """Test transport serial module."""

    async def test_init(self):
        """Test null modem init."""
        SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )

    async def test_loop(self):
        """Test asyncio abstract methods."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        assert comm.loop

    @pytest.mark.parametrize("inx", range(0, 11))
    async def test_abstract_methods(self, inx):
        """Test asyncio abstract methods."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        methods = [
            partial(comm.get_protocol),
            partial(comm.set_protocol, None),
            partial(comm.get_write_buffer_limits),
            partial(comm.can_write_eof),
            partial(comm.write_eof),
            partial(comm.set_write_buffer_limits, 1024, 1),
            partial(comm.get_write_buffer_size),
            partial(comm.is_reading),
            partial(comm.pause_reading),
            partial(comm.resume_reading),
            partial(comm.is_closing),
        ]
        methods[inx]()  # type: ignore[operator]

    @pytest.mark.parametrize("inx", range(0, 4))
    async def test_external_methods(self, inx):
        """Test external methods."""
        comm = SerialTransport(
            mock.MagicMock(), mock.Mock(), "dummy", None, None, None, None, None
        )
        comm.sync_serial.read = mock.MagicMock(return_value="abcd")  # type: ignore[method-assign]
        comm.sync_serial.write = mock.MagicMock(return_value=4)  # type: ignore[method-assign]
        comm.sync_serial.fileno = mock.MagicMock(return_value=2)  # type: ignore[method-assign]
        comm.async_loop.add_writer = mock.MagicMock()  # type: ignore[method-assign]
        comm.async_loop.add_reader = mock.MagicMock()  # type: ignore[method-assign]
        comm.async_loop.remove_writer = mock.MagicMock()  # type: ignore[method-assign]
        comm.async_loop.remove_reader = mock.MagicMock()  # type: ignore[method-assign]
        comm.sync_serial.in_waiting = False  # type: ignore[misc]

        methods = [
            partial(comm.write, b"abcd"),
            partial(comm.flush),
            partial(comm.close),
            partial(comm.abort),
        ]
        methods[inx]()

    @pytest.mark.skipif(os.name == "nt", reason="Windows not supported")
    async def test_create_serial(self):
        """Test external methods."""
        transport, protocol = await create_serial_connection(
            asyncio.get_running_loop(), mock.Mock, "dummy"
        )
        assert transport
        assert protocol
        transport.close()

    @pytest.mark.skipif(SerialTransport.force_poll, reason="Serial poll not supported")
    async def test_force_poll(self):
        """Test external methods."""
        SerialTransport.force_poll = True
        transport, protocol = await create_serial_connection(
            asyncio.get_running_loop(), mock.Mock, "dummy"
        )
        await asyncio.sleep(0)
        assert transport
        assert protocol
        transport.close()
        SerialTransport.force_poll = False

    @pytest.mark.skipif(SerialTransport.force_poll, reason="Serial poll not supported")
    async def test_write_force_poll(self):
        """Test write with poll."""
        SerialTransport.force_poll = True
        transport, _ = await create_serial_connection(
            asyncio.get_running_loop(), mock.Mock, "dummy"
        )
        await asyncio.sleep(0)
        transport.write(b"abcd")
        await asyncio.sleep(0.5)
        transport.close()
        SerialTransport.force_poll = False

    async def test_close(self):
        """Test close."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        comm.sync_serial = None  # type: ignore[assignment]
        comm.close()

    async def test_close_failing(self):
        """Test the protocol is informed, even if pyserial close() fails."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        sync_serial = comm.sync_serial
        sync_serial.close = mock.Mock(  # type: ignore[method-assign]
            side_effect=RuntimeError("blocking call")
        )
        comm.poll_task = mock.Mock()
        exc = serial.SerialException("test")
        comm.close(exc=exc)
        sync_serial.close.assert_called_once()
        comm.intern_protocol.connection_lost.assert_called_once_with(exc)  # type: ignore[attr-defined]
        assert comm.sync_serial is None

    @pytest.mark.skipif(os.name == "nt", reason="Windows not supported")
    async def test_polling(self):
        """Test polling."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        comm.sync_serial = mock.MagicMock()
        comm.sync_serial.read.side_effect = asyncio.CancelledError("test")
        with contextlib.suppress(asyncio.CancelledError):
            await comm.polling_task()

    @pytest.mark.skipif(os.name == "nt", reason="Windows not supported")
    async def test_poll_task(self):
        """Test polling."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        comm.sync_serial = mock.MagicMock()
        comm.sync_serial.read.side_effect = serial.SerialException("test")
        await comm.polling_task()

    @pytest.mark.skipif(os.name == "nt", reason="Windows not supported")
    async def test_poll_task2(self):
        """Test polling."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        comm.sync_serial = mock.MagicMock()
        comm.sync_serial = mock.MagicMock()
        comm.sync_serial.write.return_value = 4
        comm.intern_write_buffer.append(b"abcd")
        comm.sync_serial.read.side_effect = serial.SerialException("test")
        await comm.polling_task()

    @pytest.mark.parametrize("failing", ["in_waiting", "write"])
    async def test_poll_task_port_gone(self, failing):
        """Test the protocol is informed, when the port is gone while polling."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        exc = serial.SerialException("ClearCommError failed")
        comm.sync_serial = mock.MagicMock()
        if failing == "in_waiting":
            type(comm.sync_serial).in_waiting = mock.PropertyMock(side_effect=exc)
        else:
            comm.sync_serial.write.side_effect = exc
            comm.intern_write_buffer.append(b"abcd")
        comm.force_poll = True
        comm.setup()
        assert comm.poll_task
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(comm.poll_task, 1)
        comm.intern_protocol.connection_lost.assert_called_once_with(exc)  # type: ignore[attr-defined]

    @pytest.mark.skipif(os.name == "nt", reason="Windows not supported")
    async def test_write_exception(self):
        """Test write exception."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        comm.sync_serial = mock.MagicMock()
        comm.sync_serial.write.side_effect = BlockingIOError("test")
        comm.intern_write_ready()
        comm.sync_serial.write.side_effect = serial.SerialException("test")
        comm.intern_write_ready()

    @pytest.mark.skipif(os.name == "nt", reason="Windows not supported")
    async def test_write_ok(self):
        """Test write exception."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        comm.sync_serial = mock.MagicMock()
        comm.sync_serial.write.return_value = 4
        comm.intern_write_buffer.append(b"abcd")
        comm.intern_write_ready()

    @pytest.mark.skipif(os.name == "nt", reason="Windows not supported")
    async def test_write_len(self):
        """Test write exception."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        comm.sync_serial = mock.MagicMock()
        comm.sync_serial.write.return_value = 3
        comm.async_loop.add_writer = mock.Mock()  # type: ignore[method-assign]
        comm.intern_write_buffer.append(b"abcd")
        comm.intern_write_ready()

    @pytest.mark.parametrize("polling", [False, True])
    @pytest.mark.parametrize("writes", [(0, 2, 2), (2, 0, 2), (0, 0, 4), (None, 4)])
    async def test_zero_length_write_retains_buffer(self, polling, writes):
        """A nonblocking zero-byte write must not drop a pending RTU frame."""
        loop = mock.MagicMock()
        comm = SerialTransport(loop, mock.Mock(), "dummy", None, None, None, None, None)
        if polling:
            comm.poll_task = mock.Mock()
        serial_write = mock.MagicMock(side_effect=writes)
        comm.intern_write_buffer.append(b"abcd")

        with mock.patch.object(comm.sync_serial, "write", serial_write):
            sent = 0
            for written in writes:
                comm.intern_write_ready()
                assert serial_write.call_args.args[0] == b"abcd"[sent:]
                sent += written or 0
                assert comm.intern_write_buffer == (
                    [b"abcd"[sent:]] if sent < 4 else []
                )
        assert comm.intern_write_buffer == []
        assert serial_write.call_count == len(writes)
        if polling:
            loop.add_writer.assert_not_called()
        else:
            assert loop.add_writer.call_count == len(writes) - 1

    @pytest.mark.skipif(os.name == "nt", reason="Windows not supported")
    async def test_write_force(self):
        """Test write exception."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        comm.poll_task = True  # type: ignore[assignment]
        comm.sync_serial = mock.MagicMock()
        comm.sync_serial.write.return_value = 3
        comm.intern_write_buffer.append(b"abcd")
        comm.intern_write_ready()

    @pytest.mark.skipif(os.name == "nt", reason="Windows not supported")
    async def test_read_ready(self):
        """Test polling."""
        comm = SerialTransport(
            asyncio.get_running_loop(),
            mock.Mock(),
            "dummy",
            None,
            None,
            None,
            None,
            None,
        )
        comm.sync_serial = mock.MagicMock()
        comm.intern_protocol = mock.Mock()
        comm.sync_serial.read = mock.Mock()
        comm.sync_serial.read.return_value = b""
        comm.intern_read_ready()
        comm.intern_protocol.data_received.assert_not_called()
        comm.sync_serial.read.return_value = b"abcd"
        comm.intern_read_ready()
        comm.intern_protocol.data_received.assert_called_once()

    async def test_import_pyserial(self):
        """Test pyserial not installed."""
        with mock.patch.dict(sys.modules, {"no_modules": None}) as mock_modules:
            del mock_modules["serial"]
            with pytest.raises(RuntimeError):
                SerialTransport(
                    asyncio.get_running_loop(),
                    mock.Mock(),
                    "dummy",
                    None,
                    None,
                    None,
                    None,
                    None,
                )


@pytest.mark.skipif(os.name == "nt", reason="Windows not supported")
async def test_read_ready_does_not_wait():
    """A short frame must be delivered without waiting for more data."""
    device, port = os.openpty()
    protocol = mock.Mock()
    comm = SerialTransport(
        asyncio.get_running_loop(),
        protocol,
        os.ttyname(port),
        None,
        None,
        None,
        None,
        None,
    )
    os.write(device, b"abcd")
    select.select([port], [], [], 1)
    start = time.monotonic()
    comm.intern_read_ready()
    elapsed = time.monotonic() - start
    comm.close()
    os.close(device)
    os.close(port)
    protocol.data_received.assert_called_once_with(b"abcd")
    assert elapsed < 0.5
