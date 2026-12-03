"""Route ordinary tag annotations using source scope and member identities."""
import re
import struct
from collections import Counter, defaultdict

from loguru import logger

from acd.record.rx import RxGeneric


MEMBER = re.compile(r'!([0-9a-fA-F]{8})(?=[.\[]|$)')


INVALID_XML = re.compile(r'[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]')


def member_map(cur, layouts=None):
    result = {}
    types = cur.execute("SELECT object_id,record,comp_name FROM comps WHERE record_type!=512 AND parent_id IN "
                        "(SELECT object_id FROM comps WHERE comp_name='RxDataTypeCollection' AND record_type!=512)").fetchall()
    type_counts = Counter(name.upper() for _, _, name in types if name)
    for oid, raw, type_name in types:
        children = cur.execute(
            "SELECT m.comp_name,m.record FROM comps m JOIN comps c ON m.parent_id=c.object_id "
            "WHERE c.parent_id=? AND c.comp_name='RxTypeMemberCollection' AND c.record_type!=512 "
            "AND m.record_type!=512 ORDER BY m.seq_number", (oid,),
        ).fetchall()
        if not children:
            continue
        # An overlaid bit can be declared after a word it precedes in storage.
        # Join the complete member set of one type before using its byte offsets.
        name_key = (type_name or '').upper()
        layout = (layouts or {}).get(name_key)
        if layout and type_counts[name_key] == 1 and any(m.bit is not None for m in layout.members):
            offsets = {m.name.upper(): m.offset for m in layout.members}
            names = {name.upper() for name, _ in children}
            if (len(offsets) == len(layout.members) == len(children) == len(names)
                    and names == offsets.keys() and all(0 <= x < layout.size for x in offsets.values())):
                # Stable sorting retains declaration order at shared byte offsets.
                children.sort(key=lambda child: offsets[child[0].upper()])
        type_record = RxGeneric.from_bytes(bytes(raw))
        for index, (name, record) in enumerate(children):
            member = RxGeneric.from_bytes(bytes(record))
            key = (type_record.comment_id << 16) | struct.unpack_from('<H', member.record_buffer, 2)[0]
            result[key] = None if key in result else (name.upper(), index)
    return result


def operand(ref, mapping):
    if not ref or ref == '.':
        return None

    def resolve(match):
        entry = mapping.get(int(match[1], 16))
        return entry[0] if entry else match[0]

    value = MEMBER.sub(resolve, ref)
    if '!' in value:
        return None
    if value.startswith(('.', '[')):
        return value
    return '[' + value if value[0].isdigit() and ']' in value else '.' + value


def sort_key(ref, resolved, mapping):
    parts = []
    for token in re.findall(r'[^.\[\]]+', ref):
        if re.fullmatch(r'[0-9]+', token):
            parts.append((0, int(token)))
        elif token.startswith('!') and (entry := mapping.get(int(token[1:], 16))):
            parts.append((0, entry[1]))
        else:
            parts.append((1, token))
    category = 1 if resolved.startswith('[') else (0 if resolved[1:].isdigit() else 2)
    # When the numeric path ties, Studio emits a bit selector before an
    # array element with the same index. Keep identical paths stable.
    selectors = tuple(match[0] == '[' for match in re.finditer(r'[.\[](?=[0-9])', ref))
    return category, parts, selectors


def cdata(text, *, literal_newlines=False):
    content = text.replace('\r\n', '\n').replace(']]>', ']]]]><![CDATA[>')
    if not literal_newlines:
        content = content.replace('\r', ']]>&#13;<![CDATA[')
    return '<![CDATA[' + content + ']]>'


def operand_list_xml(tag, entries, collection, item):
    from acd.l5x.elements import _escape_xml_attr
    mapping = getattr(tag, '_hex_member_map', {})
    rows = []
    for ref, text in entries:
        target = operand(ref, mapping)
        if target is not None and text:
            rows.append((sort_key(ref, target, mapping), target, text))
    rows.sort(key=lambda row: row[0])
    if not rows:
        return ''
    return f'<{collection}>' + ''.join(
        f'<{item} Operand="' + _escape_xml_attr(target) + '">' + cdata(tag._sanitize_xml_text(text), literal_newlines=item == "Comment") + f'</{item}>'
        for _, target, text in rows
    ) + f'</{collection}>'


def comments_xml(tag):
    return operand_list_xml(tag, tag._comments, 'Comments', 'Comment')


def annotation_xml(tag):
    descriptions = {text.replace('\r\n', '\n') for ref, text in tag._comments if ref in ('', '.') and text}
    description = ''
    if len(descriptions) == 1:
        description = '<Description>\n' + cdata(tag._sanitize_xml_text(descriptions.pop())) + '\n</Description>'
    units = operand_list_xml(tag, getattr(tag, '_engineering_units', ()), 'EngineeringUnits', 'EngineeringUnit')
    return description + comments_xml(tag) + units


