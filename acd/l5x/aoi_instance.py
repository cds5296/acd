"""Separate corroborated AOI scratch fields from a scalar instance initializer."""
import re
import struct
from collections import Counter

from acd.l5x.aoi_contract import declaration_metadata
from acd.record.rx import RxGeneric


def value_layout(layout, declarations, encoder):
    from acd.l5x.values import Layout

    # Only the observed contiguous suffix of primitive, hidden compiler locals.
    # Hidden user locals and backing words are ordinary L5K slots.
    candidates = [m for m in layout.members if re.fullmatch(r'__l[0-9a-fA-F]{16}', m.name)
                  and m.bit is None]
    if not candidates:
        return None
    codes = {'REAL': (0xca, 4), 'SINT': (0xc2, 1)}
    start = candidates[0].offset
    end = start
    for m in candidates:
        rows = declarations.get(m.name, ())
        if len(rows) != 1 or not m.hidden or m.dimensions or m.offset != end or m.data_type not in codes:
            return None
        oid, parent, classification, raw = rows[0]
        if classification != 0x10c:
            return None
        try:
            rx = RxGeneric.from_bytes(raw)
            field = declaration_metadata(rx)
        except (ValueError, EOFError, struct.error):
            return None
        name = m.name.encode('ascii')
        code, width = codes[m.data_type]
        if (rx.parent_id != parent or struct.unpack_from('<I', raw, 70)[0] != oid
                or field[:2 + len(name)] != struct.pack('<H', len(name)) + name
                or raw[26:38] != bytes(12) or struct.unpack_from('<H', raw, 66)[0] != code
                or field[526] != 0x10 or struct.unpack_from('<HI', field, 256) != (code, m.offset)):
            return None
        end += width
    if end > layout.size or (end + 3) // 4 * 4 != layout.size:
        return None
    retained = [m for m in layout.members if m not in candidates]
    # This contract is for scalar members. A named field (including a bit
    # hosted in another word) may not overlap the proposed scratch suffix.
    if not retained or any(m.dimensions for m in retained):
        return None
    try:
        for m in retained:
            width = m.bit // 8 + 1 if m.bit is not None else encoder.size(m.data_type)
            if m.offset < 0 or m.offset + width > start:
                return None
    except ValueError:
        return None
    return Layout(layout.name, start, retained)


def instance_encoders(controller, cursor, encoder):
    from acd.l5x.values import ValueEncoder

    result = {}
    names = Counter(a.name.upper() for a in controller.aois)
    for aoi in controller.aois:
        key = aoi.name.upper()
        layout = encoder.layouts.get(key)
        if not layout or names[key] != 1 or not any(m.hidden and m.name.startswith('__l') for m in layout.members):
            continue
        scopes = cursor.execute(
            "SELECT tc.object_id FROM comps root JOIN comps ac ON ac.parent_id=root.object_id "
            "JOIN comps a ON a.parent_id=ac.object_id JOIN comps tc ON tc.parent_id=a.object_id "
            "WHERE root.parent_id=0 AND root.record_type=256 AND ac.comp_name='RxUDIDefinitionCollection' "
            "AND a.comp_name=? AND tc.comp_name='RxTagCollection' AND ac.record_type!=512 "
            "AND a.record_type!=512 AND tc.record_type!=512", (aoi.name,)).fetchall()
        if len(scopes) != 1:
            continue
        rows = {}
        for n, oid, parent, classification, raw in cursor.execute(
                "SELECT comp_name,object_id,parent_id,record_type,record FROM comps "
                "WHERE parent_id=? AND record_type!=512", scopes[0]):
            rows.setdefault(n, []).append((oid, parent, classification, raw))
        projected = value_layout(layout, rows, encoder)
        if projected:
            result[key] = ValueEncoder({**encoder.layouts, key: projected}, encoder.data_types, encoder.aoi_types)
    return result


def instance_prefix(cursor, tag, physical_size, required):
    """Require reciprocal, same-scope records before using a shorter initializer."""
    oid = getattr(tag, '_source_oid', None)
    dti = tag._data_table_instance
    rows = cursor.execute(
        "SELECT t.record,d.record FROM comps t JOIN comps tc ON tc.object_id=t.parent_id "
        "JOIN comps dc ON dc.parent_id=tc.parent_id JOIN comps d ON d.parent_id=dc.object_id "
        "WHERE t.object_id=? AND d.object_id=? AND tc.comp_name='RxTagCollection' "
        "AND dc.comp_name='RxDataCollection' AND t.record_type!=512 AND d.record_type!=512 "
        "AND tc.record_type!=512 AND dc.record_type!=512", (oid, dti)).fetchall()
    if len(rows) != 1:
        return None
    decl, raw = rows[0]
    if len(decl) < 82 or len(raw) < 82:
        return None
    version, cls = struct.unpack_from('<HH', decl, 8)
    storage_class = {0x68: 0x68, 0x6b: 0x6a}.get(cls)
    if (version != 63 or struct.unpack_from('<HH', raw, 8) != (36, storage_class)
            or decl[26:38] != bytes(12) or struct.unpack_from('<I', decl, 50)[0] != dti
            or decl[42:46] != raw[50:54] or decl[54:58] != raw[54:58]
            or decl[70:74] != raw[70:74] or struct.unpack_from('<I', raw, 70)[0] != oid):
        return None
    record = RxGeneric.from_bytes(raw)
    fields = record.extended_records
    if (record.count_record != 4 or len(raw) - 74 - record.len_record not in (0, 4)
            or [(f.attribute_id, f.len_value) for f in fields[:3]]
            != [(1, 286), (0x64, 16), (0x65, 2)]
            or fields[1].value != bytes(16) or fields[2].value != decl[66:68]):
        return None
    offset = 82 + sum(8 + f.len_value for f in fields[:3])
    if raw[offset:offset + 8] != struct.pack('<II', 0x66, physical_size):
        return None
    value = raw[offset + 8:]
    if len(value) not in (physical_size, physical_size - 4) or required > len(value):
        return None
    return value[:required]
