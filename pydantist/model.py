from functools import cache
from json import loads
from typing import Annotated, Any, ClassVar, Self, get_args, get_origin, get_type_hints

from pydantist import _native
from pydantist.config import DEFAULT_CONFIG, Config, Field, FieldConfig
from pydantist.exceptions import ExtraFieldError, MissingFieldError
from pydantist.format import allow_inherit, format_value, register


class DantistModel:
    pydantist_config: ClassVar[Config]

    def __init_subclass__(cls, config: Config | None = None, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # own from_dict per model: rust backend replaces it with the compiled validator, and a subclass must not inherit its parent's one
        if _native.AVAILABLE and "from_dict" not in cls.__dict__:
            type.__setattr__(cls, "from_dict", classmethod(_native.lazy_from_dict))

        mro_config = Config()
        for base in reversed(cls.__mro__[1:]):
            if parent_config := base.__dict__.get("pydantist_config"):
                mro_config = mro_config | parent_config

        cls.pydantist_config = mro_config | (config or Config())

    @classmethod
    @cache
    def _fields(cls) -> tuple[Field, ...]:
        fields = []
        hints = get_type_hints(cls, include_extras=True)

        for name, typ in hints.items():
            origin = get_origin(typ)

            if origin is ClassVar:
                continue

            elif origin is Annotated:
                typ, *meta = get_args(typ)
                field: FieldConfig | None = next(
                    (m for m in meta if isinstance(m, FieldConfig)), None
                )
                config: Config | None = next(
                    (m for m in meta if isinstance(m, Config)), None
                )
                fields.append(
                    Field(
                        name,
                        (field.alias if field else None) or name,
                        typ,
                        (DEFAULT_CONFIG | cls.pydantist_config | config)
                        if config
                        else (DEFAULT_CONFIG | cls.pydantist_config)
                    )
                )

            else:
                fields.append(
                    Field(name, name, typ, DEFAULT_CONFIG | cls.pydantist_config)
                )

        return tuple(fields)

    @classmethod
    @cache
    def _config(cls) -> Config:
        return DEFAULT_CONFIG | cls.pydantist_config

    @classmethod
    @cache
    def _keys(cls) -> frozenset[str]:
        return frozenset(f.key for f in cls._fields())

    @classmethod
    def from_dict(cls, data: dict) -> Self:
        if cls._config().forbid_extra:
            keys = cls._keys()
            if extra := [k for k in data if k not in keys]:
                raise ExtraFieldError(extra)

        instance = cls.__new__(cls)

        for field in instance._fields():
            if field.key not in data:
                raise MissingFieldError(field)
            setattr(
                instance,
                field.name,
                format_value(data[field.key], field.type, field.config)
            )

        return instance

    @classmethod
    def from_json(cls, data: str | bytes) -> Self:
        if _native.AVAILABLE:
            # Parsed and validated in Rust, without building Python dicts first
            return _native.resolve(cls).validate_json(data)
        return cls.from_dict(loads(data))


def register_model_converters():
    register(dict, DantistModel, lambda x, dst: dst.from_dict(x))
    register(str, DantistModel, lambda x, dst: dst.from_json(x))
    register(bytes, DantistModel, lambda x, dst: dst.from_json(x))
    allow_inherit(DantistModel)
