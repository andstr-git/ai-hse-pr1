def deco(func):
    return func


def make_deco():
    return deco


@deco
def plain(value):
    return value


@deco(make_deco())
def decorated(value):
    return value
