from pathlib import Path
from xml.etree import ElementTree as ET
import pytest
from acd.api import ConvertAcdToL5x
from acd.l5x.fbd_operands import operand


def test_counted_fbd_literal_keeps_its_spelling_and_rejects_truncation():
    record = bytes(96) + bytes.fromhex('ff fe ff 02') + '.5'.encode('utf-16-le')
    assert operand(None,1,1,record) == '.5'
    with pytest.raises(ValueError,match='counted'):
        operand(None,1,1,record[:-2])


def test_bundled_fbd_reference_operands_match_by_sheet_and_position(tmp_path):
    stem = Path(__file__).resolve().parents[1] / 'resources' / 'ACDTestsWithAOI'
    out = tmp_path / 'preview.L5X'
    result = ConvertAcdToL5x(stem.with_suffix('.ACD'),out,rx_attribute_layout='complete-counted').extract()
    expected = {(int(s.get('Number')),t.tag,int(t.get('X')),int(t.get('Y'))):t.get('Operand')
                for s in ET.parse(stem.with_suffix('.L5X')).findall('.//FBDContent/Sheet')
                for t in s if t.tag in ('IRef','ORef')}
    actual = {(int(s.get('Number')),t.tag,int(t.get('X')),int(t.get('Y'))):t.get('Operand')
              for s in ET.parse(out).findall('.//FBDContent/Sheet')
              for t in s if t.tag in ('IRef','ORef')}
    assert not result.complete
    assert len(expected) == 6 and actual == expected


def test_module_address_requires_the_typed_target_in_the_same_controller():
    import sqlite3
    import struct
    from acd.l5x.fbd_operands import qualified_tag
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE comps(object_id, parent_id, comp_name, record, record_type)')
    tag, mod = bytearray(12),bytearray(12)
    struct.pack_into('<HH',tag,8,63,107)
    struct.pack_into('<HH',mod,8,166,105)
    db.executemany('INSERT INTO comps VALUES(?,?,?,?,?)',[
        (3,2,'Adapter',mod,256),(2,1,'RxMapDeviceCollection',b'',0)])
    assert qualified_tag(db,'&00000003:4:O',tag,1) == 'Adapter:4:O'
    with pytest.raises(ValueError,match='scope'):
        qualified_tag(db,'&00000003:4:O',tag,99)
    assert qualified_tag(db,'MyTag',tag,1) == 'MyTag'
    db.close()
