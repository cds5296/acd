"""Module configuration from the controller-scoped modern module reference."""
import struct
from acd.record.rx import RxGeneric
from acd.l5x.l5k_format import wrap_data
from acd.l5x.connection_fields import io_access


def value_fields(raw):
    record = RxGeneric.from_bytes(bytes(raw))
    if record.cip_type != 0x6a or record.record_format_version != 36:
        raise ValueError('Unsupported module configuration data instance')
    fields = {}
    for a in record.extended_records:
        if a.attribute_id in fields:
            raise ValueError('Ambiguous module configuration attribute')
        fields[a.attribute_id] = bytes(a.value)
    return fields


def config_size(raw, extent=None):
    limit = len(raw) if extent is None else extent
    if len(raw)<4 or limit<8:
        raise ValueError('Truncated configuration size header')
    count = int.from_bytes(raw[:4],'little')
    if count<4 or count+4>limit:
        raise ValueError('Module configuration exceeds its backing storage')
    return count-4


def integer_config(fields):
    raw=fields.get(0x66,b'')
    shape=fields.get(0x64,b'')
    if (fields.get(0x65)!=b'\xc4\x20' or len(raw)%4 or len(shape)!=16
            or struct.unpack('<IIII',shape)!=(len(raw)//4,0,0,1)):
        raise ValueError('Unsupported module ConfigData storage type or extent')
    size=config_size(raw)
    value=','.join(str(x[0]) for x in struct.iter_unpack('<i',raw))
    literal = wrap_data(f'[{value}]')
    return f'<ConfigData ConfigSize="{size}"><Data Format="L5K"><![CDATA[{literal}]]></Data></ConfigData>'


def target(cur,root,oid):
    rows = cur.execute("SELECT p.comp_name,t.record FROM comps t JOIN comps p ON t.parent_id=p.object_id "
        "WHERE t.object_id=? AND p.parent_id=? AND t.record_type!=512 AND p.record_type!=512",
        (oid,root)).fetchall()
    if len(rows)!=1:
        raise ValueError('Missing or ambiguous controller-scoped configuration target')
    return rows[0]


def attach_configs(controller,cursor,encoder):
    modules=[m for m in getattr(controller,'modules',()) if getattr(m,'_config_reference',())]
    if not modules:
        return
    roots=cursor.execute('SELECT object_id FROM comps WHERE parent_id=0 AND record_type=256').fetchall()
    tags={t._source_oid:t for t in getattr(controller,'_internal_tags',())}
    claims={}
    for m in modules:
        refs=m._config_reference
        if len(refs)==1 and len(refs[0])==4:
            claims.setdefault(int.from_bytes(refs[0],'little'),[]).append(m)
    for m in modules:
        try:
            refs=m._config_reference
            if len(roots)!=1 or len(refs)!=1 or len(refs[0])!=4:
                raise ValueError('Ambiguous or truncated module configuration reference')
            oid=int.from_bytes(refs[0],'little')
            if oid in (0,0xffffffff):
                continue
            if len(claims[oid])!=1:
                raise ValueError('Module configuration is claimed by multiple owners')
            scope,raw=target(cursor,roots[0][0],oid)
            if scope=='RxDataCollection':
                fields = value_fields(raw)
                if 0x66 not in fields:
                    dimensions = fields.get(0x64, b'')
                    if len(dimensions) != 16 or fields.get(0x65) != bytes.fromhex('c4 20'):
                        raise ValueError('Unsupported bounded ConfigData storage')
                    length, y, z, rank = struct.unpack('<IIII', dimensions)
                    if (y,z,rank) != (0,0,1):
                        raise ValueError('Unsupported bounded ConfigData dimensions')
                    from acd.l5x.values import bounded_record_prefix
                    prefix = bounded_record_prefix(raw, length * 4)
                    if prefix is None:
                        raise ValueError('Unverified ConfigData extent')
                    size = config_size(prefix, length * 4)
                    m._config_xml = f'<ConfigData ConfigSize="{size}"/>'
                    raise ValueError('ConfigData size exported; L5K backing storage is incomplete')
                m._config_xml=integer_config(fields)
                continue
            tag=tags.get(oid)
            if scope!='RxTagCollection' or tag is None or getattr(m,'_config_tag',None) is not tag:
                raise ValueError('Unsupported module configuration target collection')
            parsed=RxGeneric.from_bytes(bytes(raw))
            if parsed.cip_type!=0x6b or parsed.record_format_version!=63:
                raise ValueError('Unsupported module configuration tag revision')
            collection,instance=target(cursor,roots[0][0],tag._data_table_instance)
            if collection!='RxDataCollection':
                raise ValueError('Configuration tag does not point to controller data storage')
            access=io_access(parsed)
            if access is None:
                raise ValueError('Unresolved configuration tag external access')
            from acd.l5x.annotations import annotation_xml
            notes = annotation_xml(tag)
            contents = value_fields(instance).get(0x66)
            if contents is None:
                import math
                from acd.l5x.values import bounded_record_prefix, parse_dimensions
                shape = parse_dimensions(tag.dimensions)
                extent = encoder.size(tag.data_type) * math.prod(shape)
                prefix = bounded_record_prefix(instance, extent)
                if prefix is None:
                    raise ValueError('Unverified ConfigTag extent')
                size = config_size(prefix, extent)
                value = ''
                missing = 'backing storage is incomplete'
                decode_prefix = getattr(encoder, 'decorated_prefix', None)
                if decode_prefix is not None and tag.data_type.upper() in encoder.layouts:
                    try:
                        value = decode_prefix(tag.data_type, shape, prefix)
                    except ValueError as exc:
                        missing += '; Decorated value unavailable: ' + str(exc)
                m._config_xml = f'<ConfigTag ConfigSize="{size}" ExternalAccess="{access}">{notes}{value}</ConfigTag>'
                raise ValueError('ConfigTag size and annotations exported; ' + missing)
            size = config_size(contents)
            value = encoder.encode(tag.data_type, contents, tag.dimensions, tag.radix)
            m._config_xml = f'<ConfigTag ConfigSize="{size}" ExternalAccess="{access}">{notes}{value}</ConfigTag>'
        except (ValueError,EOFError,struct.error) as exc:
            m._connection_issues.append(dict(code='module-config',owner=m.name,reason=str(exc)))


def config_script(metadata, instances):
    # A counted CIP logical path follows the module's reserved bytes. Only a
    # class-0x6a path with an 8- or 16-bit instance segment is established.
    words = metadata[551]
    if not words:
        return ''
    path = metadata[552:552+2*words]
    if words==2 and path[:3]==bytes.fromhex('20 6a 24'):
        instance = path[3]
    elif words==3 and path[:4]==bytes.fromhex('20 6a 25 00'):
        instance = int.from_bytes(path[4:6],'little')
    else:
        raise ValueError('Unsupported configuration script instance path')
    raw = instances.get(instance)
    if raw is None:
        raise ValueError('Missing or ambiguous configuration script instance')
    fields = value_fields(raw)
    shape = fields.get(0x64,b'')
    data = fields.get(0x66,b'')
    if (fields.get(0x65)!=bytes.fromhex('c2 20') or len(shape)!=16 or not data
            or struct.unpack('<IIII',shape)!=(len(data),0,0,1)):
        raise ValueError('Unsupported configuration script storage type or extent')
    values = ','.join(str(x[0]) for x in struct.iter_unpack('b',data))
    literal = wrap_data(f'[{values}]')
    return f'<ConfigScript Size="{len(data)}">\n<Data Format="L5K"><![CDATA[{literal}]]></Data>\n</ConfigScript>'
