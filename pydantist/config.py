from dataclasses import dataclass, fields, replace
from typing import Annotated, Any, Callable, Self


@dataclass(frozen=True)
class _BaseConfig:
    def __or__(self, other: Self) -> Self:
        return replace(
            self,
            **{
                f.name: v
                for f in fields(other)
                if (v := getattr(other, f.name)) is not None
            }
        )


@dataclass(frozen=True, kw_only=True)
class Config(_BaseConfig):
    forbid_extra: bool | None = None
    strict: bool | None = None
    strict_allow_subclasses: bool | None = None
    auto_field_factory: bool | None = None
    alias_factory: Callable[[str], str] | None = None


@dataclass(frozen=True)
class FieldConfig(_BaseConfig):
    alias: str | None = None
    default_factory: Callable | None = None


MISSING = object()


@dataclass(frozen=True)
class Field:
    name: str
    key: str
    type: Any
    config: Config
    default: Any = MISSING
    default_factory: Callable | None = None


DEFAULT_CONFIG = Config(
    forbid_extra=False,
    strict=False,
    strict_allow_subclasses=False,
    auto_field_factory=True
)

A = Annotated
