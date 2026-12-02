from contextlib import closing
import gzip
import struct
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from acd.l5x.completeness import IncompleteExportError
from acd.l5x.export_l5x import ExportL5x
from acd.zip.write_acd import build_acd_bytes
from test_fixed_array_alias import declaration, frame


def message_project(directory, connection_states=None, *, edit_attributes=None):
    source = Path(__file__).resolve().parents[1] / 'resources/ACDTestsWithAOI.ACD'
    with closing(ExportL5x(source, str(directory / 'db'))) as export:
        collections = dict(export._cur.execute(
            "SELECT c.comp_name,c.object_id FROM comps c JOIN comps r ON r.object_id=c.parent_id "
            "WHERE r.parent_id=0 AND r.record_type=256 "
            "AND c.comp_name IN ('RxTagCollection','RxMsgCollection')"))
        types = dict(export._cur.execute(
            "SELECT t.comp_name,t.object_id FROM comps t JOIN comps c ON t.parent_id=c.object_id "
            "WHERE c.comp_name='RxDataTypeCollection' AND t.comp_name IN ('DINT','MESSAGE','TIMER')"))
        member, = export._cur.execute(
            "SELECT m.object_id FROM comps m JOIN comps c ON c.object_id=m.parent_id "
            "WHERE c.comp_name='RxTypeMemberCollection' AND c.parent_id=? AND m.comp_name='ACC'",
            (types['TIMER'],)).fetchone()
        files, order, footer = dict(export._raw_files), export._file_order, export._footer_unknown

    tags, descriptors = collections['RxTagCollection'], collections['RxMsgCollection']
    target = 0xc0df0000
    identity, address = 0x17001100, 0x32002400
    packed = files['Comps.Dat']
    compressed = packed.startswith(b'\x1f\x8b')
    plain = gzip.decompress(packed) if compressed else packed
    dat = bytearray(plain[:struct.unpack_from('<I', plain, 8)[0] + 1])
    array = declaration(target, tags, 'Payload', [(2, b'')], dimension=5, cip_type=0x20c4,
                        reference=0, displacement=0)
    struct.pack_into('<I', array, 22, identity)
    struct.pack_into('<I', array, 42, types['DINT'])
    struct.pack_into('<I', array, 54, address)
    dat.extend(frame(array, target, tags, 'Payload'))

    older_oid = target + 300
    older = bytearray(array)
    struct.pack_into('<H', older, 8, 60)
    struct.pack_into('<I', older, 70, older_oid)
    dat.extend(frame(older, older_oid, tags, 'OlderArray'))
    timer_oid = target + 400
    timer = declaration(timer_oid, tags, 'Clock', [(2, b'')], dimension=0, cip_type=0x8fff,
                        reference=0, displacement=0)
    struct.pack_into('<I', timer, 22, identity + 32)
    struct.pack_into('<I', timer, 42, types['TIMER'])
    struct.pack_into('<I', timer, 54, address + 512)
    dat.extend(frame(timer, timer_oid, tags, 'Clock'))

    for i, name in enumerate(('Producer', 'Consumer', 'BadAddress', 'BadIdentity',
                              'OutsideArray', 'NoDescriptor', 'DanglingDescriptor', 'UnrelatedTrailer',
                              'Whole', 'Member', 'BadMemberOffset', 'OlderFull', 'OlderShort'), 1):
        oid, sid = target + i, target + 100 + i
        link = 0 if name == 'NoDescriptor' else sid
        tag = declaration(oid, tags, name, [(2, b'')], dimension=0, cip_type=0x8fff,
                          reference=link, displacement=0)
        struct.pack_into('<I', tag, 42, types['MESSAGE'])
        dat.extend(frame(tag, oid, tags, name))
        if name in ('NoDescriptor', 'DanglingDescriptor'):
            continue
        key = 0x70 if name == 'Consumer' else 0x65
        index = 5 if name == 'OutsideArray' else 3
        meta = bytearray(354)
        struct.pack_into('<HHIH', meta, 330, 14, 8, 41, 0)
        struct.pack_into('<H', meta, 144, 2)
        meta[146:148] = bytes([1, 4])
        struct.pack_into('<II', meta, 297 if key == 0x65 else 305,
                         address + 4 * index + (name == 'BadAddress'),
                         identity + (name == 'BadIdentity'))
        role = f'@{target:08X}@[{index}]\0'.encode('utf-16-le')
        if name in ('OlderFull', 'OlderShort'):
            role = (f'@{older_oid:08X}@[3]' + chr(0)).encode('utf-16-le')
        if name in ('Whole', 'Member', 'BadMemberOffset'):
            offset = {'Whole': 0, 'Member': 8, 'BadMemberOffset': 4}[name]
            struct.pack_into('<II', meta, 297, address + 512 + offset, identity + 32)
            selector = '' if name == 'Whole' else f'.@{member:08X}@'
            role = (f'@{timer_oid:08X}@' + selector + chr(0)).encode('utf-16-le')
        raw = bytearray(82)
        struct.pack_into('<HH', raw, 8, 7, 0x8d)
        attrs = [(1, meta), (0x65 if key == 0x70 else 0x70, bytes(2)), (key, role)]
        if connection_states and name in connection_states:
            flag, mode, cache, mode_last = connection_states[name]
            meta[1] = cache
            meta[143] = flag
            control = [(0x66, struct.pack('<H', 14)), (0x67, bytes(2)), (0x68, mode)]
            if mode_last:
                attrs = [(1, meta), (0x65, role), (0x70, bytes(2)), *control]
            else:
                attrs = [attrs[0], attrs[1], *control, attrs[2]]
        if edit_attributes is not None:
            edit_attributes(name, attrs)
        for code, value in attrs:
            raw.extend(struct.pack('<II', code, len(value)) + value)
        struct.pack_into('<II', raw, 74, len(raw) - 78, len(attrs))
        if name == 'UnrelatedTrailer':
            # Even syntactically useful trailer bytes cannot replace a missing index.
            raw[-6:-4] = 'X'.encode('utf-16-le')
            dat.extend(frame(raw[:-4], sid, descriptors, 'Settings', trailer=role[-4:]))
        elif name == 'OlderFull':
            struct.pack_into('<I', raw, 74, len(raw) - 74)
            dat.extend(frame(raw, sid, descriptors, 'Settings', trailer=b'JUNK'))
        else:
            dat.extend(frame(raw, sid, descriptors, 'Settings', excluded=4))
    struct.pack_into('<I', dat, 8, len(dat) - 1)
    files['Comps.Dat'] = gzip.compress(dat) if compressed else bytes(dat)
    acd = directory / 'messages.ACD'
    acd.write_bytes(build_acd_bytes(files, order, footer))
    return acd


