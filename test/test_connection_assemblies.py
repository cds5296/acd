import struct
from acd.l5x.connection_fields import assembly_fields, endpoint_suffix


def test_assembly_sizes_and_cip_path_are_separate_from_connection_points():
    m = bytearray(793)
    struct.pack_into('<H',m,0,48)
    struct.pack_into('<I',m,12,0x102)
    struct.pack_into('<I',m,26,0)
    m[370:379] = bytes.fromhex('04 20 04 24 01 2c 64 2c 65')
    fields = assembly_fields(m)
    assert (fields['InputSize'], fields['OutputSize']) == ('258','0')
    assert fields['ConnectionPath'] == '20 04 24 01 2c 64 2c 65'
    m[370] = 5
    assert 'ConnectionPath' not in assembly_fields(m)
    m[0] = 5
    assert 'InputSize' not in assembly_fields(m)


def test_endpoint_suffix_is_from_the_linked_module_and_correct_direction():
    assert endpoint_suffix('&0000000A:I1',10,'InputTag') == 'I1'
    assert endpoint_suffix('&0000000A:I1',10,'OutputTag') is None
    assert endpoint_suffix('&0000000A:I1',11,'InputTag') is None


def test_generic_output_points_and_sizes_use_separate_fields():
    from acd.l5x.connection_fields import generic_output_assemblies

    record = bytearray(793)
    struct.pack_into('<H', record, 0, 6)
    struct.pack_into('<H', record, 6, 123)
    struct.pack_into('<I', record, 12, 70000)
    struct.pack_into('<H', record, 20, 234)
    assert generic_output_assemblies(record) == {
        'InputCxnPoint': '123', 'OutputCxnPoint': '234',
        'InputSize': '70000', 'OutputSize': '0',
    }
    assert generic_output_assemblies(record[:-1]) == {}
    record[0] = 5
    assert generic_output_assemblies(record) == {}
