from enum import StrEnum


class Permission(StrEnum):
    READ = "read"
    CONTROL = "control"
    PEOPLE = "people"
    OBSERVE = "observe"
