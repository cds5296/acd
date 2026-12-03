import sqlite3
import struct

import pytest

from acd.l5x.module_profile import owned_profile, profile_records
from acd.record.attribute_bounds import attribute_layout


def record(instance, payload):
    buf = bytearray(82)
    struct.pack_into('<HHH', buf, 8, 36, 0x6a, instance)
    buf.extend(struct.pack('<II', 0x66, len(payload)) + payload)
    struct.pack_into('<II', buf, 74, len(buf) - 74, 1)
    return bytes(buf)


def profile(size):
    return (f'<in><Port Id="1" Type="PointIO"><Bus Max="64" Size="{size}"/></Port>'
            '<Port Id="2" Type="EN" Addr="192.0.2.7"/><CF>4</CF></in>'
            '<public><Vendor>Example</Vendor></public>').encode() + bytes(1)


def test_scope_and_instance_select_the_owned_profile_with_duplicate_addresses():
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE comps(object_id, parent_id, comp_name, record_type, record)')
    db.executemany('INSERT INTO comps VALUES(?,?,?,?,?)', [
        (2,1,'RxDataCollection',256,b''), (3,9,'RxDataCollection',256,b''),
        (4,2,'A',256,record(7,profile(18))), (5,3,'B',256,record(7,profile(2))),
        (6,2,'C',256,record(8,profile(6))), (7,2,'Deleted',512,record(7,profile(1)))])
    m = bytearray(946)
    struct.pack_into('<I', m, 36, 7)
    with attribute_layout('complete-counted'):
        src = owned_profile(profile_records(db.cursor(), 1), m)
        assert [(p.kind, p.address, p.size) for p in src.ports.values()] == [
            ('PointIO',None,'18'),('EN','192.0.2.7',None)]
        assert src.method == '4' and src.properties == '<Vendor>Example</Vendor>'
        assert owned_profile(profile_records(db.cursor(), 9), m).ports[1].size == '2'
        db.execute('INSERT INTO comps VALUES(8,2,"Duplicate",256,?)',(record(7,profile(17)),))
        with pytest.raises(ValueError, match='ambiguous'):
            owned_profile(profile_records(db.cursor(), 1), m)
    db.close()


@pytest.mark.parametrize('payload', [b'<in><Port', b'<in/><in/>',
    b'<in><Port Id="1" Type="EN"/><Port Id="1" Type="EN"/></in>',
    b'<in><Port Id="1" Type="ICP"><Bus Size="-1"/></Port></in>'])
def test_malformed_or_ambiguous_profile_is_rejected(payload):
    with attribute_layout('complete-counted'), pytest.raises(ValueError):
        owned_profile({0:record(0,payload)}, bytes(946))

def prefix_record(prefix, revision=36):
    raw = bytearray(82)
    struct.pack_into('<HHH', raw, 8, revision, 0x6a, 7)
    for key, size in [(1,{36:286, 38:288}[revision]),(100,16),(101,2)]:
        raw.extend(struct.pack('<II',key,size) + bytes(size))
    raw.extend(struct.pack('<II',102,len(prefix)+4) + prefix)
    struct.pack_into('<II',raw,74,len(raw)-74,4)
    return bytes(raw)


@pytest.mark.parametrize('revision', [36, 38])
def test_only_completed_children_survive_a_bounded_profile_prefix(revision):
    meta = bytearray(946)
    struct.pack_into('<I', meta, 36, 7)
    prefix = b'<in><Port Id="2" Type="EN" Addr="192.0.2.1" Ups="True"/></in><public><Vendor>ok</Vendor></pub'
    result = owned_profile({7:prefix_record(prefix, revision)},meta)
    assert result.bounded_prefix and result.properties == '<Vendor>ok</Vendor>'
    assert result.ports[2].address == '192.0.2.1'
    for bad in [b'<in><Port Id="2" Type="EN"</', b'<in><![CDATA[</', b'<in><!--</',
                b'<in><Port Id="1" Type="ICP"/></public']:
        with pytest.raises(ValueError):
            owned_profile({7:prefix_record(bad, revision)},meta)


def test_implicit_upstream_requires_a_unique_matching_parent_transport():
    from types import SimpleNamespace as Obj
    from acd.l5x.module_profile import ModuleProfile, Port, associate_ports
    def module(name,parent,ports):
        return Obj(name=name,parent_module=parent,parent_mod_port_id=2,
                   _physical_profile=ModuleProfile(ports,None,'',False))
    uplink = Port('EN','192.0.2.7',None,False,None)
    root = module('Root','Root',{2:Port('EN',None,False,False,None)})
    child = module('Device','Root',{1:uplink})
    ambiguous = module('Ambiguous','Root',{1:uplink,2:uplink})
    associate_ports([root,child,ambiguous])
    assert child._profile_directions == {1:True}
    assert not hasattr(ambiguous,'_profile_directions')
    assert 'unique parent transport' in ambiguous._profile_problem


def test_public_children_retain_source_markup_including_explicit_empty_pairs():
    children = '<CatNum></CatNum><Version Name="1.4"/><V><![CDATA[</public>]]></V>'
    meta = bytearray(946)
    struct.pack_into('<I', meta, 36, 7)
    prefix = ('<in/><public>' + children).encode()
    with attribute_layout('complete-counted'):
        assert owned_profile({7:record(7,prefix + b'</public>')},meta).properties == children
    assert owned_profile({7:prefix_record(prefix + b'</pub')},meta).properties == children


def test_scoped_downstream_children_prove_bus_presence_without_a_size():
    from types import SimpleNamespace as Obj
    from xml.etree.ElementTree import fromstring
    from acd.l5x.module_profile import ModuleProfile, Port, associate_ports, physical_xml
    def module(name, parent, parent_port, kind, direction):
        p = Port(kind, None, direction, False, None)
        return Obj(name=name, parent_module=parent, parent_mod_port_id=parent_port,
                   _physical_profile=ModuleProfile({1:p}, None, '', False))
    root = module('CPU','CPU',1,'5069',False)
    associate_ports([root])
    assert fromstring(physical_xml(root, [])).find('.//Bus') is None
    child = module('Card','CPU',1,'5069',None)
    associate_ports([root,child])
    assert fromstring(physical_xml(root, [])).find('.//Bus').attrib == {}
    assert root._bus_size_problem
