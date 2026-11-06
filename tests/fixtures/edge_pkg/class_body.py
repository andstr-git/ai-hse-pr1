from edge_pkg.impl import worker


def module_call():
    return 0


boot = module_call()  # the call belongs to the module: callers lists the module


class Gate:
    guard = worker("gate")  # the call belongs to the class body: callers lists Gate
