from types import SimpleNamespace
import struct
from xml.etree import ElementTree as ET
import pytest
from acd.l5x.aoi_defaults import member_default
from acd.l5x.values import Layout, LayoutMember, ValueEncoder


def test_aoi_default_reads_member_bits_and_bounded_storage():
    layout = Layout('Unit', 8, [LayoutMember('Run','BOOL',0,11,(),False),
                                 LayoutMember('Count','DINT',4,None,(),False)])
    encoder = ValueEncoder({}, {})
    raw = struct.pack('<Ii',2048,-91)
    def render(name, typ, data):
        decl = SimpleNamespace(name=name,data_type=typ,dimensions=None,radix='Decimal')
        return ET.fromstring('<LocalTag>' + member_default(encoder,layout,data,decl) + '</LocalTag>')
    assert render('Run','BOOL',raw).findtext('DefaultData') == '1'
    assert render('Count','DINT',raw).find('DefaultData/DataValue').get('Value') == '-91'
    with pytest.raises(ValueError, match='sized'):
        render('Count','DINT',raw[:-1])
    with pytest.raises(ValueError, match='differs'):
        render('Count','INT',raw)


def test_bundled_studio_aoi_default_values_through_normal_converter(tmp_path):
    from pathlib import Path
    from acd.api import ConvertAcdToL5x
    stem = Path(__file__).resolve().parents[1] / 'resources' / 'ACDTestsWithAOI'
    output = tmp_path / 'preview.L5X'
    ConvertAcdToL5x(stem.with_suffix('.ACD'), output, rx_attribute_layout='complete-counted').extract()
    def defaults(path):
        root = ET.parse(path)
        return {(a.get('Name'), t.tag, t.get('Name'), v.get('Format')):
                ((v.text or '').strip(), [tuple(sorted(x.attrib.items())) for x in v])
                for a in root.findall('.//AddOnInstructionDefinition')
                for t in a.findall('Parameters/Parameter') + a.findall('LocalTags/LocalTag')
                for v in t.findall('DefaultData')}
    expected = defaults(stem.with_suffix('.L5X'))
    assert len(expected) == 2
    assert defaults(output) == expected


def test_padded_instance_requires_separate_member_extent_and_bounded_frame():
    from acd.l5x.aoi_template_extent import value_in_frame
    payload = bytearray(82)
    struct.pack_into('<HH', payload, 8, 38, 0x6a)
    value = b'1234WXYZ'
    for key, data in [(1,bytes(288)),(0x64,bytes(16)),(0x65,bytes(2)),(0x66,value)]:
        payload.extend(struct.pack('<II',key,len(data)) + data)
    struct.pack_into('<II',payload,74,len(payload)-78,4)
    body = bytearray(148) + payload
    struct.pack_into('<I',body,0,len(body)-4)
    stored = bytes(payload[:-4])
    frame = bytes(body) + bytes([255])*14
    assert value_in_frame(frame,stored,8) == value
    assert value_in_frame(frame,stored,4) is None
    assert value_in_frame(frame,stored[:-1]+b'!',8) is None
    assert value_in_frame(frame[:-1]+b'!',stored,8) is None
    assert value_in_frame(frame[:-17],stored,8) is None


@pytest.mark.parametrize('value', [0, 1])
def test_binary_bool_default_keeps_one_logical_digit(value):
    encoder = ValueEncoder({}, {})
    xml = encoder.encode('BOOL', bytes([value]), radix='Binary', default_data=True)
    doc = ET.fromstring('<LocalTag>' + xml + '</LocalTag>')
    assert doc.findtext('DefaultData') == str(value)
    assert doc.find('DefaultData/DataValue').attrib == dict(DataType='BOOL',Radix='Binary',Value=str(value))

def test_only_wholly_bounded_template_members_get_default_data():
    from acd.l5x.aoi_defaults import DefaultPrefix
    encoder = ValueEncoder({}, {})
    layout = Layout('Unit', 8, [LayoutMember('A','DINT',0,None,(),False),
                                LayoutMember('B','DINT',4,None,(),False)])
    prefix = DefaultPrefix(struct.pack('<i', 1234), 8)
    decl = SimpleNamespace(name='A', data_type='DINT', dimensions=None, radix='Decimal')
    assert 'Value="1234"' in member_default(encoder, layout, prefix, decl)
    decl.name = 'B'
    with pytest.raises(ValueError, match='exceeds'):
        member_default(encoder, layout, prefix, decl)


def test_protected_declarations_receive_no_defaults():
    import sqlite3
    from types import SimpleNamespace
    from acd.l5x.aoi_defaults import attach_defaults

    aoi = SimpleNamespace(name="ProtectedExample", parameters=None, local_tags=None)
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE comps(object_id, parent_id, record_type)")
        attach_defaults(SimpleNamespace(aois=[aoi]), db.cursor(), None, None)
    finally:
        db.close()
    assert aoi.parameters is None and aoi.local_tags is None
