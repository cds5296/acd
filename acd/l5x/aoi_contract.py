"""Declaration ordering from modern scoped identities, never display names."""
import re
import struct


def ordered_declarations(rows):
    ordered = []
    seen = set()
    scopes = set()
    for oid, raw in rows:
        raw = bytes(raw)
        # Generated editor storage is not an AOI declaration.
        # Names are resolved by the caller before this helper when available.
        if len(raw) < 18:
            raise ValueError('Truncated AOI declaration identity')
        scope, own = struct.unpack_from('<II', raw, 10)
        if own in seen:
            raise ValueError('Ambiguous AOI declaration identity')
        seen.add(own)
        scopes.add(scope)
        ordered.append((own, oid, raw))
    if len(scopes) > 1:
        raise ValueError('Mixed AOI declaration scopes')
    return [(oid, raw) for _, oid, raw in sorted(ordered)]


def execution_word(attributes, key):
    raw = attributes.get(key)
    if raw is None:
        return None
    if len(raw) != 4 or struct.unpack('<I', raw)[0] not in (0, 1):
        raise ValueError('Unsupported AOI execution word')
    return 'true' if struct.unpack('<I', raw)[0] else 'false'


def prescan_setting(attributes, absent_prescan):
    word = execution_word(attributes, 0x194)
    if word == 'true':
        return None if absent_prescan == 'false' else word
    # A zero word also occurs on enabled definitions with a Prescan routine.
    # Only a verified collection without that routine establishes false.
    return absent_prescan


def declaration_metadata(record):
    if record.cip_type != 0x338 or record.record_format_version != 63:
        raise ValueError('Unsupported AOI declaration revision or class')
    fields = [bytes(a.value) for a in record.extended_records if a.attribute_id == 1]
    if len(fields) != 1 or len(fields[0]) != 590:
        raise ValueError('Missing, ambiguous or incorrectly sized AOI declaration metadata')
    return fields[0]


def absent_scan_modes(cursor, owner, definition, modes=('postscan', 'enableinfalse')):
    """Undefined optional routines cannot have their Execute checkbox selected."""
    unknown = (None,) * len(modes)
    if (getattr(definition, 'cip_type', None), getattr(definition, 'record_format_version', None)) != (0x338, 21):
        return unknown
    groups = cursor.execute(
        "SELECT object_id FROM comps WHERE parent_id=? AND comp_name='RxRoutineCollection' AND record_type!=512",
        (owner,)).fetchall()
    if len(groups) != 1:
        return unknown
    group = groups[0][0]
    names = set()
    for name, raw in cursor.execute("SELECT comp_name,record FROM comps WHERE parent_id=? AND record_type!=512",
                                    (group,)):
        key = name.casefold() if name else ''
        if (key in names or key not in {'logic', 'prescan', 'postscan', 'enableinfalse'}
                or len(raw) < 82 or int.from_bytes(raw[:4], 'little') != group
                or struct.unpack_from('<HH', raw, 8) not in ((53, 0x338), (54, 0x338))):
            return unknown
        names.add(key)
    if 'logic' not in names:
        return unknown
    return tuple(None if name in names else 'false' for name in modes)
