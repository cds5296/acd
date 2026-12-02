import gzip
from io import BytesIO
import struct
import pytest
from acd.zip.unzip import FileRecord, Unzip
from acd.zip.write_acd import build_acd_bytes


@pytest.mark.parametrize('name', ['../escape', '..\\escape', '/rooted',
                                'C:\\escape', '\\\\host\\share', 'a/../b'])
def test_unsafe_names_rejected(name):
    field = name.encode('utf-16-le').ljust(520, bytes(1))
    with pytest.raises(ValueError):
        FileRecord(BytesIO(field + bytes(8)))


def test_unterminated_name_is_bounded():
    with pytest.raises(ValueError, match='Unterminated'):
        FileRecord(BytesIO(b'A'*528))


def test_bad_extent_rejected(tmp_path):
    path = tmp_path/'bad.ACD'
    raw = bytearray(build_acd_bytes({'Version.Log': b'\r\n'}))
    struct.pack_into('<I', raw, 2+520, 9999)
    path.write_bytes(raw)
    with pytest.raises(ValueError, match='data region'):
        Unzip(path)


def test_duplicate_case_alias_rejected(tmp_path):
    path = tmp_path/'bad.ACD'
    path.write_bytes(build_acd_bytes({'Version.Log': b'\r\n', 'x': b'a', 'X': b'b'}))
    with pytest.raises(ValueError, match='Duplicate'):
        Unzip(path)


def test_bounded_gzip_and_nested_path(tmp_path):
    path = tmp_path/'ok.ACD'
    path.write_bytes(build_acd_bytes({'Version.Log': b'\r\n',
                                    'nested/data': gzip.compress(b'x'*100)}))
    with pytest.raises(ValueError, match='size limit'):
        Unzip(path, max_file_bytes=10).write_files(tmp_path/'small')
    Unzip(path).write_files(tmp_path/'out')
    assert (tmp_path/'out/nested/data').read_bytes() == b'x'*100
