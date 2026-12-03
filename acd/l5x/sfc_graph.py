"""Recover SFC source graph evidence without inventing step or transition settings."""
import re
import struct
from acd.l5x.fbd_graph import children, level, sheet_records


SFC_NODES = {0x3eb: ('Step',60), 0x3ee: ('Transition',44), 0x3fd: ('Stop',40)}
ACTION_QUALIFIERS = {1:'NonStored', 3:'Stored', 5:'TimeDelayed', 7:'PulseRisingEdge',
                     9:'StoredTimeLimited', 10:'StoredTimeDelayed', 11:'TimeDelayedStored'}


def node_fields(cursor, routine, kind, raw):
    label,start = ('Action', 48) if kind == 0x3ed else SFC_NODES[kind]
    if (len(raw) < start + 4 or raw[start:start+3] != bytes.fromhex('ff fe ff')
            or len(raw) != start + 4 + raw[start+3] * 2):
        raise ValueError('Unsupported SFC operand extent')
    match=re.fullmatch(r'@([0-9a-fA-F]{8})@(?:\[(\d+)\])?',raw[start+4:].decode('utf-16-le'))
    if match is None:
        raise ValueError('Unsupported SFC operand reference')
    target=int(match[1],16)
    names=cursor.execute("SELECT t.comp_name,t.record FROM comps t JOIN comps tc ON tc.object_id=t.parent_id "
        "JOIN comps r ON r.object_id=? JOIN comps rc ON rc.object_id=r.parent_id "
        "WHERE t.object_id=? AND t.record_type!=512 AND tc.record_type!=512 AND tc.comp_name='RxTagCollection' "
        "AND (tc.parent_id=rc.parent_id OR tc.parent_id IN "
        "(SELECT object_id FROM comps WHERE parent_id=0 AND record_type=256))",(routine,target)).fetchall()
    if len(names)!=1:
        raise ValueError('Unresolved SFC operand scope')
    x,y=struct.unpack_from('<ii',raw,24)
    name, declaration = names[0]
    if match[2] is not None:
        if (len(declaration) < 74 or struct.unpack_from('<HH', declaration, 8)
                not in ((63,0x68), (63,0x6b))):
            raise ValueError('Unsupported indexed SFC operand declaration')
        count, y_dim, z_dim = struct.unpack_from('<III', declaration, 26)
        if y_dim or z_dim or int(match[2]) >= count:
            raise ValueError('SFC operand index outside its declared array')
        name += '[' + match[2] + ']'
    return dict(kind=label,operand=name,x=x,y=y)


def expression(cur, node, pointer, decoder):
    owners = [item for item in children(cur, node) if item[0] == pointer]
    if len(owners) != 1 or owners[0][1:3] not in ((0x7d3, 9), (0x7d3, 10)) or len(owners[0][3]) != 52:
        raise ValueError('Transition or action expression does not match its owned record')
    index = struct.unpack_from('<I', owners[0][3], 36)[0]
    indices = level(cur, [pointer], 0x7d2, 0, None)
    if len(indices) != 1 or indices[0][0] != index:
        raise ValueError('Missing or ambiguous graphical ST source index')
    return decoder.decode_condition_index(pointer, index)


def step_action(cur, routine, step, raw, decoder):
    groups = level(cur, [step], 0x3ec, 0, None)
    if len(groups) != 1 or groups[0][0] != struct.unpack_from('<I', raw, 56)[0]:
        raise ValueError('SFC action collection does not match its step')
    group, record = groups[0]
    actions = children(cur, group)
    if not actions and record[24:] == bytes(2):
        return None
    if (len(actions) != 1 or len(record) != 30 or struct.unpack_from('<HI', record, 24) != (1, actions[0][0])
            or actions[0][1:3] != (0x3ed,1)):
        raise ValueError('Unsupported SFC action collection')
    oid, _, _, body = actions[0]
    fields = node_fields(cur, routine, 0x3ed, body)
    qualifier = ACTION_QUALIFIERS.get(struct.unpack_from('<I', body, 32)[0])
    if not qualifier:
        raise ValueError('Unsupported SFC action qualifier')
    fields['qualifier'] = qualifier
    fields['lines'] = expression(cur, oid, struct.unpack_from('<I', body, 44)[0], decoder)
    return fields


