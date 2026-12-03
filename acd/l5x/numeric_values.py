"""Source-backed primitive values, detached from the database before export."""
from decimal import Decimal, ROUND_HALF_UP
import itertools
import math
import re
import struct

from loguru import logger

from acd.record.rx import RxGeneric


FORMATS = dict(BOOL='B', SINT='b', INT='h', DINT='i', LINT='q',
               USINT='B', UINT='H', UDINT='I', ULINT='Q', REAL='f', LREAL='d')


def dimensions(text):
    if text is None or text == '':
        return ()
    parts = re.split(r' *, *| +', str(text).strip())
    if len(parts) > 3 or any(not re.fullmatch(r'[0-9]+', p) or int(p) <= 0 for p in parts):
        raise ValueError('Invalid array dimensions')
    return tuple(map(int, parts))


def decorated_real(value):
    """Shortest bounded fixed-point spelling that round-trips to this binary32."""
    if value == 0 and math.copysign(1, value) < 0:
        return '-0'
    if abs(value) < 1e9:
        exact = Decimal.from_float(value)
        word = struct.pack('<f', value)
        for places in range(10):
            rounded = exact.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
            if struct.pack('<f', float(rounded)) == word:
                text = format(rounded, 'f')
                return text if '.' in text else text + '.0'
    return real_l5k(value)


def number_text(value, kind):
    if kind in ('REAL', 'LREAL'):
        if not math.isfinite(value):
            raise ValueError('Nonfinite floating-point value is unsupported')
        return decorated_real(value) if kind == 'REAL' else format(value, '.17g')
    return str(value)


def real_l5k(value):
    # Nine significant digits suffice for a finite IEEE binary32 round trip.
    mantissa, exponent = f'{value:.8e}'.split('e')
    return f'{mantissa}e{int(exponent):+04d}'


def integer_display(kind, radix, raw):
    if kind not in ('INT', 'DINT'):
        return None
    number = int.from_bytes(raw, 'little')
    bits = len(raw) * 8
    if radix == 'Binary':
        digits, prefix, group = f'{number:0{bits}b}', '2#', 4
    elif radix == 'Hex':
        digits, prefix, group = f'{number:0{bits // 4}x}', '16#', 4
    elif radix == 'Octal' and kind == 'DINT' and number == 0:
        # Only the explicit zero spelling is verified for this radix.
        return '8#00_000_000_000'
    else:
        return None
    return prefix + '_'.join(digits[i:i + group] for i in range(0, len(digits), group))


def numeric_xml(kind, dimension_text, raw, *, display_radix=None):
    shape = dimensions(dimension_text)
    if kind == 'BOOL' and shape:
        raise ValueError('Packed BOOL arrays require a separate storage decoder')
    count = math.prod(shape) if shape else 1
    width = struct.calcsize('<' + FORMATS[kind])
    if raw is None or len(raw) != count * width:
        raise ValueError('Missing or incorrectly sized primitive value buffer')
    numbers = [value for value, in struct.iter_unpack('<' + FORMATS[kind], raw)]
    values = []
    literals = []
    for index, value in enumerate(numbers):
        if kind == 'REAL' and shape and not math.isfinite(value):
            # Read the original word: converting a NaN to a Python float can
            # change its payload. Only these binary32 array spellings are verified.
            word = struct.unpack_from('<I', raw, index * width)[0]
            spelling = {
                0x7FC00001: ('1.#QNAN', '1.#QNAN000e+000'),
                0x7F800000: ('1.$', '1.#INF0000e+000'),
            }.get(word)
            if spelling is None:
                raise ValueError('Unsupported nonfinite REAL array encoding')
            display, literal = spelling
        else:
            display = number_text(value, kind)
            literal = real_l5k(value) if kind == 'REAL' else display
        values.append(display)
        literals.append(literal)
    if kind == 'BOOL' and any(v not in ('0', '1') for v in values):
        raise ValueError('Invalid BOOL value')
    # L5K stores array elements in one flat sequence; Dimensions carries shape.
    from acd.l5x.l5k_format import wrap_data
    l5k = '[' + ','.join(literals) + ']' if shape else literals[0]
    radix = 'Float' if kind in ('REAL', 'LREAL') else 'Decimal'
    if not shape:
        display = integer_display(kind, display_radix, raw)
        if display is not None:
            values[0], radix = display, display_radix
        decorated = f'<DataValue DataType="{kind}" Radix="{radix}" Value="{values[0]}"/>'
    else:
        indices = itertools.product(*(range(n) for n in shape))
        elements = ''.join(f'<Element Index="[{",".join(map(str, index))}]" Value="{value}"/>'
                           for index, value in zip(indices, values))
        decorated = (f'<Array DataType="{kind}" Dimensions="{",".join(map(str, shape))}" '
                     f'Radix="{radix}">{elements}</Array>')
    l5k = wrap_data(l5k)
    return f'<Data Format="L5K"><![CDATA[{l5k}]]></Data><Data Format="Decorated">{decorated}</Data>'


