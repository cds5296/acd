import sqlite3
import struct
from contextlib import closing
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from acd.generated.dat import Dat
from acd.l5x.values import Layout, LayoutMember, attach_values
from acd.record.attribute_bounds import attribute_layout
from acd.record.comps import CompsRecord
from test_fixed_array_alias import declaration, frame


LOCAL = '__l0123456789abcdef'


def run_instance(mode, trailer, *, classification=0x10c, member_offset=4, duplicate=False,
                 overlap=False, other_scope=False, backlink=8, type_mismatch=False):
    fields = [LayoutMember('Setting', 'DINT', 0, None, (), False),
              LayoutMember(LOCAL, 'REAL', member_offset, None, (), True)]
    if overlap:
        fields.insert(1, LayoutMember('UserBit', 'BOOL', 0, 32, (), False))
    layout = Layout('Instruction', 8, fields)
    local = declaration(5, 4, LOCAL, [(2, b'')], dimension=0, cip_type=0xca, reference=0, displacement=0)
    struct.pack_into('<H', local, 10, 0x338)
    struct.pack_into('<HI', local, 90 + 256, 0xca, 4)
    local[90 + 526] = 0x10
    storage = bytearray(82)
    struct.pack_into('<HH', storage, 8, 36, 0x6a)
    struct.pack_into('<I', storage, 70, backlink)
    decl = declaration(8, 9, 'Call', [(2, b'')], dimension=0, cip_type=0x8100, reference=6, displacement=0)
    struct.pack_into('<I', decl, 42, 17)
    struct.pack_into('<I', storage, 50, 18 if type_mismatch else 17)
    for key, payload in [(1, bytes(286)), (100, bytes(16)), (101, struct.pack('<H', 0x8100))]:
        storage.extend(struct.pack('<II', key, len(payload)) + payload)
    storage.extend(struct.pack('<IIi', 102, 8, -13))
    struct.pack_into('<II', storage, 74, len(storage) - 74, 4)
    outer = frame(storage, 6, 7, 'Storage', trailer=trailer)
    dat = struct.pack('<6I', 0, 0, 23 + len(outer), 24, 0, 1) + outer
    tag = SimpleNamespace(name='Call', data_type=layout.name, tag_type='Base', dimensions=None,
                          _source_oid=8, _data_table_instance=6, _data_types_map={}, radix=None)
    controller = SimpleNamespace(tags=[tag], programs=[], data_types=[], aois=[SimpleNamespace(name=layout.name)])
    with attribute_layout(mode), closing(sqlite3.connect(':memory:')) as db:
        db.execute('CREATE TABLE comps(object_id,parent_id,comp_name,record_type,record)')
        rows = [(1, 0, 'Controller', 256, b''), (2, 1, 'RxUDIDefinitionCollection', 256, b''),
                (3, 2, layout.name, 256, b''), (4, 3, 'RxTagCollection', 256, b''),
                (7, 1, 'RxDataCollection', 256, b''), (8, 9, 'Call', 256, decl),
                (9, 1, 'RxTagCollection', 256, b''),
                (5, 99 if other_scope else 4, LOCAL, classification, local),
                (6, 7, 'Storage', 256, CompsRecord.parse(Dat.from_bytes(dat).records.record[0])[-1])]
        if duplicate:
            rows.append(rows[-2])
        db.executemany('INSERT INTO comps VALUES(?,?,?,?,?)', rows)
        attach_values(controller, db.cursor(), {'INSTRUCTION': layout}, [])
    return tag


@pytest.mark.parametrize('mode', ['compat', 'complete-counted'])
@pytest.mark.parametrize('trailer', [b'TAIL', struct.pack('<f', -1.5)])
def test_scalar_instance_reads_the_same_declared_slots_under_both_interpretations(mode, trailer):
    tag = run_instance(mode, trailer)
    root = ET.fromstring('<Tag>' + tag._value_xml + '</Tag>')
    assert root.findtext("Data[@Format='L5K']") == '[-13]'
    visible = root.findall("Data[@Format='Decorated']/Structure/DataValueMember")
    assert [(m.get('Name'), m.get('Value')) for m in visible] == [('Setting', '-13')]
    assert tag._value_problem is None


@pytest.mark.parametrize('variant', [
    {'classification': 0x104}, {'member_offset': 3}, {'duplicate': True},
    {'overlap': True}, {'other_scope': True}, {'backlink': 77}, {'type_mismatch': True},
])
def test_unverified_scratch_layout_keeps_the_incomplete_value_diagnostic(variant):
    tag = run_instance('compat', b'TAIL', **variant)
    assert 'Format="L5K"' not in tag._value_xml
    assert tag._value_problem