def selection_branch(cur, oid, kind, raw):
    diverge = kind == 0x3f9
    if (len(raw) != (40 if diverge else 36) or raw[24:28] != bytes(4)
            or (diverge and raw[36:] != struct.pack('<I', 1))):
        raise ValueError('Unsupported SFC selection branch settings')
    groups = children(cur, oid)
    pointer = struct.unpack_from('<I', raw, 32)[0]
    if len(groups) != 1 or groups[0][:3] != (pointer, 0x3f4, 0):
        raise ValueError('SFC leg collection does not belong to its branch')
    collection = groups[0][3]
    if len(collection) != 34 or struct.unpack_from('<H', collection, 24)[0] != 2:
        raise ValueError('Unsupported SFC leg collection extent')
    order = struct.unpack_from('<2I', collection, 26)
    legs = children(cur, pointer)
    if (len(set(order)) != 2 or set(order) != {leg[0] for leg in legs}
            or any((k, v, len(body)) != (0x3f5 if diverge else 0x3f6, 1, 32)
                   for _, k, v, body in legs)):
        raise ValueError('Missing, foreign or unsupported SFC leg')
    return dict(kind='Branch', label=struct.unpack_from('<I', raw, 20)[0],
                y=struct.unpack_from('<i', raw, 28)[0],
                diverge=diverge, legs=order, object_id=oid)


def inspect_chart(cur,routine,factory):
    out=[]
    decoder=None
    for sheet,raw in sheet_records(cur,routine,'SFC'):
        node_groups=level(cur,[sheet],7,0,24)
        wire_groups=level(cur,[sheet],9,1,24)
        if len(node_groups)!=1 or len(wire_groups)!=1:
            raise ValueError('Missing or ambiguous SFC collections')
        nodes={}
        for oid,kind,version,raw_node in children(cur,node_groups[0][0]):
            if kind in (0x3f9, 0x3fa) and version == 1:
                nodes[oid] = selection_branch(cur, oid, kind, raw_node)
                continue
            if kind not in SFC_NODES or version!=1:
                raise ValueError('Unsupported SFC node type or revision')
            fields=node_fields(cur,routine,kind,raw_node)
            positions = level(cur, [oid], 0x82, 1, 32)
            desc_id = struct.unpack_from('<I', raw_node, 36)[0]
            if len(positions) != 1 or positions[0][0] != desc_id:
                raise ValueError('Missing or ambiguous SFC description position')
            fields['desc_x'], fields['desc_y'] = struct.unpack_from('<ii', positions[0][1], 24)
            fields['label'] = struct.unpack_from('<I', raw_node, 20)[0]
            if kind == 0x3eb:
                if decoder is None:
                    decoder = factory()
                fields['mode'] = struct.unpack_from('<I', raw_node, 40)[0]
                fields['hide'] = struct.unpack_from('<I', raw_node, 32)[0]
                fields['action'] = step_action(cur, routine, oid, raw_node, decoder)
            if kind==0x3ee:
                if decoder is None:
                    decoder = factory()
                fields['condition_lines'] = expression(cur, oid, struct.unpack_from('<I', raw_node, 40)[0], decoder)
            nodes[oid]=dict(object_id=oid,**fields)
        sources = set(nodes)
        destinations = set(nodes)
        leg_ids = set()
        for oid, branch in nodes.items():
            if branch['kind'] != 'Branch':
                continue
            legs = set(branch['legs'])
            if legs & (nodes.keys() | leg_ids):
                raise ValueError('Ambiguous SFC leg identity')
            leg_ids.update(legs)
            if branch['diverge']:
                sources.remove(oid)
                sources.update(legs)
            else:
                destinations.remove(oid)
                destinations.update(legs)
        links=[]
        for _,kind,version,b in children(cur,wire_groups[0][0]):
            if (kind,version,len(b))!=(0x3ef,7,44):
                raise ValueError('Unsupported SFC link layout')
            a,bp=struct.unpack_from('<I4xI',b,24)
            if a not in sources or bp not in destinations:
                raise ValueError('SFC link crosses a sheet boundary')
            if struct.unpack_from('<I', b, 28)[0] != 1 or struct.unpack_from('<I', b, 36)[0] != 0:
                raise ValueError('Unsupported SFC link endpoints')
            links.append(dict(source=a,destination=bp,label=struct.unpack_from('<I', b, 20)[0]))
        from acd.l5x.fbd_text import sheet_text
        text_issue = None
        try:
            missing = []
            boxes, attachments = sheet_text(cur, routine, sheet, nodes, issues=missing)
            text_issue = '. '.join(missing) or None
        except ValueError as exc:
            boxes, attachments = [], []
            text_issue = str(exc)
        out.append(dict(boxes=boxes, attachments=attachments, text_issue=text_issue, number=struct.unpack_from('<I',raw,40)[0],nodes=list(nodes.values()),links=links))
    if not out or len({s['number'] for s in out})!=len(out):
        raise ValueError('Missing or ambiguous SFC sheets')
    return sorted(out,key=lambda s:s['number'])


