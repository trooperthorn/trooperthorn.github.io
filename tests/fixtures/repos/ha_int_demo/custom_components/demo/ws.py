"""Demo websocket handlers."""


def owner_only(func):
    return func


@owner_only
def write_command():
    return "ok"


@owner_only
def read_command():
    return "ok"


def require_owner(user):
    return user == "owner"
