"""Test SimData."""

import pytest

from pymodbus.simulator import DataType, SimData


class TestSimData:
    """Test simulator data config."""

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"address": 0},
            {"address": 65535},
            {"address": 65535, "count": 1},
            {"address": 0, "count": 65536},
            {"address": 1, "count": 65535},
            {"address": 1, "count": 10, "datatype": DataType.REGISTERS},
            {"address": 3, "count": 10, "readonly": True},
            {"address": 4, "datatype": DataType.INT16, "values": 17},
            {"address": 5, "datatype": DataType.INT16, "values": [17, 18]},
            {"address": 6, "count": 10, "datatype": DataType.INT16, "values": [17, 18]},
            {"address": 7, "datatype": DataType.STRING, "values": "test"},
            {"address": 8, "count": 10, "datatype": DataType.STRING, "values": "test"},
            {
                "address": 8,
                "count": 10,
                "datatype": DataType.STRING,
                "values": "test",
                "string_encoding": "utf-8",
            },
            {"address": 0, "datatype": DataType.REGISTERS, "values": 17, "count": 5},
            {"address": 65535, "datatype": DataType.REGISTERS, "values": 1},
            {"address": 65535, "datatype": DataType.INT16, "values": 1},
            {"address": 65535, "datatype": DataType.UINT16, "values": 1},
            {"address": 65534, "datatype": DataType.INT32, "values": 1},
            {"address": 65534, "datatype": DataType.UINT32, "values": 1},
            {"address": 65534, "datatype": DataType.FLOAT32, "values": 1.0},
            {"address": 65532, "datatype": DataType.INT64, "values": 1},
            {"address": 65532, "datatype": DataType.UINT64, "values": 1},
            {"address": 65532, "datatype": DataType.FLOAT64, "values": 1.0},
            {"address": 65534, "datatype": DataType.BITS, "values": [1, 2]},
            {"address": 65534, "datatype": DataType.STRING, "values": "ABCD"},
            {"address": 3, "datatype": DataType.INT16, "values": 17, "readonly": True},
            {"address": 0, "count": 2 ^ 16 - 1},
            {"address": 4, "datatype": DataType.BITS, "values": True},
            {"address": 4, "datatype": DataType.BITS, "values": [True, True]},
            {"address": 4, "datatype": DataType.INVALID, "values": [True, True]},
            {"address": 4, "datatype": DataType.INVALID},
            {"address": 4, "datatype": DataType.BITS, "values": True, "invalid": True},
            {"address": 4, "datatype": DataType.BITS, "invalid": True},
            {"address": 4, "datatype": DataType.INT16, "values": 1, "invalid": True},
            {"address": 4, "datatype": DataType.INT16, "invalid": True},
            {"address": 4, "datatype": DataType.FLOAT64, "values": 1.0, "invalid": True},
            {"address": 4, "datatype": DataType.FLOAT64, "invalid": True},
            {"address": 4, "datatype": DataType.STRING, "invalid": True},
        ],
    )
    def test_simdata_instanciate(self, kwargs):
        """Test that simdata can be objects."""
        SimData(**kwargs)

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"address": "not ok"},
            {"address": 1.0},
            {"address": -1},
            {"address": 65536},
            {"address": 1, "count": "not ok"},
            {"address": 1, "count": 1.0},
            {"address": 1, "count": -1},
            {"address": 1, "count": 70000},
            {"address": 1, "count": 0},
            {"address": 1, "datatype": "not ok"},
            {"address": 1, "datatype": 11},
            {
                "address": 8,
                "count": 10,
                "datatype": DataType.STRING,
                "values": "test",
                "string_encoding": "not ok",
            },
            {"address": 1, "datatype": DataType.BITS, "values": [123, True]},
            {"address": 1, "datatype": DataType.BITS, "values": [True, 123]},
            {"address": 1, "datatype": DataType.BITS, "values": ["not ok", True]},
            {"address": 1, "datatype": DataType.BITS, "values": [True, "not ok"]},
        ],
    )
    def test_simdata_not_ok(self, kwargs):
        """Test that simdata can be objects."""
        with pytest.raises(TypeError):
            SimData(**kwargs)

    @pytest.mark.parametrize(
        ("value", "value_type"),
        [
            ("ok str", DataType.STRING),
            (["ok str", "ok2"], DataType.STRING),
            (1.0, DataType.FLOAT32),
            ([1.0, 2.0], DataType.FLOAT32),
            (1, DataType.INT32),
            ([1, 2], DataType.INT32),
            (11, DataType.REGISTERS),
            ([11, 12], DataType.REGISTERS),
            (True, DataType.BITS),
            ([True, False], DataType.BITS),
        ],
    )
    def test_simdata_value_ok(self, value, value_type):
        """Test simdata value."""
        SimData(0, values=value, datatype=value_type)

    @pytest.mark.parametrize(
        ("value", "value_type"),
        [
            (1, DataType.STRING),
            ("", DataType.STRING),
            (1, DataType.FLOAT32),
            ([], DataType.INT16),
            ([1.0, 2], DataType.FLOAT32),
            (1.0, DataType.INT32),
            ([1, 2.0], DataType.INT32),
            ("not ok", DataType.REGISTERS),
            (1.0, DataType.REGISTERS),
            ([11, 12.0], DataType.REGISTERS),
            (1.0, DataType.BITS),
            ([True, 1.0], DataType.BITS),
            ([True, 1], DataType.BITS),
            ([1, True], DataType.BITS),
        ],
    )
    def test_simdata_value_not_ok(self, value, value_type):
        """Test simdata value."""
        with pytest.raises(TypeError):
            SimData(0, values=value, datatype=value_type)

    @pytest.mark.parametrize(
        ("value", "value_type"),
        [
            (-32769, DataType.INT16),
            (32768, DataType.INT16),
            (-1, DataType.UINT16),
            (65536, DataType.UINT16),
            (-1, DataType.REGISTERS),
            (2**31, DataType.INT32),
            (-1, DataType.UINT32),
            (2**63, DataType.INT64),
            (-1, DataType.UINT64),
            ([1, -1], DataType.UINT16),
            ([0, 65536], DataType.BITS),
            (1e300, DataType.FLOAT32),
            ([1.0, -1e300], DataType.FLOAT32),
        ],
    )
    def test_simdata_value_out_of_range(self, value, value_type):
        """Test simdata value outside the range of the datatype."""
        with pytest.raises(TypeError):
            SimData(0, values=value, datatype=value_type)
