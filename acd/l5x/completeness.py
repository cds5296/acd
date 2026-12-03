"""Explicit fidelity results for exported content and unsupported configuration."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
import struct
import warnings


class IncompleteExportError(ValueError):
    pass


def source_issues(cursor, controller):
    """Inspect only source objects already selected as exported ordinary tags."""
    from acd.record.rx import RxGeneric, LegacyRxGeneric
    issues = []
    routes = {}
    for module in getattr(controller, 'modules', []):
        for tag_oid, module_oid, name, meta in getattr(module, '_linked_descriptors', []):
            routes.setdefault(tag_oid, []).append((module_oid, name, meta))
    for owner in [controller] + list(controller.programs):
        for tag in owner.tags:
            oid = getattr(tag, '_source_oid', None)
            if oid is None or tag.tag_type == 'Alias' or getattr(tag, '_l5x_exclude', False):
                continue
            rows = cursor.execute('SELECT record FROM comps WHERE object_id=? AND record_type!=512', (oid,)).fetchall()
            if len(rows) != 1:
                if rows:
                    issues.append(dict(code='ambiguous-tag-metadata', object_id=oid,
                                       owner=owner.name + '/' + tag.name, reason='Several live object records'))
                continue
            row = rows[0]
            try:
                parsed = RxGeneric.from_bytes(row[0])
            except Exception as exc:
                issues.append(dict(code='unreadable-tag-metadata', object_id=oid,
                                   owner=owner.name + '/' + tag.name, reason=type(exc).__name__))
                continue
            if isinstance(parsed, LegacyRxGeneric) or parsed.cip_type != 0x6B:
                continue
            attrs = {a.attribute_id: bytes(a.value) for a in parsed.extended_records}
            if any(sum(a.attribute_id == key for a in parsed.extended_records) > 1 for key in (0x6b, 0x66)):
                issues.append(dict(code='linked-tag-configuration', object_id=oid, owner=owner.name + '/' + tag.name,
                                   reason='Duplicate link reference attributes'))
                continue
            from acd.l5x.connection_identity import terminal_reference
            has_link = len(attrs.get(0x6b, b'')) == 4
            if not has_link and getattr(parsed, 'record_format_version', None) == 63 and terminal_reference(row[0], parsed, parsed.extended_records) == 0x6b:
                has_link = True
            # A local producer can omit the remote-module reference. In this
            # two-field form require its explicit link and unique connection
            # descriptor on the controller's root module.
            local_producer = (
                has_link and getattr(parsed, 'record_format_version', None) == 63 and parsed.count_record == 2
                and set(attrs) in ({1}, {1, 0x6b}) and len(attrs[1]) == 590
                and len(routes.get(oid, [])) == 1
                and any(module._record_oid == routes[oid][0][0] and module.parent_module == module.name
                        for module in controller.modules)
            )
            if has_link and (len(attrs.get(0x66, b'')) == 4 or local_producer):
                from acd.l5x.linked_tags import apply_descriptor
                try:
                    remote = None if local_producer else int.from_bytes(attrs[0x66], 'little')
                    reason = apply_descriptor(tag, routes.get(oid, []), remote)
                except (ValueError, struct.error) as exc:
                    reason = str(exc)
                issues.append(dict(code='linked-tag-configuration', object_id=oid,
                                   owner=owner.name + '/' + tag.name,
                                   reason=reason))
    return issues


@dataclass(frozen=True)
class ConversionResult:
    output: str
    diagnostics_path: str
    diagnostics: tuple

    @property
    def complete(self):
        return not self.diagnostics

    def __bool__(self):
        return self.complete


def assess(project):
    issues = []
    def add(code, owner, reason):
        issues.append(dict(code=code, owner=owner, reason=str(reason)))
    controller = project.controller
    for note in getattr(project, 'conversion_notes', []):
        add('decoder', 'Project', note)
    for owner in [controller] + list(controller.programs):
        for tag in owner.tags:
            if getattr(tag, '_alias_issue', None):
                add('alias-target', owner.name + '/' + tag.name, tag._alias_issue)
            if tag.tag_type != 'Alias' and not getattr(tag, '_l5x_exclude', False):
                problem = getattr(tag, '_value_problem', None)
                if problem or not (getattr(tag, '_value_xml', '') or getattr(tag, '_source_value_xml', '')):
                    add('tag-value', owner.name + '/' + tag.name, problem or 'Source value is not decoded')
            if getattr(tag, '_constant_issue', None):
                add('tag-constant', owner.name + '/' + tag.name, tag._constant_issue)
    for entry in getattr(controller, '_annotation_problems', []):
        issues.append(dict(code='tag-annotation', owner=controller.name, reason=entry[0], source=entry[1:]))
    for aoi in controller.aois:
        issues.extend(getattr(aoi, '_unreadable_routines', []))
        issues.extend(getattr(aoi, '_declaration_issues', []))
        pending = [] if getattr(aoi, 'cls', None) is not None else ['class']
        for attr in ('execute_prescan', 'execute_postscan', 'execute_enable_in_false'):
            if getattr(aoi, attr, None) is None:
                pending.append(attr)
        if pending:
            add('aoi-configuration', aoi.name, 'Unverified AOI settings: ' + ', '.join(pending))
    for entry in getattr(project, '_st_diagnostics', []):
        if 'reference_id' in entry:
            issues.append(dict(entry, code='st-reference'))
    reference_errors = {entry['object_id']: entry['reason']
                        for entry in getattr(project, '_reference_diagnostics', [])
                        if isinstance(entry, dict) and entry.get('code') == 'module-reference'}
    for program in controller.programs:
        if getattr(program, '_descriptor_problem', None):
            add('program-settings', program.name, program._descriptor_problem)
    owners = [('Program', p) for p in controller.programs] + [('AOI', a) for a in controller.aois]
    for scope, owner in owners:
        issues.extend(getattr(owner, '_documentation_issues', ()))
        for routine in owner.routines:
            for issue in getattr(routine, '_documentation_issues', ()):
                issues.append(dict(issue, owner=owner.name + '/' + routine.name))
            if getattr(routine, '_read_problem', None):
                add('unreadable-aoi-routine' if scope == 'AOI' else 'unreadable-routine', owner.name + '/' + routine.name, routine._read_problem)
            if getattr(routine, '_type_problem', None):
                add('inferred-routine-type', owner.name + '/' + routine.name, routine._type_problem)
            if routine.type not in ('RLL', 'ST'):
                add('routine-body', owner.name + '/' + routine.name, getattr(routine, '_graph_issue', 'Unsupported executable routine type ' + routine.type))
            for number, text in enumerate(routine.rungs):
                for token in re.findall(r'@([0-9A-Fa-f]+)@', text or ''):
                    oid = int(token, 16)
                    issues.append(dict(code='ladder-reference', scope=scope, owner=owner.name,
                                       routine=routine.name, rung_number=number, reference_id=oid,
                                       reason=reference_errors.get(oid, 'Unresolved object reference')))
    issues.extend(getattr(controller, '_visibility_issues', ()))
    issues.extend(getattr(controller, '_task_issues', []))
    issues.extend(getattr(project, '_rung_read_issues', []))
    issues.extend(getattr(controller, '_declaration_issues', ()))
    issues.extend(getattr(project, '_region_map_issues', ()))
    for obj in [controller] + list(controller.programs):
        for tag in obj.tags:
            if getattr(tag, '_link_problem', None):
                add('linked-tag-configuration', obj.name + '/' + tag.name, tag._link_problem)
    issues.extend(getattr(controller, '_module_issues', []))
    for module in controller.modules:
        if getattr(module, 'inhibited', False) is None:
            add('module-inhibition', module.name, 'Unsupported module inhibition layout')
        if hasattr(module, '_build_ports_xml'):
            module._build_ports_xml()  # Discover missing configured sizes before writing.
        if getattr(module, '_profile_problem', None):
            add('module-profile', module.name, module._profile_problem)
        if getattr(getattr(module, '_physical_profile', None), 'bounded_prefix', False):
            add('module-profile-boundary', module.name,
                'Complete child elements recovered; enclosing XML delimiter is outside the supplied value')
        if module.catalog_number.startswith('CIP-') or not module.catalog_number:
            add('catalog', module.name, 'Module catalog identity is unresolved')
        if not getattr(module, '_ekey_state', None):
            add('keying', module.name, 'Module electronic keying is unresolved')
        for port_id in getattr(module, '_missing_slot_ports', []):
            issues.append(dict(code='module-port-address', owner=module.name, port_id=port_id,
                               reason='No source slot address for physical port'))
        if getattr(module, '_bus_size_problem', None):
            add('module-bus', module.name, module._bus_size_problem)
        for attr in ('_safety_network_problem', '_port_network_problem'):
            problem = getattr(module, attr, None)
            if problem:
                add('module-safety-network', module.name, problem)
        issues.extend(getattr(module, '_connection_issues', ()))
        issues.extend(getattr(module, '_rack_issues', ()))
        if getattr(module, '_connections', []):
            add('module-configuration', module.name, 'Connection and I/O configuration are not fully decoded')
    for reason in getattr(controller, '_skipped_tags', []):
        add('skipped-tag', controller.name, reason)
    for reason in getattr(controller, '_safety_map_issues', []):
        add('safety-reference', controller.name, reason)
    for reason in getattr(controller, '_metadata_problems', []):
        add('controller-metadata', controller.name, reason)
    for reason in getattr(project, '_reference_diagnostics', []):
        if isinstance(reason, dict):
            record = dict(reason)
            record.setdefault('code', 'reference')
            record.setdefault('owner', controller.name)
            issues.append(record)
        else:
            add('reference', controller.name, reason)
    # These sections currently have schema placeholders, not verified source decoders.
    add('controller-configuration', controller.name,
        'Clock, security, redundancy, synchronization and safety configuration are not fully decoded')
    return tuple(issues)


def finish(project, destination, allow_incomplete):
    issues = assess(project)
    path = str(destination) + '.diagnostics.json'
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(dict(complete=not issues, issues=issues), indent=2), encoding='utf-8')
    if issues and not allow_incomplete:
        raise IncompleteExportError('Conversion is incomplete; see ' + path)
    if issues:
        warnings.warn('Incomplete L5X export: ' + str(len(issues)) + ' diagnostics; see ' + path, RuntimeWarning, stacklevel=2)
    return ConversionResult(str(destination), path, issues)
