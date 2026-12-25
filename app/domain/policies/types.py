from dataclasses import dataclass


@dataclass(frozen=True)
class Violation:
    code: str
    message: str