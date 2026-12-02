from types import SimpleNamespace as N
import pytest
from acd.l5x.connection_fields import io_access

@pytest.mark.parametrize('code,rev,size,duplicate,expected', [
    (0,63,590,False,'Read/Write'),(2,63,590,False,'Read Only'),(3,63,590,False,None),
    (2,63,589,False,None),(2,62,590,False,None),(2,63,590,True,None)])
def test_only_verified_width_revision_and_enums_export(code,rev,size,duplicate,expected):
    buf=bytearray(size)
    buf[542]=code
    attr=N(attribute_id=1,value=buf)
    rec=N(cip_type=0x6b,record_format_version=rev,extended_records=[attr]*(2 if duplicate else 1))
    assert io_access(rec)==expected
