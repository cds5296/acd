"""Order an owned physical topology by parent port and upstream attachment address."""
from collections import defaultdict
from ipaddress import IPv4Address


def attachment(module, parent):
    directions = getattr(module, '_profile_directions', {})
    upstream = [pid for pid, enabled in directions.items() if enabled]
    if len(upstream) != 1:
        raise ValueError('Missing or ambiguous upstream port on ' + module.name)
    port = module._physical_profile.ports[upstream[0]]
    parent_port = parent._physical_profile.ports.get(module.parent_mod_port_id)
    if parent_port is None or parent_port.kind != port.kind or not port.address:
        raise ValueError('Unverified parent port or attachment address on ' + module.name)
    if port.kind == 'EN':
        address = int(IPv4Address(port.address))
    elif port.address.isascii() and port.address.isdecimal():
        address = int(port.address)
    else:
        raise ValueError('Unverified physical attachment address on ' + module.name)
    return module.parent_mod_port_id, address


def order_modules(modules):
    """Return the source order only after validating every parent and sibling."""
    named = [module for module in modules if module.name != '?']
    by_name = {module.name: module for module in named}
    roots = [module for module in named if module.parent_module == module.name]
    if len(by_name) != len(named) or len(roots) != 1:
        raise ValueError('Missing or ambiguous root or duplicate module name')
    children = defaultdict(dict)
    for module in modules:
        if module is roots[0]:
            continue
        parent = by_name.get(module.parent_module)
        if parent is None:
            raise ValueError('Unknown parent of ' + module.name)
        siblings = children[parent.name]
        key = attachment(module, parent)
        if key in siblings:
            raise ValueError('Duplicate sibling attachment under ' + parent.name)
        siblings[key] = module
    ordered, pending = [], roots.copy()
    while pending:
        module = pending.pop()
        ordered.append(module)
        siblings = children[module.name]
        pending.extend(siblings[key] for key in sorted(siblings, reverse=True))
    if len(ordered) != len(modules):
        raise ValueError('Disconnected or cyclic module topology')
    return ordered
