"""Ordered ST source from Nameless.Dat, adapted from hutcheb/acd PRs 58/68.

Follow routine -> descriptor -> aspect -> source index -> line records. Index
order, not database insertion order, determines source order. Unlike the upstream
decoder, require the counted source-index layout and retain unreadable line
positions in diagnostics. Resolve module-reference tags through scoped source links
to a module in the same controller; never rewrite names by prefix.

Upstream: https://github.com/hutcheb/acd/pull/58 and /pull/68 (Apache-2.0).
"""
import re
import struct
from collections import defaultdict

from acd.l5x.module_references import resolve


_REFERENCE = re.compile(r"@([0-9a-fA-F]{1,8})@")
_ILLEGAL_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _decode_line_text(record):
    """Read a bounded short or extended UTF-16 code-unit count.

    Validate the entire payload: an unsupported length encoding must be reported
    rather than quietly returning a truncated line. Empty strings are real lines.
    """
    offset = record.find(b"\xff\xfe\xff")
    if offset < 0 or offset + 4 > len(record):
        raise ValueError("missing ST text header")
    length = record[offset + 3]
    payload = record[offset + 4:]
    if length == 0xff and len(payload) != 2 * length and len(payload) >= 2:
        wide_length, = struct.unpack_from('<H', payload)
        if 0xff <= wide_length < 0xffff:
            length, payload = wide_length, payload[2:]
    if len(payload) != length * 2:
        raise ValueError("ST text length mismatch or unsupported length encoding")
    text = payload.decode("utf-16-le")
    if _ILLEGAL_XML.search(text):
        raise ValueError("ST text contains an XML-illegal character")
    return text


