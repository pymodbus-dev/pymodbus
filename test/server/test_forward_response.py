"""A server that forwards the response of another device (gateway).

The app reads the device identification with a client, and its server returns
the received response with trace_pdu. Only the public API is used.
"""

from pymodbus.client import AsyncModbusTcpClient
from pymodbus.pdu import ModbusPdu
from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice


HOST = "127.0.0.1"
DEVICE_PORT = 5077
GATEWAY_PORT = 5078


async def test_forward_device_information():
    """The forwarded response has the number of objects the device sent."""
    context = SimDevice(1, SimData(0, datatype=DataType.REGISTERS, values=[17]))
    upstream = AsyncModbusTcpClient(HOST, port=DEVICE_PORT)
    client = AsyncModbusTcpClient(HOST, port=GATEWAY_PORT, timeout=1, retries=0)
    received: list[ModbusPdu] = []

    def forward(sending: bool, pdu: ModbusPdu) -> ModbusPdu:
        """Replace the response of the gateway with the one from the device."""
        if not sending:
            return pdu
        received[0].transaction_id = pdu.transaction_id
        return received[0]

    device = ModbusTcpServer(context, address=(HOST, DEVICE_PORT))
    gateway = ModbusTcpServer(context, address=(HOST, GATEWAY_PORT), trace_pdu=forward)
    await device.serve_forever(background=True)
    await gateway.serve_forever(background=True)
    try:
        assert await upstream.connect()
        received.append(await upstream.read_device_information(device_id=1))
        assert len(received[0].information) == 3

        assert await client.connect()
        response = await client.read_device_information(device_id=1)
        assert not response.isError()
        assert response.information == received[0].information
    finally:
        client.close()
        upstream.close()
        await gateway.shutdown()
        await device.shutdown()
