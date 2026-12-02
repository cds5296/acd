import struct
from acd.record.attribute_bounds import complete_attributes, attribute_layout
from acd.record.rx import RxGeneric


def message(rev=7, size=354, final=0x70):
    buf=bytearray(82)
    struct.pack_into('<HH',buf,8,rev,0x8d)
    last='@00000012@[7]'.encode('utf-16-le') + bytes(2)
    buf.extend(struct.pack('<II',1,size)+bytes(size))
    buf.extend(struct.pack('<II',final,len(last))+last)
    struct.pack_into('<II',buf,74,len(buf)-74,2)
    return bytes(buf),last


def test_complete_message_fields_require_matching_layout_and_explicit_mode():
    raw,value=message()
    assert complete_attributes(raw)==(len(raw),[(1,bytes(354)),(0x70,value)])
    assert complete_attributes(raw[:-4]) is None
    assert complete_attributes(message(8)[0]) is None
    assert complete_attributes(message(size=350)[0]) is None
    assert complete_attributes(message(final=0x71)[0]) is None
    for layout,expected in [('compat',[1]),('complete-counted',[1,0x70])]:
        with attribute_layout(layout):
            attrs=RxGeneric.from_bytes(raw).extended_records
            assert [a.attribute_id for a in attrs]==expected
            if layout=='complete-counted':
                assert bytes(attrs[-1].value)==value
