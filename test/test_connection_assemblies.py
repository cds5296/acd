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
    from acd.l5x.connection_fields import output_assemblies
    from acd.l5x.module_profile import ModuleProfile

    profile = ModuleProfile({}, '536870913', '', False)
    def generic_output_assemblies(data):
        return output_assemblies((1, 0, 18, 1, 1), profile, data)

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

def test_named_point_ascii_profile_requires_consistent_directional_instances():
    from acd.l5x.connection_fields import output_assemblies
    from acd.l5x.module_profile import ModuleProfile, Port

    data = bytearray(793)
    for offset, value in ((0, 6), (6, 101), (20, 102)):
        struct.pack_into('<H', data, offset, value)
    struct.pack_into('<I', data, 12, 91)
    struct.pack_into('<I', data, 26, 17)
    ports = {1: Port('PointIO', '1', True, False, None)}
    profile = ModuleProfile(ports, '536870913', '', False, catalog_name='1734-232ASC')
    identity = (1, 115, 999, 4, 1)
    assert output_assemblies(identity, profile, data)['InputSize'] == '91'
    assert output_assemblies(identity, profile, data)['OutputSize'] == '17'
    assert not output_assemblies(identity, ModuleProfile(ports, profile.method, '', False), data)
    data[20] = 101
    assert not output_assemblies(identity, profile, data)


def test_generic_primary_sizes_require_one_supported_output_within_documented_limits():
    from acd.l5x.connection_fields import primary_sizes

    identity = (1, 0, 18, 1, 1)
    attrs = dict(Type='Output', InputCxnPoint='101', InputSize='500', OutputSize='496')
    single = [(attrs, {})]
    assert primary_sizes(identity, single) == ' PrimCxnInputSize="500" PrimCxnOutputSize="496"'
    assert not primary_sizes(identity, single + single)
    assert not primary_sizes((1, 115, 123, 4, 1), single)
    attrs['OutputSize'] = '497'
    assert not primary_sizes(identity, single)
    attrs.update(InputSize='0', OutputSize='0')
    assert primary_sizes(identity, single) == ' PrimCxnInputSize="0" PrimCxnOutputSize="0"'
    del attrs['InputCxnPoint']
    assert not primary_sizes(identity, single)
