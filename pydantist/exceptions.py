from typing import Any

from pydantist.config import Field


class UnparseableError(ValueError):
    def __init__(self, src: Any, typ: Any):
        self.src = src
        self.typ = typ

    def __str__(self):
        return f"Unable to parse {self.src!r} as {self.typ.__name__ if isinstance(self.typ, type) else str(self.typ)}"


class StrictError(UnparseableError):
    def __str__(self):
        return f"{super().__str__()} (conversions are disabled by strict mode)"


class MissingFieldError(KeyError):
    def __init__(self, field: Field):
        super().__init__(field)
        self.field = field

    def __str__(self) -> str:
        return f"Missing required field {self.field.key!r}"


class ExtraFieldError(KeyError):
    def __init__(self, fields: list[str]):
        super().__init__(fields)
        self.fields = fields

    def __str__(self) -> str:
        return f"Got unexpected extra fields: {', '.join(self.fields)}"
