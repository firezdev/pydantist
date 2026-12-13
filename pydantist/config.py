from dataclasses import dataclass, fields, replace
from typing import Annotated, Any, Self


@dataclass(frozen=True, kw_only=True)
class Config:
    forbid_extra: bool | None = None
    strict: bool | None = None
    strict_allow_subclasses: bool | None = None

    def __or__(self, other: Self) -> Self:
        return replace(
            self,
            **{
                f.name: v
                for f in fields(other)
                if (v := getattr(other, f.name)) is not None
            }
        )


@dataclass(frozen=True)
class FieldConfig:
    alias: str | None = None


MISSING = object()


@dataclass(frozen=True)
class Field:
    name: str
    key: str
    type: Any
    config: Config
    default: Any = MISSING


DEFAULT_CONFIG = Config(forbid_extra=False, strict=False, strict_allow_subclasses=False)

A = Annotated
