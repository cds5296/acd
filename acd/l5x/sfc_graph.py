"""Recover SFC source graph evidence without inventing step or transition settings."""
import re
import struct
from acd.l5x.fbd_graph import children, level, sheet_records


SFC_NODES = {0x3eb: ('Step',60), 0x3ee: ('Transition',44), 0x3fd: ('Stop',40)}


def node_fields(cursor, routine, kind, raw):
    label,start = SFC_NODES[kind]
    if len(raw)!=start+24 or raw[start:start+4]!=bytes.fromhex('ff fe ff 0a'):
        raise ValueError('Unsupported SFC operand extent')
    match=re.fullmatch(r'@([0-9a-fA-F]{8})@',raw[start+4:].decode('utf-16-le'))
    if match is None:
        raise ValueError('Unsupported SFC operand reference')
    target=int(match[1],16)
    names=cursor.execute("SELECT t.comp_name FROM comps t JOIN comps tc ON tc.object_id=t.parent_id "
        "JOIN comps r ON r.object_id=? JOIN comps rc ON rc.object_id=r.parent_id "
        "WHERE t.object_id=? AND t.record_type!=512 AND tc.record_type!=512 AND tc.comp_name='RxTagCollection' "
        "AND (tc.parent_id=rc.parent_id OR tc.parent_id IN "
        "(SELECT object_id FROM comps WHERE parent_id=0 AND record_type=256))",(routine,target)).fetchall()
    if len(names)!=1:
        raise ValueError('Unresolved SFC operand scope')
    x,y=struct.unpack_from('<ii',raw,24)
    return dict(kind=label,operand=names[0][0],x=x,y=y)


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
                actions = level(cur, [oid], 0x3ec, 0, 26)
                if len(actions) != 1 or actions[0][1][24:] != bytes(2) or children(cur, actions[0][0]):
                    raise ValueError('Unsupported SFC action or qualifier layout')
            if kind==0x3ee:
                owners=level(cur,[oid],0x7d3,10,None)
                if len(owners)!=1:
                    raise ValueError('Missing or ambiguous transition expression')
                owner, condition = owners[0]
                if owner != struct.unpack_from('<I', raw_node, 40)[0] or len(condition) != 52:
                    raise ValueError('Transition expression does not match its owned record')
                indices=level(cur,[owner],0x7d2,0,None)
                if len(indices)!=1:
                    raise ValueError('Missing or ambiguous transition source index')
                if indices[0][0] != struct.unpack_from('<I', condition, 36)[0]:
                    raise ValueError('Transition condition source index does not match its owner')
                if decoder is None:
                    decoder=factory()
                fields['condition_lines']=decoder.decode_condition_index(owner,indices[0][0])
            nodes[oid]=dict(object_id=oid,**fields)
        links=[]
        for _,kind,version,b in children(cur,wire_groups[0][0]):
            if (kind,version,len(b))!=(0x3ef,7,44):
                raise ValueError('Unsupported SFC link layout')
            a,bp=struct.unpack_from('<I4xI',b,24)
            if a not in nodes or bp not in nodes:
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


def chart_xml(cur, routine, factory, paper):
    from acd.l5x.graphic_export import append_notes, cdata, element, ordered
    sheets = inspect_chart(cur, routine, factory)
    if len(sheets) != 1:
        raise ValueError("Unsupported multi-sheet SFC layout")
    sheet = sheets[0]
    ids = {}
    content = []
    for node in ordered(sheet["nodes"]):
        oid = node["object_id"]
        ids[oid] = len(ids)
        attrs = dict(ID=ids[oid], X=node["x"], Y=node["y"], Operand=node["operand"],
                     DescX=node["desc_x"], DescY=node["desc_y"])
        body = None
        if node["kind"] == "Transition":
            lines = [element("Line", {"Number": num}, [cdata(line)])
                     for num, line in node["condition_lines"]]
            body = [element("Condition", {}, [element("STContent", {}, lines)])]
        content.append(element(node["kind"], attrs, body))
    for link in ordered(sheet["links"]):
        content.append(element("DirectedLink", dict(FromID=ids[link["source"]],
                                                    ToID=ids[link["destination"]])))
    append_notes(content, ids, len(ids), sheet["boxes"], sheet["attachments"])
    result = element("SFCContent", {**paper, **routine_names(cur, routine)}, content or None)
    return result, sheet['text_issue']
