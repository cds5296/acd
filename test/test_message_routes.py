import sqlite3
from types import SimpleNamespace as N
import pytest
from acd.l5x.message_fields import route, operand


def meta(path):
    raw=bytearray(354)
    raw[144:146]=len(path).to_bytes(2,'little')
    raw[146:146+len(path)]=path
    return raw


def test_message_paths_preserve_numeric_ports_and_require_unique_direct_module():
    assert route(meta(bytes([1,7])),[])=='1, 7'
    assert route(meta(bytes.fromhex('1f 00 00 00')),[])=='THIS'
    ip='192.0.2.1'
    path=bytes([0x12,len(ip)])+ip.encode()+bytes(1)
    root=N(name='Local',parent_module='Local')
    device=N(name='Adapter',parent_module='Local',parent_mod_port_id=2,_ip_address=ip,
             _owned_profile_ports={3:('EN',ip,None)})
    assert route(meta(path),[root,device])=='Adapter'
    with pytest.raises(ValueError,match='ambiguous'):
        route(meta(path),[root,device,device])
    with pytest.raises(ValueError,match='padding'):
        route(meta(path[:-1]+b'x'),[root,device])


def test_message_operand_requires_live_target_in_correct_scope_and_keeps_index():
    db=sqlite3.connect(':memory:')
    db.execute('CREATE TABLE comps(object_id,parent_id,comp_name,record_type)')
    db.executemany('INSERT INTO comps VALUES(?,?,?,?)',[(4,8,'RxTagCollection',256),(5,4,'Data',256)])
    value='@00000005@[12]\0'.encode('utf-16-le')
    assert operand(db.cursor(),8,value)=='Data[12]'
    with pytest.raises(ValueError,match='target'):
        operand(db.cursor(),99,value)
    with pytest.raises(ValueError,match='terminat'):
        operand(db.cursor(),8,value[:-2])
    db.close()
