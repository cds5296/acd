import struct
from xml.etree import ElementTree as ET

import pytest

from acd.api import ConvertAcdToL5x
from acd.l5x.module_descriptor import ModuleDescriptorError, read_module_descriptor
from module_fixture import module_acd, module_descriptor


@pytest.mark.parametrize('mode', ['compat', 'complete-counted'])
@pytest.mark.parametrize('excluded_word,trailer', [(True, b''), (False, b'TAIL')])
def test_owned_terminal_module_through_converter(tmp_path, mode, excluded_word, trailer):
    value = module_descriptor() + bytearray(1504 - 946)
    struct.pack_into('<HHHBB', value, 2, 1, 12, 298, 1, 1)
    value[-4:] = b'last'
    src = module_acd(tmp_path, [value], revision=173, final_padding=False,
                     excluded_word=excluded_word, trailer=trailer)
    out = tmp_path / 'preview.L5X'
    with pytest.warns(RuntimeWarning, match='Incomplete'):
        result = ConvertAcdToL5x(src, out, rx_attribute_layout=mode).extract()
    modules = ET.parse(out).findall(".//Module[@Name='TestModule']")
    assert len(modules) == 1
    assert modules[0].get('ParentModule') == 'Local'
    assert modules[0].get('CatalogNumber') == '1769-AENTR'
    assert modules[0].get('Inhibited') == 'false'
    incomplete = [d for d in result.diagnostics
                  if d['code'] == 'module-descriptor-tail' and d['owner'] == 'TestModule']
    assert len(incomplete) == int(mode == 'compat' and excluded_word)


def terminal_record(available, *, declared=1504, revision=173, ip_length=0):
    raw = bytearray(90 + available)
    struct.pack_into('<HH', raw, 8, revision, 0x69)
    struct.pack_into('<IIII', raw, 74, len(raw) - 74, 1, 1, declared)
    struct.pack_into('<H', raw, 90 + 0x30, ip_length)
    return raw


def test_default_prefix_does_not_reconstruct_the_last_word():
    raw = terminal_record(1500)
    raw[-4:] = b'safe'
    _, value = read_module_descriptor(raw)
    assert value == raw[90:]
    assert len(value) == 1500


@pytest.mark.parametrize('raw', [terminal_record(1499), terminal_record(1501),
                                 terminal_record(1500, revision=166),
                                 terminal_record(1500, declared=1500),
                                 terminal_record(1500, ip_length=1451)])
def test_unverified_terminal_descriptor_is_rejected(raw):
    with pytest.raises(ModuleDescriptorError):
        read_module_descriptor(raw)