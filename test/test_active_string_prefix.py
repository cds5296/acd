import struct
from xml.etree import ElementTree as ET

import pytest

from acd.l5x.values import Layout, LayoutMember, ValueEncoder, UnresolvedValue


def test_partial_string_never_supplies_unseen_l5k_bytes():
    encoder = ValueEncoder({'STRING': Layout('STRING', 12, [], 8)}, {})
    prefix = struct.pack('<i', 3) + b'abc!'
    xml = ET.fromstring(encoder.decorated_prefix('STRING', (), prefix))
    assert xml.attrib == {'Format': 'String', 'Length': '3'}
    assert xml.text == "'abc'"
    with pytest.raises(UnresolvedValue, match='truncated value'):
        encoder.decorated_prefix('STRING', (), struct.pack('<i', 5) + b'abcd')


def test_partial_string_array_requires_every_active_element():
    encoder = ValueEncoder({'TEXT': Layout('TEXT', 12, [], 8)}, {})
    prefix = struct.pack('<i', 8) + b'abcdefgh' + struct.pack('<i', 2) + b'ijXY'
    xml = ET.fromstring(encoder.decorated_prefix('TEXT', (2,), prefix))
    assert xml.attrib == {'Format': 'Decorated'}
    assert [e.get('Index') for e in xml.findall('.//Element')] == ['[0]', '[1]']
    assert [e.text for e in xml.findall(".//*[@Name='DATA']")] == ["'abcdefgh'", "'ij'"]
    with pytest.raises(UnresolvedValue):
        encoder.decorated_prefix('TEXT', (2,), prefix[:-1])

def test_visible_members_complete_without_the_hidden_final_word():
    fields = [LayoutMember('Visible', 'DINT', 0, None, (), False),
              LayoutMember('Hidden', 'DINT', 4, None, (), True)]
    encoder = ValueEncoder({'T': Layout('T', 8, fields)}, {})
    xml = ET.fromstring(encoder.decorated_prefix('T', (), struct.pack('<i', -7)))
    assert [(m.get('Name'), m.get('Value')) for m in xml.findall('.//DataValueMember')] == [('Visible', '-7')]
    fields.append(LayoutMember('Flag', 'BOOL', 4, 3, (), False))
    with pytest.raises(UnresolvedValue, match='truncated value'):
        encoder.decorated_prefix('T', (), bytes(4))
