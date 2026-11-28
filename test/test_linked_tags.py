import struct
from types import SimpleNamespace
import pytest
from acd.l5x.linked_tags import apply_descriptor


def test_consumer_requires_reciprocal_identity_and_preserves_remote_symbol():
    data = bytearray(793)
    struct.pack_into('<HI', data, 0, 9, 12345)
    struct.pack_into('<H', data, 34, 6)
    data[36:42] = b'Remote'
    data[323] = 2
    tag = SimpleNamespace(name='Different',tag_type='Base')
    routes = [(17,'Producer',data)]
    for invalid, producer in [(routes,18), (routes+routes,17)]:
        with pytest.raises(ValueError):
            apply_descriptor(tag, invalid, producer)
        assert tag.tag_type == 'Base'
    reason = apply_descriptor(tag, routes,17)
    assert tag.tag_type == 'Consumed' and 'RemoteInstance' in reason
    assert tag.consume_info.producer == 'Producer' and tag.consume_info.remote_tag == 'Remote'
    assert tag.consume_info.rpi == '12.345' and tag.consume_info.remote_instance is None


def test_producer_rpi_fields_require_supported_kind():
    data = bytearray(793)
    data[0] = 10
    struct.pack_into('<III',data,774,200,4567000,3000)
    tag = SimpleNamespace(name='Tag')
    apply_descriptor(tag,[(17,'CPU',data)],0xffffffff)
    assert tag.tag_type == 'Produced' and tag.produce_info.produce_count is None
    assert (tag.produce_info.minimum_rpi,tag.produce_info.maximum_rpi,tag.produce_info.default_rpi)==('0.200','4567','3')
    data[0] = 31
    apply_descriptor(tag,[(17,'CPU',data)],0xffffffff)
    assert tag.produce_info.minimum_rpi is None
