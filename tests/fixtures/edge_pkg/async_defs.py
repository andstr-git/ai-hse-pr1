async def fetch(value):
    return value


class AsyncClient:
    async def send(self, value):
        return self.prepare(value)  # self.method() in an async method

    def prepare(self, value):
        return value


async def outer():
    async def inner():
        return 1

    await fetch("bob")
    return await inner()
