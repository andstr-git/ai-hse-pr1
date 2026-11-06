from edge_pkg.impl import worker

apply_worker = lambda value: worker(value)  # noqa: E731 - lambdas create no symbols