class STDecoder:
    def __init__(self, exporter):
        cur = exporter._cur
        cur.execute("SELECT object_id, parent_id, record FROM nameless ORDER BY rowid")
        self._records = {}
        self._children = defaultdict(list)
        self._duplicates = set()
        self._parents = {}
        for oid, parent, raw in cur.fetchall():
            if oid in self._records:
                self._duplicates.add(oid)
            self._records[oid] = bytes(raw)
            self._children[parent].append(oid)
            self._parents[oid] = parent

        cur.execute("SELECT object_id, parent_id, comp_name, record FROM comps")
        self._comps = {oid: (parent, name, bytes(raw))
                       for oid, parent, name, raw in cur.fetchall()}
        self._names = dict(exporter._id_to_name)
        self._bad_references = getattr(exporter, '_module_reference_issues', None)
        self._modules = getattr(exporter, '_direct_io_modules', None)
        if self._modules is None or self._bad_references is None:
            self._modules = {}
            self._bad_references = resolve(cur, self._names, self._modules)
        self._controllers = {owner for owner, _ in self._modules.values()}
        self._conflicts = set()
        if cur.execute("SELECT 1 FROM sqlite_temp_master WHERE name='ambiguous_operand_ids'").fetchone():
            self._conflicts.update(oid for oid, in cur.execute("SELECT object_id FROM ambiguous_operand_ids"))
        self.diagnostics = {}
        self._cache = {}

    def _index(self, oid):
        raw = self._records[oid]
        # Source index record type 0x07D2, followed by ffffffff, u16 count,
        # then count little-endian u32 line IDs. The upstream byte-22 walk
        # incidentally skipped the count as an unknown ID; read it explicitly.
        if (len(raw) < 26 or struct.unpack_from("<H", raw, 16)[0] != 0x07D2
                or raw[20:24] != b"\xff" * 4):
            return None
        count = struct.unpack_from("<H", raw, 24)[0]
        if len(raw) != 26 + 4 * count:
            raise ValueError("ST source index length/count mismatch")
        return [struct.unpack_from("<I", raw, pos)[0]
                for pos in range(26, len(raw), 4)]

    def _source_controller(self, oid):
        seen = set()
        while oid and oid not in seen and oid not in self._duplicates:
            if oid in self._controllers:
                return oid
            seen.add(oid)
            if oid in self._parents:
                parent = self._parents[oid]
                if oid in self._comps and self._comps[oid][0] != parent:
                    break
            elif oid in self._comps:
                parent = self._comps[oid][0]
            else:
                break
            oid = parent
        return None

    def _io_carrier(self, reference, controller):
        parent, name, raw = self._comps[reference]
        match = re.fullmatch(r'&([0-9a-fA-F]{8})(:(?:[0-9]+:)?[IO])', name)
        if not match or len(raw) < 82 or struct.unpack_from('<HH', raw, 8) != (63, 0x6b):
            return None
        target = int(match[1], 16)
        collection = self._comps.get(parent)
        module = self._modules.get(target)
        if (reference in self._conflicts or parent in self._conflicts or target in self._conflicts
                or struct.unpack_from('<I', raw, 70)[0] != reference
                or not collection or collection[:2] != (controller, 'RxTagCollection')
                or not module or module[0] != controller):
            return None
        return module[1] + match[2]

    def _decode_index(self, index, ids):
        lines, issues, seen = [], [], set()
        controller = self._source_controller(index)
        number = 0
        for oid in ids:
            # Repeated references to one source object are compiler artifacts;
            # distinct records with identical source text remain distinct lines.
            if oid in seen:
                continue
            seen.add(oid)
            try:
                if oid not in self._children.get(index, ()):
                    raise ValueError("ST index references a missing or non-child line record")
                if oid in self._duplicates:
                    raise ValueError("duplicate ST line object ID")
                text = _decode_line_text(self._records[oid])

                def resolve(match):
                    reference = int(match[1], 16)
                    name = self._names.get(reference)
                    if name and name.startswith('&') and reference in self._comps:
                        name = self._io_carrier(reference, controller)
                    if not name:
                        issues.append(dict(line_number=number, record_id=oid,
                                           reference_id=reference,
                                           reason=self._bad_references.get(
                                               reference, "unresolved ST object reference")))
                        return match[0]
                    return name

                lines.append((number, _REFERENCE.sub(resolve, text)))
            except (ValueError, UnicodeError) as exc:
                issues.append(dict(line_number=number, record_id=oid, reason=str(exc)))
            number += 1
        return lines, issues

    def decode_condition_index(self, owner, index):
        if (index in self._duplicates or owner in self._duplicates
                or index not in self._children.get(owner, ())):
            raise ValueError('Missing or ambiguous condition index')
        ids = self._index(index)
        if ids is None or any(i in self._duplicates for i in ids):
            raise ValueError('Invalid or ambiguous condition line identity')
        lines, issues = self._decode_index(index, ids)
        if issues:
            raise ValueError('Incomplete condition source or unresolved operand')
        return lines

    def decode_numbered(self, routine_id):
        """Return numbered lines, or None for an unreadable routine.

        diagnostics[routine_id] records omissions and unresolved references.
        A blank source line is (number, ''), not a missing line. Missing lines
        leave gaps in numbering, so subsequent source positions never shift.
        """
        if routine_id in self._cache:
            return self._cache[routine_id]
        candidates, malformed = [], []
        for desc in self._children.get(routine_id, ()):
            for aspect in self._children.get(desc, ()):
                for index in self._children.get(aspect, ()):
                    try:
                        ids = self._index(index)
                    except ValueError as exc:
                        malformed.append(dict(record_id=index, reason=str(exc)))
                        continue
                    if ids is not None:
                        lines, issues = self._decode_index(index, ids)
                        candidates.append((len(ids), lines, issues))
        if not candidates:
            lines = None
            issues = malformed or [dict(reason="no supported ST source index")]
        else:
            # Empty sibling aspects are common. Prefer the aspect with the most
            # source entries, including unreadable entries (not the most successes).
            candidates.sort(key=lambda c: c[0], reverse=True)
            _count, lines, issues = candidates[0]
            issues = list(issues) + malformed
            if any(c[0] == candidates[0][0] and c[1:] != candidates[0][1:]
                   for c in candidates[1:]):
                issues.append(dict(reason="ambiguous ST source aspects"))
        self.diagnostics[routine_id] = issues
        self._cache[routine_id] = lines
        return lines

    def decode(self, routine_id):
        """Compatible upstream API: return ordered strings or None."""
        lines = self.decode_numbered(routine_id)
        return None if lines is None else [text for _number, text in lines]

    def all_routines(self):
        """Compatible discovery API, preserving diagnostics for unreadable data."""
        out = []
        for oid, (_parent, name, _raw) in self._comps.items():
            if oid in self._children:
                lines = self.decode(oid)
                if lines is not None:
                    out.append((name, oid, lines))
        return sorted(out, key=lambda item: item[0])
