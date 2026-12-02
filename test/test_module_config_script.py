import struct
from xml.etree import ElementTree as ET
import pytest
from acd.l5x import module_config


@pytest.mark.parametrize('path,instance', [('20 6a 24 f1',241),('20 6a 25 00 01 03',769)])
def test_counted_script_instance_paths_and_signed_storage(monkeypatch,path,instance):
    data=bytearray(946)
    raw=bytes.fromhex(path)
    data[551]=len(raw)//2
    data[552:552+len(raw)]=raw
    monkeypatch.setattr(module_config,'value_fields', lambda r: {
        0x65:bytes.fromhex('c2 20'),0x64:struct.pack('<IIII',3,0,0,1),0x66:r})
    x=ET.fromstring(module_config.config_script(data,{instance:b'\xff\x00\x7f'}))
    assert x.text == '\n' and x.find('Data').tail == '\n'
    assert x.get('Size')=='3' and x.findtext('Data')=='[-1,0,127]'
    with pytest.raises(ValueError,match='ambiguous'):
        module_config.config_script(data,{instance:None})
    with pytest.raises(ValueError,match='extent'):
        module_config.config_script(data,{instance:b'x'})
    data[553]=0x68
    with pytest.raises(ValueError,match='path'):
        module_config.config_script(data,{})
    assert module_config.config_script(bytes(946),{})==''
