from functools import cache
from json import loads
from typing import Any, Self, get_type_hints

from pydantist import _native
from pydantist.exceptions import MissingFieldError
from pydantist.format import format_value, register


class DantistModel:
    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # own from_dict per model: rust backend replaces it with the compiled validator, and a subclass must not inherit its parent's one
        if _native.AVAILABLE and "from_dict" not in cls.__dict__:
            type.__setattr__(cls, "from_dict", classmethod(_native.lazy_from_dict))

    @classmethod
    @cache
    def _type_hints(cls) -> dict:
        return get_type_hints(cls)

    @classmethod
    def from_dict(cls, data: dict) -> Self:
        instance = cls.__new__(cls)

        for attribute, type in instance._type_hints().items():
            if attribute not in data:
                raise MissingFieldError(attribute)
            setattr(instance, attribute, format_value(data[attribute], type))

        return instance

    @classmethod
    def from_json(cls, data: str | bytes) -> Self:
        if _native.AVAILABLE:
            # Parsed and validated in Rust, without building Python dicts first
            return _native.resolve(cls).validate_json(data)
        return cls.from_dict(loads(data))


def register_model_converters():
    register(dict, DantistModel, lambda x, dst: dst.from_dict(x), subclasses=True)
    register(str, DantistModel, lambda x, dst: dst.from_json(x), subclasses=True)
    register(bytes, DantistModel, lambda x, dst: dst.from_json(x), subclasses=True)