@pytest.mark.parametrize('mode', [None, 'complete-counted'])
def test_message_configuration_through_export(tmp_path, mode):
    acd = message_project(tmp_path)
    opts = {'rx_attribute_layout': mode} if mode else {}
    output = tmp_path / 'preview.L5X'
    result = ConvertAcdToL5x(acd, output, **opts).extract()
    controller = ET.parse(output).find('./Controller')
    tags = {tag.get('Name'): tag for tag in controller.findall('Tags/Tag')}
    reasons = {issue['owner']: issue['reason'] for issue in result.diagnostics if issue['code'] == 'tag-value'}

    def reason(name):
        return reasons[controller.get('Name') + '/' + name]

    for name, field, absent in [('Producer', 'LocalElement', 'DestinationTag'),
                                ('Consumer', 'DestinationTag', 'LocalElement')]:
        node = tags[name].find("Data[@Format='Message']/MessageParameters")
        assert node.attrib == {'RequestedLength': '0', 'ServiceCode': '16#000e',
                               'ObjectType': '16#0008', 'TargetObject': '41',
                               'AttributeNumber': '16#0000', 'ConnectionPath': '1, 4',
                               field: 'Payload[3]'}
        assert absent not in node.attrib and 'ConnectedFlag' in reason(name)

    for name in ('NoDescriptor', 'DanglingDescriptor'):
        assert tags[name].find('Data') is None
    assert 'No MESSAGE configuration descriptor referenced' in reason('NoDescriptor')
    assert 'Missing or ambiguous scoped' in reason('DanglingDescriptor')
    assert tags['UnrelatedTrailer'].find('.//MessageParameters').get('LocalElement') is None
    assert 'LocalElement:' in reason('UnrelatedTrailer')
    for name in ('BadAddress', 'BadIdentity', 'OutsideArray'):
        assert tags[name].find('.//MessageParameters').get('LocalElement') is None
        assert 'buffer address' in reason(name)
    assert tags['OlderFull'].find('.//MessageParameters').get('LocalElement') == 'OlderArray[3]'
    if mode is None:
        assert tags['OlderShort'].find('.//MessageParameters').get('LocalElement') is None
        assert 'Unverified MESSAGE buffer declaration layout' in reason('OlderShort')
    else:
        assert tags['OlderShort'].find('.//MessageParameters').get('LocalElement') == 'OlderArray[3]'
    assert tags['Whole'].find('.//MessageParameters').get('LocalElement') == 'Clock'
    assert tags['Member'].find('.//MessageParameters').get('LocalElement') == 'Clock.ACC'
    assert tags['BadMemberOffset'].find('.//MessageParameters').get('LocalElement') is None
    assert 'member conflicts' in reason('BadMemberOffset')
    assert not result.complete
    strict = tmp_path / 'strict.L5X'
    with pytest.raises(IncompleteExportError):
        ConvertAcdToL5x(acd, strict, allow_incomplete=False, **opts).extract()
    assert not strict.exists()
