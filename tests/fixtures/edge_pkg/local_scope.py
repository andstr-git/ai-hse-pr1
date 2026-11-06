import edge_pkg.impl  # noqa: F401 - needed to check that a function-local import does not leak


def local_import():
    from edge_pkg.impl import worker

    return worker("local")  # a function-local import binds the name correctly


def no_leak():
    return worker(1)  # noqa: F821 - the local import is invisible outside: unresolved


def with_read(path):
    with open(path) as handle:
        return handle.read()  # a `with`-as target is a local name -> unresolved


def except_read():
    try:
        pass
    except ValueError as err:
        return err.report()  # an `except`-as target is a local name -> unresolved
    return None


def loop_call(items):
    for worker in items:
        worker()  # a for-loop target is a local name -> unresolved
