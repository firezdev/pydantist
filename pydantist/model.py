from copy import deepcopy
from functools import cache, partial
from json import loads
from typing import Annotated, Any, ClassVar, Self, get_args, get_origin, get_type_hints

from pydantist import UnparseableError, _native
from pydantist.config import DEFAULT_CONFIG, MISSING, Config, Field, FieldConfig
from pydantist.exceptions import ExtraFieldError, MissingFieldError
from pydantist.format import allow_inherit, format_value, register


class DantistModel:
    pydantist_config: ClassVar[Config] = Config()
    # from_dict is defined by the user in this class, a parent or a mixin
    _custom_from_dict: ClassVar[bool] = False

    def __init_subclass__(cls, config: Config | None = None, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        type.__setattr__(cls, "_custom_from_dict", _has_custom_from_dict(cls))
        # own from_dict per model: rust backend replaces it with the compiled validator, and a subclass must not inherit its parent's one
        if _native.AVAILABLE and not cls._custom_from_dict:
            type.__setattr__(cls, "from_dict", classmethod(_native.lazy_from_dict))

        if cls._custom_from_dict:
            # super().from_dict() must build cls: parent models keep the lazy classmethod instead of their own validator
            for base in cls.__mro__[1:]:
                if (
                    issubclass(base, DantistModel)
                    and base is not DantistModel
                    and not base._custom_from_dict
                ):
                    type.__setattr__(base, "_keep_lazy_from_dict", True)
                    if _native.AVAILABLE:
                        type.__setattr__(
                            base, "from_dict", classmethod(_native.lazy_from_dict)
                        )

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
                and type(default).__hash__ is None
            ):
                default_factory = partial(deepcopy, default)

            if default_factory is not None:
                default = MISSING

            fields.append(
                Field(
                    name,
                    field_config.alias or name,
                    typ,
                    config,
                    default,
                    default_factory
                )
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
    @cache
    def _defaults(cls) -> dict:
        d = {}
        for c in cls.__mro__[::-1]:
            d.update(c.__dict__)
        return {k: v for k, v in d.items() if not hasattr(type(v), "__get__")}

    @classmethod
    def from_dict(cls, data: dict) -> Self:
        if _native.AVAILABLE:
            # reached only through super() from a user's from_dict
            return _native.resolve(cls).validate(data)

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

    @classmethod
    def from_json(cls, data: str | bytes) -> Self:
        if _native.AVAILABLE and not cls._custom_from_dict:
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


def _has_custom_from_dict(cls: type) -> bool:
    # The nearest from_dict in the MRO decides; the ones pydantist installs are marked False
    for c in cls.__mro__:
        if "from_dict" in c.__dict__:
            return c is not DantistModel and c.__dict__.get("_custom_from_dict", True)
    return False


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
    return value
