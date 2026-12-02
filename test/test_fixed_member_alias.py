import gzip
import struct
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from acd.zip.write_acd import build_acd_bytes
from acd.l5x.export_l5x import ExportL5x


SOURCE = Path(__file__).resolve().parents[1] / 'resources/ACDTestsWithAOI.ACD'


@pytest.mark.parametrize('layout', [None, 'complete-counted'])
def test_bounded_scalar_member_alias_matches_studio(tmp_path, layout):
    out = tmp_path / 'output.L5X'
    kwargs = {'rx_attribute_layout': layout} if layout else {}
    ConvertAcdToL5x(SOURCE, out, **kwargs).extract()
    selector = "./Controller/Tags/Tag[@Name='AliasTag5000String32']"
    expected = ET.parse(SOURCE.with_suffix('.L5X')).find(selector)
    assert expected.get('AliasFor') == 'a5000_String32.LEN'
    assert ET.parse(out).find(selector).attrib == expected.attrib


@pytest.mark.parametrize('layout', [None, 'complete-counted'])
def test_member_must_belong_to_the_referenced_type(tmp_path, layout):
    export = ExportL5x(SOURCE, str(tmp_path / 'data'))
    try:
        cur = export._cur
        raw, = cur.execute("SELECT record FROM comps WHERE comp_name=?",
                               ('AliasTag5000String32',)).fetchone()
        # The final hex digit is already present in the compatibility slice.
        member = int(raw[-16:].decode('utf-16-le'), 16)
        parent, name = cur.execute(
            'SELECT parent_id, comp_name FROM comps WHERE object_id=?', (member,)).fetchone()
        foreign, = cur.execute(
            "SELECT object_id FROM comps WHERE comp_name='RxTypeMemberCollection' "
            "AND object_id != ? AND record_type=0 LIMIT 1", (parent,)).fetchone()
        files = dict(export._raw_files)
        order, footer = export._file_order, export._footer_unknown
    finally:
        export.close()

    packed = files['Comps.Dat']
    compressed = packed.startswith(b'\x1f\x8b')
    dat = bytearray(gzip.decompress(packed) if compressed else packed)
    header = struct.pack('<II', member, parent) + (name + '\0').encode('utf-16-le')
    assert dat.count(header) == 1
    struct.pack_into('<I', dat, dat.index(header) + 4, foreign)
    files['Comps.Dat'] = gzip.compress(dat) if compressed else bytes(dat)
    archive = tmp_path / 'foreign-member.ACD'
    archive.write_bytes(build_acd_bytes(files, order, footer))
    out = tmp_path / 'preview.L5X'
    kwargs = {'rx_attribute_layout': layout} if layout else {}
    result = ConvertAcdToL5x(archive, out, **kwargs).extract()
    alias = ET.parse(out).find("./Controller/Tags/Tag[@Name='AliasTag5000String32']")
    assert alias.get('TagType') == 'Alias' and alias.get('AliasFor') is None
    assert any(d['code'] == 'alias-target' and d['owner'].endswith('/AliasTag5000String32')
               and 'not owned' in d['reason'] for d in result.diagnostics)
