import importlib

from edge_pkg.impl import worker


def via_getattr():
    attribute = "__name__"
    return getattr(worker, attribute)()  # getattr: no target inference -> unresolved


def via_dynamic_import():
    module = importlib.import_module("edge_pkg.impl")
    return module.worker("dyn")  # data-flow is not tracked -> honest unresolved


def builtin_call():
    return len("sample")  # builtins may be external (builtins.len), never internal


class Wrapper:
    def method(self):
        def inner(self):
            return self.report()  # self here is only a parameter of inner

        return inner(None)
