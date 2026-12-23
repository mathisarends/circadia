class HomeRejectedError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class PreviewNotHeldError(Exception):
    pass


class DeviceNotFoundError(Exception):
    pass
