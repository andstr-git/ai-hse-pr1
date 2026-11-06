def worker(value):
    return value


def make():
    return Handler()  # rule: a class is called -> the class itself, not __init__


class Handler:
    def step(self):
        return 1

    def run(self):
        return self.step()  # rule: self.method() of the same class

    @classmethod
    def spawn(cls):
        return cls.announce()  # cls.method() dispatch stays unresolved


class Derived(Handler):
    def run(self):
        # base-class method dispatch and super() are not required:
        # both calls must stay unresolved, with no false edges
        return super().step()

    def fail(self):
        return self.missing()  # not defined in class -> unresolved


class Deep:
    def outer(self):
        def inner():
            return self.step()  # self captured from the enclosing method

        return inner()

    def step(self):
        return 2
