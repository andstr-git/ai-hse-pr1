def pick(flag):
    if flag:

        def run():
            return "yes"

    else:

        def run():
            return "no"

    return run()  # the same name is defined twice: both definitions are indexed
