import sqlite3
import struct
from types import SimpleNamespace as N

import pytest

from acd.l5x.rack_annotations import rack_instance, route_rack_tags


def make_record(instance, owner):
    record = bytearray(82)
    struct.pack_into('<HHH', record, 8, 63, 0x6b, instance)
    # Full owner is in the conservative slice. No member string is required
    # for the module's independently identified annotation carrier.
    for key, value in [(1, bytes(590)), (0x66, struct.pack('<I', owner)), (0x65, bytes(12))]:
        record += struct.pack('<II', key, len(value)) + value
    struct.pack_into('<II', record, 74, len(record)-74, 3)
    return bytes(record)


@pytest.mark.parametrize('variant', ['valid', 'other controller', 'wrong owner', 'duplicate role', 'reused'])
def test_reciprocal_annotation_instance_is_scoped_and_exclusively_owned(variant):
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE comps(object_id,parent_id,comp_name,record_type,record)')
    scope = 8 if variant == 'other controller' else 1
    db.executemany('INSERT INTO comps VALUES(?,?,?,?,?)', [(2,1,'RxMapDeviceCollection',256,b''),
        (3,2,'Child',256,b''),(4,scope,'RxTagCollection',256,b''),
        (5,4,'Internal',1280,make_record(12,9 if variant == 'wrong owner' else 3))])
    seq = ('12','12') if variant == 'duplicate role' else ('12',)
    m = N(name='Child',_record_oid=3,_physical_profile=N(rack_roles=[('InAliasTag',seq)]))
    tag = N(_source_oid=5,_l5x_exclude=True)
    if variant == 'reused':
        m._io_tags = {5:tag}
    selected = route_rack_tags(N(modules=[m],_internal_tags=[tag]),db.cursor())
    assert selected == ([tag] if variant == 'valid' else [])
    assert list(m._rack_tags) == (['InAliasTag'] if variant == 'valid' else [])
    assert bool(m._rack_issues) == (variant != 'valid')
    db.close()


@pytest.mark.parametrize('nodes', [(), ('65536',), ('-1',), ('1','2'), (None,)])
def test_unverified_profile_reference_is_rejected(nodes):
    with pytest.raises(ValueError):
        rack_instance(nodes)
