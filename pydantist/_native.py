from importlib import import_module
from json import loads
from os import environ
from sys import intern
from types import NoneType, UnionType
from typing import Any, ClassVar, Union, get_args, get_origin

from pydantist.exceptions import MissingFieldError, UnparseableError
from pydantist.format import _registry, format_value

rs: Any = None
if not environ.get("PYDANTIST_NO_RUST"):
    try:
        rs = import_module("rustdantist")
    except ImportError:
        pass
    else:
        # Spec format this module produces; an older or newer core is ignored
        if rs.SCHEMA_VERSION != 3:
            rs = None

AVAILABLE = rs is not None

# Types the Rust core converts by itself, with the same rules as converters.py
_SCALARS = {
    str: "K_STR",
    int: "K_INT",
    float: "K_FLOAT",
    bool: "K_BOOL",
    NoneType: "K_NONE"
}
_NATIVE = (*_SCALARS, list, dict)

_model_base: type = object
_builtin_rules: dict[type, dict[type, Any]] = {}


def _rules_for(dst: type) -> dict[type, Any]:
    return {src: rules[dst] for src, rules in _registry.items() if dst in rules}


def _native_ok(dst: type) -> bool:
    # A user converter for this target type was registered: keep Python semantics
    return _rules_for(dst) == _builtin_rules.get(dst)


def _invalid_value(value: Any, type_name: str) -> ValueError:
    # Converter exists, but the value is wrong: same kind of error as pure-Python converters
    return ValueError(f"Invalid {type_name} value: {value!r}")


def init(model_base: type) -> None:
    """Called once after built-in converters are registered."""
    global _model_base
    _model_base = model_base
    for dst in _NATIVE:
        _builtin_rules[dst] = _rules_for(dst)
    rs.setup(UnparseableError, _invalid_value, MissingFieldError, loads, resolve)


def _name(tp: Any) -> str:
    return tp.__name__ if isinstance(tp, type) else str(tp)


def _python(tp: Any) -> Any:
    return lambda v: format_value(v, tp)


def _spec(tp: Any) -> tuple:
    # Built-in kinds get a fallback: the core calls it only for value types it has
    # no rule for (e.g. Enum -> str), so every registered converter still applies
    if tp is Any:
        return (rs.K_ANY, "Any")
    if tp in _SCALARS and _native_ok(tp):
        return (getattr(rs, _SCALARS[tp]), _name(tp), _python(tp))

    origin, args = get_origin(tp), get_args(tp)
    if (tp is list or origin is list) and _native_ok(list):
        return (rs.K_LIST, _name(tp), _spec(args[0] if args else Any), _python(tp))
    if (tp is dict or origin is dict) and _native_ok(dict):
        key, value = args if args else (Any, Any)
        return (rs.K_DICT, _name(tp), _spec(key), _spec(value), _python(tp))
    if origin is Union or origin is UnionType:
        exact = tuple(a for a in args if a in _SCALARS)
        return (rs.K_UNION, _name(tp), tuple(_spec(a) for a in args), exact)
    if isinstance(tp, type) and issubclass(tp, _model_base):
        return (rs.K_MODELREF, tp.__name__, tp)

    # Everything else goes through the regular Python converters
    return (
        rs.K_PYFUNC,
        _name(tp),
        tp if isinstance(tp, type) else None,
        _python(tp)
    )


def _needs_setattr(cls: type, names: tuple[str, ...]) -> bool:
    if cls.__setattr__ is not object.__setattr__:
        return True
    if not hasattr(object.__new__(cls), "__dict__"):
        return True
    # Properties and other data descriptors must go through setattr
    return any(hasattr(type(getattr(cls, n, None)), "__set__") for n in names)


def resolve(cls: Any) -> Any:
    validator = cls.__dict__.get("_rs_validator")
    if validator is None:
        fields = {
            name: tp
            for name, tp in cls._type_hints().items()
            if tp is not ClassVar and get_origin(tp) is not ClassVar
        }
        names = tuple(intern(n) for n in fields)
        validator = rs.build(
            (
                rs.K_MODEL,
                cls.__name__,
                cls,
                names,
                tuple(_spec(tp) for tp in fields.values()),
                tuple(hasattr(cls, n) for n in names),
                _needs_setattr(cls, names)
            )
        )
        type.__setattr__(cls, "_rs_validator", validator)
        # Later calls go straight to Rust, without a Python frame
        type.__setattr__(cls, "from_dict", validator.validate)
    return validator


def lazy_from_dict(cls: Any, data: dict) -> Any:
    return resolve(cls).validate(data)
