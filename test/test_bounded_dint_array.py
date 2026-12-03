import gzip
import struct
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from acd.l5x.export_l5x import ExportL5x
from acd.zip.write_acd import build_acd_bytes
from test_fixed_array_alias import declaration, frame


def array_project(directory, last, missing, trailer, *, scalar=False, owner=True, radix=0):
    source = Path(__file__).resolve().parents[1] / 'resources/ACDTestsWithAOI.ACD'
    export = ExportL5x(source, str(directory / 'database'))
    try:
        collections = dict(export._cur.execute(
            "SELECT c.comp_name,c.object_id FROM comps c JOIN comps r ON r.object_id=c.parent_id "
            "WHERE r.parent_id=0 AND r.record_type=256 AND c.comp_name IN ('RxTagCollection','RxDataCollection')"))
        dint, = export._cur.execute(
            "SELECT t.object_id FROM comps t JOIN comps c ON t.parent_id=c.object_id "
            "WHERE t.comp_name='DINT' AND c.comp_name='RxDataTypeCollection'").fetchone()
        files, order, footer = dict(export._raw_files), export._file_order, export._footer_unknown
    finally:
        export._db.close()
    tag, instance = 0xc0de0011, 0xc0de0012
    tags, storage = collections['RxTagCollection'], collections['RxDataCollection']
    decl = declaration(tag, tags, 'SampleArray', [(2, b'')], dimension=0 if scalar else 3,
                       cip_type=0xc4 if scalar else 0x20c4, reference=instance, displacement=0)
    struct.pack_into('<I', decl, 42, dint)
    struct.pack_into('<H', decl, 46, radix)
    data = bytearray(82)
    struct.pack_into('<I', data, 0, storage)
    struct.pack_into('<HH', data, 8, 36, 0x6a)
    struct.pack_into('<I', data, 70, tag if owner else tag + 1)
    shape = bytes(16) if scalar else struct.pack('<4I', 3, 0, 0, 1)
    word = struct.pack('<i', last) if scalar else struct.pack('<3i', -11, 77, last)
    for key, payload in [(1, bytes(286)), (0x64, shape),
                         (0x65, struct.pack('<H', 0xc4 if scalar else 0x20c4)), (0x66, word)]:
        data.extend(struct.pack('<II', key, len(payload)) + payload)
    if radix:
        # Keep the value fully inside both bounded input profiles.
        data.extend(struct.pack('<II4x', 0x200, 4))
    if missing:
        del data[-missing:]
    struct.pack_into('<II', data, 74, len(data) - 74, 5 if radix else 4)
    compressed = files['Comps.Dat'].startswith(b'\x1f\x8b')
    raw = gzip.decompress(files['Comps.Dat']) if compressed else files['Comps.Dat']
    dat = bytearray(raw[:struct.unpack_from('<I', raw, 8)[0] + 1])
    dat.extend(frame(decl, tag, tags, 'SampleArray'))
    dat.extend(frame(data, instance, storage, 'SampleStorage', trailer=trailer))
    struct.pack_into('<I', dat, 8, len(dat) - 1)
    files['Comps.Dat'] = gzip.compress(dat) if compressed else dat
    archive = directory / 'input.ACD'
    archive.write_bytes(build_acd_bytes(files, order, footer))
    return archive


@pytest.mark.parametrize('last,missing,trailer,mode,expected', [
    (0, 0, b'', None, 0),
    (-23, 0, b'TAIL', None, -23),
    (-23, 4, b'', None, None),
    (-23, 4, b'TAIL', None, None),
    (-23, 4, struct.pack('<i', -23), 'complete-counted', -23),
])
def test_terminal_dint_array_in_normal_export(tmp_path, last, missing, trailer, mode, expected):
    acd = array_project(tmp_path, last, missing, trailer)
    output = tmp_path / 'preview.L5X'
    options = {'rx_attribute_layout': mode} if mode else {}
    result = ConvertAcdToL5x(acd, output, **options).extract()
    controller = ET.parse(output).getroot().find('Controller')
    tag = controller.find("Tags/Tag[@Name='SampleArray']")
    assert tag is not None and tag.get('DataType') == 'DINT' and tag.get('Dimensions') == '3'
    diagnostics = [d for d in result.diagnostics
                   if d['code'] == 'tag-value' and d['owner'] == controller.get('Name') + '/SampleArray']
    if expected is None:
        assert tag.findall('Data') == []
        assert [d['reason'] for d in diagnostics] == ['DINT array requires 12 bytes; 8 within the Rx value boundary']
    else:
        assert not diagnostics
        assert tag.findtext("Data[@Format='L5K']").strip() == f'[-11,77,{expected}]'
        elements = tag.findall("Data[@Format='Decorated']/Array/Element")
        assert [(e.get('Index'), e.get('Value')) for e in elements] == [
            ('[0]', '-11'), ('[1]', '77'), ('[2]', str(expected))]
