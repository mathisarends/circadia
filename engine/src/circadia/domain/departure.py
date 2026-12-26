class Departure:
    def __init__(self, after_seconds: float) -> None:
        self._after_seconds = after_seconds
        self._seen_home = False
        self._due: float | None = None

    def confirmed(self, now: float, *, home: bool | None) -> bool:
        if home is not False:
            self._due = None
            if home:
                self._seen_home = True
            return False
        if not self._seen_home:
            return False
        if self._due is None:
            self._due = now + self._after_seconds
        if now < self._due:
            return False
        self._seen_home = False
        self._due = None
        return True