def routine_names(cur, routine):
    from acd.l5x.sfc_names import naming_fields
    from acd.record.rx import RxGeneric
    raw, = cur.execute("SELECT record FROM comps WHERE object_id=? AND record_type!=512",
                       (routine,)).fetchone()
    rx = RxGeneric.from_bytes(raw)
    names = [bytes(a.value) for a in rx.extended_records if a.attribute_id == 0x12d]
    if len(names) == 1:
        return naming_fields(names[0])
    if names or rx.count_record != len(rx.extended_records) + 1:
        return {}
    # A bounded UTF-16 terminator in every 82-byte slot proves the name.
    # The final four bytes of storage may be outside the compatibility slice.
    start = 82 + sum(8 + a.len_value for a in rx.extended_records)
    if raw[start:start + 8] == struct.pack("<II", 0x12d, 328):
        supplied = raw[start + 8:]
        if len(supplied) in (324, 328):
            return naming_fields(supplied[:324])
    return {}


def ordered_chart_nodes(nodes):
    from acd.l5x.graphic_export import ordered

    steps = [node for node in nodes if node['kind'] == 'Step']
    marked = [step for step in steps if step['mode'] == 0x12]
    # Every supported chart puts the marked step uniquely uppermost. A chart
    # contradicting that observation needs an independent reference.
    confirmed = (len(marked) == 1 and all(step['mode'] in (0x11, 0x12) for step in steps)
                 and all(marked[0]['y'] < step['y'] for step in steps if step is not marked[0]))

    numbered = []
    by_label = ordered(nodes)
    for kind in ('Step', 'Transition', 'Stop', 'Branch'):
        group = [node for node in by_label if node['kind'] == kind]
        names = [node.get('operand') for node in group]
        if (kind in ('Step', 'Transition') and all(isinstance(n, str) and n.isascii() for n in names)
                and len(set(names)) == len(names)):
            # Keep the established source order when the initial designation
            # and ordinal operand order would give different first steps.
            if kind == 'Transition' or (confirmed and marked[0]['operand'] == min(names)):
                group.sort(key=lambda node: node['operand'])
        if kind == 'Step' and confirmed:
            group.sort(key=lambda node: node['mode'] != 0x12)
        numbered.extend(group)
    return numbered, confirmed


def chart_xml(cur, routine, factory, paper):
    from acd.l5x.graphic_export import append_notes, cdata, element, ordered
    sheets = inspect_chart(cur, routine, factory)
    if len(sheets) != 1:
        raise ValueError("Unsupported multi-sheet SFC layout")
    sheet = sheets[0]
    ids = {}
    content = []
    next_id = 0
    # Studio assigns action IDs immediately after the owning step and then
    # assigns IDs to the remaining node classes.
    nodes, confirmed = ordered_chart_nodes(sheet["nodes"])
    for node in nodes:
        oid = node["object_id"]
        ids[oid] = next_id
        next_id += 1
        if node['kind'] == 'Branch':
            attrs = dict(ID=ids[oid], Y=node['y'], BranchType='Selection',
                         BranchFlow='Diverge' if node['diverge'] else 'Converge')
            if node['diverge']:
                attrs['Priority'] = 'Default'
            body = []
            for leg in node['legs']:
                ids[leg] = next_id
                body.append(element('Leg', dict(ID=next_id)))
                next_id += 1
            content.append(element('Branch', attrs, body))
            continue
        attrs = dict(ID=ids[oid], X=node["x"], Y=node["y"], Operand=node["operand"],
                     DescX=node["desc_x"], DescY=node["desc_y"])
        if node['kind'] == 'Step':
            if confirmed:
                attrs['InitialStep'] = str(node['mode'] == 0x12).lower()
            if node['hide'] in (0, 1):
                attrs['HideDesc'] = str(bool(node['hide'])).lower()
        body = None
        if node.get('action'):
            action = node['action']
            lines = [element('Line', {'Number': number}, [cdata(text)]) for number,text in action['lines']]
            body = [element('Action', dict(ID=next_id, Operand=action['operand'], Qualifier=action['qualifier']),
                            [element('Body', {}, [element('STContent', {}, lines)])])]
            next_id += 1
        if node["kind"] == "Transition":
            lines = [element("Line", {"Number": num}, [cdata(line)])
                     for num, line in node["condition_lines"]]
            body = [element("Condition", {}, [element("STContent", {}, lines)])]
        content.append(element(node["kind"], attrs, body))
    endpoints = [(ids[link["source"]], ids[link["destination"]]) for link in ordered(sheet["links"])]
    for source, destination in sorted(endpoints):
        content.append(element("DirectedLink", dict(FromID=source, ToID=destination)))
    append_notes(content, ids, next_id, sheet["boxes"], sheet["attachments"], chart_notes=True)
    result = element("SFCContent", {**paper, **routine_names(cur, routine)}, content or None)
    issues = [sheet['text_issue']] if sheet['text_issue'] else []
    if not confirmed:
        issues.append('Missing, conflicting or unsupported SFC initial-step evidence')
    return result, '. '.join(issues) or None
