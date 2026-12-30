from copy import deepcopy
from functools import cache, partial
from json import loads
from typing import (
    Annotated,
    Any,
    ClassVar,
    Self,
    final,
    get_args,
    get_origin,
    get_type_hints
)

from pydantist import UnparseableError, _native
from pydantist.config import DEFAULT_CONFIG, MISSING, Config, Field, FieldConfig
from pydantist.exceptions import ExtraFieldError, MissingFieldError
from pydantist.format import allow_inherit, format_value, register


class DantistModel:
    pydantist_config: ClassVar[Config] = Config()

    def __init_subclass__(cls, config: Config | None = None, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        _forbid_override(cls, "from_dict", "from_json")
        # own from_dict per model: rust backend replaces it with the compiled validator, and a subclass must not inherit its parent's one
        if _native.AVAILABLE:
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

            if typ is ClassVar or origin is ClassVar:
                continue

            config = cls._config()
            field_config = FieldConfig()
            if origin is Annotated:
                typ, *meta = get_args(typ)
                for m in meta:
                    if isinstance(m, Config):
                        config = config | m
                    elif isinstance(m, FieldConfig):
                        field_config = field_config | m

            default = cls._defaults().get(name, MISSING)
            default_factory = field_config.default_factory
            if (
                default_factory is None
                and config.auto_field_factory
                # a model instance is hashable but mutable, so it is copied as well
                and (
                    type(default).__hash__ is None or isinstance(default, DantistModel)
                )
            ):
                default_factory = partial(deepcopy, default)

            if default_factory is not None:
                default = MISSING

            if field_config.alias:
                key = field_config.alias
            elif config.alias_factory:
                key = config.alias_factory(name)
            else:
                key = name

            fields.append(Field(name, key, typ, config, default, default_factory))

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
    @cache
    def _defaults(cls) -> dict:
        d = {}
        for c in cls.__mro__[::-1]:
            d.update(c.__dict__)
        return {k: v for k, v in d.items() if not hasattr(type(v), "__get__")}

    @final
    @classmethod
    def from_dict(cls, data: dict) -> Self:
        if not isinstance(data, dict):
            raise UnparseableError(data, cls)

        if cls._config().forbid_extra:
            keys = cls._keys()
            if extra := [k for k in data if k not in keys]:
                raise ExtraFieldError(extra)

        instance = cls.__new__(cls)

        for field in instance._fields():
            if field.key not in data:
                if field.default is not MISSING:
                    continue
                if field.default_factory:
                    setattr(instance, field.name, field.default_factory())
                    continue
                raise MissingFieldError(field)
            setattr(
                instance,
                field.name,
                format_value(data[field.key], field.type, field.config)
            )

        return instance

    @final
    @classmethod
    def from_json(cls, data: str | bytes) -> Self:
        if _native.AVAILABLE:
            # parsed and validated in rust, without building Python dicts first
            return _native.resolve(cls).validate_json(data)
        return cls.from_dict(loads(data))

    def to_dict(self):
        if _native.AVAILABLE:
            return _native.dump(self)

        res = {}
        for field in self._fields():
            if (value := getattr(self, field.name, MISSING)) is MISSING:
                raise MissingFieldError(field)
            res[field.key] = unformat_value(value)
        return res


def _forbid_override(cls: type, *names: str) -> None:
    for name in names:
        # The nearest definition in the MRO must come from pydantist, not from the class or a mixin
        owner = next(c for c in cls.__mro__ if name in c.__dict__)
        if owner is cls or not issubclass(owner, DantistModel):
            raise TypeError(f"{cls.__name__}: {name} can't be overridden")


def _model2model(x: DantistModel, dst: type) -> DantistModel:
    if isinstance(x, dst):
        return x
    raise UnparseableError(x, dst)


def register_model_converters():
    register(dict, DantistModel, lambda x, dst: dst.from_dict(x))
    register(str, DantistModel, lambda x, dst: dst.from_json(x))
    register(bytes, DantistModel, lambda x, dst: dst.from_json(x))
    register(DantistModel, DantistModel, _model2model)
    allow_inherit(DantistModel)


def unformat_value(value):
    if isinstance(value, DantistModel):
        return value.to_dict()
    if isinstance(value, list):
        return [unformat_value(v) for v in value]
    if isinstance(value, dict):
        return {k: unformat_value(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return tuple(unformat_value(v) for v in value)
    if isinstance(value, (set, frozenset)):
        return type(value)(unformat_value(v) for v in value)
    return value
