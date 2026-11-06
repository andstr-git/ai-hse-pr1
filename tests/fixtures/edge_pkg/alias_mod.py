import edge_pkg.impl as impl_alias


def via_aliased_module(value):
    return impl_alias.worker(value)  # rule: `import module as alias` + attribute
