def probe(value):
    return value


def free_name(command):
    match command:
        case "yes":
            return probe(1)  # the name is free here: the mandatory edge works


def dispatch(command):
    match command:
        case [probe]:
            # a pattern capture shadows the module name for the whole function:
            # honest unresolved, no false edge to probe
            return probe(2)
        case [*rest]:
            return rest()  # captures too: unknown names -> unresolved