def materialize(controller, cur, property_rows=None, *, layouts=None):
    from acd.l5x.connection_fields import route_io_tags
    property_rows = property_rows or {}
    io_tags = route_io_tags(controller)
    io_ids = {t._source_oid for t in io_tags}
    from acd.l5x.rack_annotations import route_rack_tags
    rack_tags = route_rack_tags(controller, cur)
    internal_ids = io_ids | {t._source_oid for t in rack_tags}
    mapping = member_map(cur, layouts)
    problems = []
    controller._annotation_problems = problems
    by_parent = defaultdict(list)
    claims = defaultdict(list)
    rows = cur.execute(
        "SELECT rowid, seq_number, parent, member_ref, tag_reference, record_string, record_type "
        "FROM comments WHERE rung_content=0 AND record_string!='' AND (parent & 65535) IN (104,107,108) "
        "AND record_type IN (1,2,3,4,5,6,7,8,9,10,11,13,14,15,16,17,18,19,20,21,22,24,28,29) ORDER BY seq_number,rowid"
    ).fetchall()
    for row in rows:
        by_parent[row[2]].append(row)

    for owner in [controller, *controller.programs]:
        tags = [*owner.tags, *io_tags, *rack_tags] if owner is controller else owner.tags
        for tag in tags:
            tag._comments = []
            tag._engineering_units = []
            tag._hex_member_map = mapping
            if tag._l5x_exclude and tag._source_oid not in internal_ids:
                continue
            source = cur.execute('SELECT record, parent_id FROM comps WHERE object_id=? AND record_type!=512',
                                 (tag._source_oid,)).fetchone()
            if not source:
                continue
            try:
                record = RxGeneric.from_bytes(bytes(source[0]))
            except (EOFError, ValueError, struct.error) as exc:
                problems.append(('unreadable tag', owner.name, tag.name, tag._source_oid, str(exc)))
                continue
            if owner is controller and tag._source_oid in io_ids:
                from acd.l5x.connection_fields import io_access
                tag._io_access = io_access(record)
                if tag._io_access is None:
                    problems.append(('unsupported I/O external access', owner.name, tag.name, tag._source_oid))
            parent = (record.comment_id << 16) | record.cip_type
            candidates = by_parent.get(parent, ())
            if record.cip_type == 0x68:
                key = struct.unpack_from('<H', record.record_buffer, 2)[0]
                candidates = [r for r in candidates if r[3] in (key, (key << 16) | 0x6b)]
            elif record.cip_type == 0x6c and not candidates:
                # A companion record in the same collection may own these annotations.
                siblings = cur.execute('SELECT record FROM comps WHERE parent_id=? AND comp_name=? '
                                       'AND record_type!=512 AND object_id!=?',
                                       (source[1], tag.name, tag._source_oid)).fetchall()
                parents = []
                for (raw,) in siblings:
                    try:
                        other = RxGeneric.from_bytes(bytes(raw))
                    except (EOFError, ValueError, struct.error):
                        parents.append(None)
                        continue
                    if other.cip_type == 0x6b:
                        parents.append((other.comment_id << 16) | other.cip_type)
                if len(parents) == 1:
                    candidates = by_parent.get(parents[0], ())
                elif len(parents) > 1:
                    problems.append(('ambiguous companion', owner.name, tag.name, tag._source_oid))
            for row in candidates:
                claims[row[0]].append(tag)

    descriptions = defaultdict(list)
    units = defaultdict(list)
    for rowid, seq, parent, member, ref, text, kind in rows:
        targets = claims.get(rowid, ())
        if len(targets) != 1:
            problems.append(('ambiguous owner' if targets else 'unclaimed source', seq, parent, member, ref))
            continue
        tag = targets[0]
        if INVALID_XML.search(text) or INVALID_XML.search(ref):
            problems.append(('invalid XML character', seq, parent, member, ref))
            continue
        if ref in ('', '.'):
            if kind in (1, 2) and (parent & 65535 == 0x68 or member == 0):
                descriptions[tag._source_oid].append((seq, tag, text))
            else:
                problems.append(('missing operand', seq, parent, member, ref))
        elif operand(ref, mapping) is None:
            problems.append(('unresolved member', seq, parent, member, ref))
        elif rowid in property_rows:
            if property_rows[rowid] == 0x500 and tag._source_oid in io_ids:
                units[tag._source_oid, operand(ref, mapping)].append((tag, ref, text))
            else:
                problems.append(('unsupported member property or owner', seq, parent, member, ref))
        else:
            tag._comments.append((ref, text))
    for (oid, target), candidates in units.items():
        if len(candidates) == 1:
            tag, ref, text = candidates[0]
            tag._engineering_units.append((ref, text))
        else:
            problems.append(('ambiguous engineering unit', oid, target))
    for oid, candidates in descriptions.items():
        texts = {text.replace('\r\n', '\n') for _, _, text in candidates}
        if len(texts) == 1:
            candidates[0][1]._comments.append(('', texts.pop()))
        else:
            problems.append(('conflicting descriptions', oid, tuple(seq for seq, _, _ in candidates)))
    if problems:
        logger.warning("{} tag annotation records or groups remain unresolved; see Controller._annotation_problems",
                       len(problems))
