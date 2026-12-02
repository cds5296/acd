from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from acd.generated.dat import Dat
from acd.record.comps import CompsRecord
from acd.record.rx import RxGeneric
from acd.zip.unzip import Unzip
from test_message_buffer_addresses import message_project


@pytest.mark.parametrize('layout', [None, 'complete-counted'])
def test_export_message_connection_states(tmp_path, layout):
    acd = message_project(tmp_path, {
        'Producer': (2, b'\x02', 2, False),
        'Consumer': (1, b'\x00', 2, False),
        'Whole': (1, b'\x02', 2, False),
        'Member': (2, b'\x00', 2, False),
        'BadMemberOffset': (3, b'\x02', 2, False),
        'BadAddress': (1, b'\x00\x00', 2, False),
        'OlderShort': (1, bytes(1), 0, False),
        'BadIdentity': (1, bytes(1), 3, False),
        'OutsideArray': (2, b'\x02', 2, True),
    })
    out = tmp_path / 'preview.L5X'
    options = {'rx_attribute_layout': layout} if layout else {}
    result = ConvertAcdToL5x(acd, out, **options).extract()
    controller = ET.parse(out).find('Controller')
    diagnostics = {d['owner']: d['reason'] for d in result.diagnostics if d['code'] == 'tag-value'}
    assert not result.complete
    for name, flag in [('Producer', '2'), ('Consumer', '1'),
                       ('OlderShort', '1'), ('BadIdentity', '1'), ('Whole', None), ('Member', None),
                       ('BadMemberOffset', None),
                       ('BadAddress', None), ('OutsideArray', '2' if layout else None)]:
        params = controller.find(f"Tags/Tag[@Name='{name}']/Data[@Format='Message']/MessageParameters")
        assert params is not None
        assert params.get('ConnectedFlag') == flag
        expected_cache = {'Consumer': 'TRUE', 'OlderShort': 'FALSE'}.get(name)
        assert params.get('CacheConnections') == expected_cache
        reason = diagnostics[controller.get('Name') + '/' + name]
        assert 'Partial MESSAGE' in reason
        assert ('ConnectedFlag' in reason) == (flag is None)
        assert ('CacheConnections' in reason) == (name == 'BadIdentity')


def test_hidden_mode_byte_cannot_confirm_connection(tmp_path):
    views = []
    for index, mode in enumerate((bytes([2]), bytes([0]))):
        directory = tmp_path / str(index)
        directory.mkdir()
        acd = message_project(directory, {'Producer': (2, mode, 2, True)})
        Unzip(acd).write_files(directory / 'extracted')
        dat = Dat.from_bytes((directory / 'extracted/Comps.Dat').read_bytes())
        records = {}
        for frame in dat.records.record:
            if frame.identifier == 0xfafa:
                entry = CompsRecord.parse(frame)
                if entry:
                    records[entry[0]] = (entry, frame)
        producer, = [entry for entry, _ in records.values() if entry[2] == 'Producer']
        descriptor_id = RxGeneric.from_bytes(producer[-1]).main_record.data_table_instance
        _, descriptor = records[descriptor_id]
        views.append((bytes(descriptor.record.record_buffer), CompsRecord.parse(descriptor)[-1]))
        for layout in (None, 'complete-counted'):
            out = directory / f'{layout}.L5X'
            opts = {'rx_attribute_layout': layout} if layout else {}
            result = ConvertAcdToL5x(acd, out, **opts).extract()
            node = ET.parse(out).find("./Controller/Tags/Tag[@Name='Producer']/Data/MessageParameters")
            assert node is not None
            expected = '2' if layout and index == 0 else None
            assert node.get('ConnectedFlag') == expected
            assert 'CacheConnections' not in node.attrib
            reason, = [d['reason'] for d in result.diagnostics
                       if d['code'] == 'tag-value' and d['owner'].endswith('/Producer')]
            assert ('ConnectedFlag' in reason) == (expected is None)
    (first, visible), (second, other_visible) = views
    assert visible == other_visible
    assert first[:-1] == second[:-1] and (first[-1], second[-1]) == (2, 0)
