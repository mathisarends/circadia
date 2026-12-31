class UnknownRoomError(Exception):
    pass


class HeatingUnavailableError(Exception):
    pass


class InvalidHeatingRequestError(Exception):
    pass


class UnavailableError(Exception):
    pass


class ReadOnlyError(Exception):
    pass
