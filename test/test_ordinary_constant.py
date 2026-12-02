import struct
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from acd.l5x.ordinary_constant import ordinary_constant


@pytest.mark.parametrize('layout', [None, 'complete-counted'])
def test_ordinary_constant_matches_studio(tmp_path, layout):
    fixture = Path(__file__).resolve().parents[1] / 'resources/ACDTestsWithAOI'
    output = tmp_path / 'constants.L5X'
    kwargs = {'rx_attribute_layout': layout} if layout else {}
    ConvertAcdToL5x(fixture.with_suffix('.ACD'), output, **kwargs).extract()
    native = ET.parse(fixture.with_suffix('.L5X'))
    actual = ET.parse(output)
    extra = "Controller/Programs/Program/Tags/Tag[@Name='__INTERNAL_MainProgramOutputParameter']"
    assert native.find(extra) is None
    backing = actual.find(extra)
    assert backing is None or backing.get('Constant') is None
    for scope, tag, expected in [('Controller', 'Constant', 'true'), ('Controller', 'DINT', 'false'),
                                 ('Controller/Programs/Program', 'MainProgramLocalTag', 'false')]:
        path = f"{scope}/Tags/Tag[@Name='{tag}']"
        assert native.find(path).get('Constant') == actual.find(path).get('Constant') == expected


def test_unsupported_declarations_and_invalid_flag():
    value = bytearray(590)
    value[543] = 2
    attrs = [SimpleNamespace(attribute_id=k, value=v, len_value=len(v))
             for k, v in [(1, value), (0x82, bytes(4))]]
    record = SimpleNamespace(cip_type=0x68, record_format_version=63, count_record=3,
                             extended_records=attrs)
    raw = bytes(82 + 16 + 594) + struct.pack('<II', 0x66, 4)
    assert ordinary_constant(record, raw, 264, 'DINT') is None
    assert ordinary_constant(record, raw, 256, 'MESSAGE') is None
    assert ordinary_constant(record, raw[:-1], 256, 'DINT') is None
    with pytest.raises(ValueError, match='Unknown Constant'):
        ordinary_constant(record, raw, 257, 'DINT')