def bounded_dint_array(raw, record, tag):
    """Read the final value only when the complete array fits the stored Rx span."""
    if (tag.tag_type != 'Base' or tag.data_type != 'DINT' or not tag.dimensions
            or getattr(record, 'record_format_version', None) != 36 or record.cip_type != 0x6a
            or record.count_record != 4 or len(raw) != 74 + record.len_record):
        return None
    shape = dimensions(tag.dimensions)
    attrs = record.extended_records
    if (len(shape) != 1 or shape[0] > 0xffffffff
            or [(a.attribute_id, a.len_value) for a in attrs] != [(1, 286), (0x64, 16), (0x65, 2)]
            or attrs[1].value != struct.pack('<4I', shape[0], 0, 0, 1)
            or attrs[2].value != struct.pack('<H', 0x20c4)
            or struct.unpack_from('<I', raw, 70)[0] != getattr(tag, '_source_oid', None)):
        return None
    pos = 82 + sum(8 + a.len_value for a in attrs)
    required = shape[0] * 4
    if len(raw) < pos + 8 or struct.unpack_from('<II', raw, pos) != (0x66, required):
        return None
    value = raw[pos + 8:]
    if len(value) < required:
        raise ValueError(f'DINT array requires {required} bytes; {len(value)} within the Rx value boundary')
    return value if len(value) == required else None


def source_value(cur, oid, *, tag=None):
    if not oid:
        raise ValueError('Missing data-table instance')
    rows = cur.execute('SELECT record FROM comps WHERE object_id=?', (oid,)).fetchall()
    if len(rows) != 1:
        raise ValueError('Missing or ambiguous data-table instance')
    raw = bytes(rows[0][0])
    parsed = RxGeneric.from_bytes(raw)
    values = [bytes(a.value) for a in parsed.extended_records if a.attribute_id == 0x66]
    if not values and tag is not None:
        bounded = bounded_dint_array(raw, parsed, tag)
        if bounded is not None:
            return bounded
    if len(values) != 1:
        raise ValueError('Missing or ambiguous value attribute')
    return values[0]


def padded_scalar(body, stored, kind):
    """Use a signed scalar's typed count in explicit counted mode only."""
    from acd.record.attribute_bounds import complete_attributes
    if len(body) < 230 or not body[148:].startswith(stored):
        return None
    revision, cip = struct.unpack_from('<HH', stored, 8)
    desc = {36: 286, 38: 288}.get(revision)
    code = {'SINT': 0xc2, 'INT': 0xc3, 'DINT': 0xc4, 'LINT': 0xc5}[kind]
    if not desc or cip not in (0x68, 0x6a):
        return None
    declared, = struct.unpack_from('<I', body)
    if len(stored) != declared - 148:
        return None
    end = declared + 4
    if end >= len(body) or any(b != 0xff for b in body[end:]):
        return None
    try:
        result = complete_attributes(body[148:end])
    except ValueError:
        return None
    size = struct.calcsize('<' + FORMATS[kind])
    if result is None or result[0] != end - 148:
        return None
    attrs = result[1]
    if ([(a,len(v)) for a,v in attrs] != [(1,desc), (100,16), (101,2), (102,size)]
            or attrs[1][1] != bytes(16) or attrs[2][1] != struct.pack('<H', code)):
        return None
    return attrs[3][1]


def materialize(controller, cur, *, comps_path=None):
    from acd.record.attribute_bounds import counted_layout_enabled
    from collections import defaultdict
    claims = defaultdict(list)
    can_recover = comps_path is not None and counted_layout_enabled()
    owners = [controller] + list(controller.programs)
    for owner in owners:
        for tag in owner.tags:
            kind = (tag.data_type or '').upper()
            if tag.tag_type == 'Alias' or kind not in FORMATS:
                continue
            try:
                tag._source_value_xml = numeric_xml(kind, tag.dimensions,
                    source_value(cur, tag._data_table_instance, tag=tag), display_radix=getattr(tag, 'radix', None))
                if tag.dimensions:
                    # Tag extents are space-separated; the Decorated Array uses commas.
                    tag.dimensions = ' '.join(map(str, dimensions(tag.dimensions)))
                tag._value_problem = None
            except (ValueError, EOFError, struct.error) as exc:
                tag._source_value_xml = ''
                tag._value_problem = str(exc)
                if (can_recover and tag.tag_type == 'Base' and not tag.dimensions
                        and kind in ('SINT', 'INT', 'DINT', 'LINT')):
                    rows = cur.execute(
                        "SELECT s.record FROM comps s JOIN comps t ON t.object_id=? "
                        "JOIN comps dc ON dc.object_id=s.parent_id JOIN comps tc ON tc.object_id=t.parent_id "
                        "WHERE s.object_id=? AND dc.comp_name='RxDataCollection' AND tc.comp_name='RxTagCollection' "
                        "AND dc.parent_id=tc.parent_id AND t.record_type!=512 AND s.record_type!=512",
                        (tag._source_oid, tag._data_table_instance)).fetchall()
                    if len(rows) == 1:
                        stored = rows[0][0]
                        if len(stored) >= 82 and struct.unpack_from('<I',stored,70)[0] == tag._source_oid:
                            claims[tag._data_table_instance].append((tag, tag._source_oid, stored, kind))
                if not tag._l5x_exclude:
                    logger.warning("Omitting numeric data for {} / {} (instance {}): {}",
                                   owner.name, tag.name, tag._data_table_instance, exc)
    if claims:
        from acd.l5x.aoi_template_extent import recover
        for tag, _, value in recover(comps_path, claims, read_value=padded_scalar):
            tag._source_value_xml = numeric_xml(tag.data_type.upper(), None, value, display_radix=tag.radix)
            tag._value_problem = None
