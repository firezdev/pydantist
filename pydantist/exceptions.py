from typing import Any


class _Missing:
    def __repr__(self) -> str:
        return "<missing>"


# Passed as the value when a required field is absent
MISSING = _Missing()


class UnparseableError(ValueError):
    def __init__(self, src: Any, typ: Any):
        super().__init__(src, typ)
        self.src = src
        self.typ = typ
        self.path: tuple[str | int, ...] = ()

    def __str__(self) -> str:
        loc = ""
        for p in self.path:
            loc += f"[{p}]" if isinstance(p, int) else (f".{p}" if loc else str(p))
        name = self.typ.__name__ if isinstance(self.typ, type) else str(self.typ)
        msg = "field required" if self.src is MISSING else f"Unable to parse {self.src!r} as {name}"
        return f"{loc}: {msg}" if loc else msg
