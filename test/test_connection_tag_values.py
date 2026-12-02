from types import SimpleNamespace as N
from xml.etree import ElementTree as ET
import struct

from acd.l5x import values


def test_only_owned_tag_values_are_read_and_input_uses_decorated(monkeypatch):
    inputs = {i:N(_data_table_instance=i,data_type='DINT',dimensions=None,radix=None) for i in (1,2,3)}
    requests = []
    def load(_, i):
        requests.append(i)
        return struct.pack('<i', i * -67) if i != 3 else b'x'
    monkeypatch.setattr(values,'source_value',load)
    m = N(name='Bus',_io_tags=inputs,_connection_issues=[],_source_connections=[
        ({'Name':'Healthy'},{'InputTag':1,'OutputTag':2}),
        ({'Name':'Short'},{'OutputTag':3,'InputTag':4})])
    values.attach_io_values(N(modules=[m]),None,values.ValueEncoder({}, {}, set()))
    assert requests == [1,2,3]
    docs = [ET.fromstring('<R>'+inputs[k]._io_value_xml+'</R>') for k in (1,2)]
    assert [a.get('Format') for a in docs[0]] == ['Decorated']
    assert [a.get('Format') for a in docs[1]] == ['L5K','Decorated']
    assert docs[0][0][0].get('Value') == '-67' and docs[1][0].text == '-134'
    assert not hasattr(inputs[3], '_io_value_xml')
    assert [(i['owner'],i['object_id']) for i in m._connection_issues] == [('Bus/Short/OutputTag',3)]
