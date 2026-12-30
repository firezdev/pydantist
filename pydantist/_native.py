from importlib import import_module
from json import loads
from os import environ
from sys import intern
from types import NoneType, UnionType
from typing import Annotated, Any, Union, get_args, get_origin

from pydantist.config import MISSING, Config
from pydantist.exceptions import ExtraFieldError, MissingFieldError, StrictError, UnparseableError
from pydantist.format import _registry, format_value

rs: Any = None
if not environ.get("PYDANTIST_NO_RUST"):
    try:
        rs = import_module("rustdantist")
    except ImportError:
        pass
    else:
        # Spec format this module produces; an older or newer core is ignored
        if rs.SCHEMA_VERSION != 6:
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
    rs.setup(
        UnparseableError,
        _invalid_value,
        StrictError,
        MissingFieldError,
        ExtraFieldError,
        loads,
        resolve,
        model_base
    )


def _name(tp: Any) -> str:
    return tp.__name__ if isinstance(tp, type) else str(tp)


def _python(tp: Any, config: Config) -> Any:
    return lambda v: format_value(v, tp, config)


def _spec(tp: Any, config: Config) -> tuple:
    """
    Node for the core: (kind, type_name, fallback, *args).

    The fallback is called only for value types the core has no rule for (e.g. Enum -> str),
    so registered converters always come from the Python rules.
    """
    if tp is Any or tp is object:
        # Every value is an object, like in format_value
        return (rs.K_ANY, _name(tp), None)

    origin, args = get_origin(tp), get_args(tp)
    if origin is Annotated:
        # Nested Annotated, e.g. list[Strict[int]]
        tp, *meta = args
        for m in meta:
            if isinstance(m, Config):
                config = config | m
        return _spec(tp, config)

    if origin is Union or origin is UnionType:
        exact = tuple(a for a in args if a in _SCALARS)
        options = tuple(_spec(a, config) for a in args)
        return (rs.K_UNION, _name(tp), None, options, exact)

    cls = origin or tp
    if config.strict and cls in (tuple, set, frozenset) and args:
        # The core checks no tuple or set items yet; without cls even an exact value goes to format_value
        return (rs.K_PYFUNC, _name(tp), None, None, _python(tp, config))
    if config.strict and isinstance(cls, type):
        # Same rules as format_value: no converters, only the value's type and list/dict items
        items: tuple = ()
        if args and cls is list:
            items = (_spec(args[0], config),)
        elif args and cls is dict:
            items = (_spec(args[0], config), _spec(args[1], config))
        return (rs.K_STRICT, tp, None, cls, bool(config.strict_allow_subclasses), items)

    if tp in _SCALARS and _native_ok(tp):
        return (getattr(rs, _SCALARS[tp]), _name(tp), _python(tp, config))
    if (tp is list or origin is list) and _native_ok(list):
        item = _spec(args[0] if args else Any, config)
        return (rs.K_LIST, _name(tp), _python(tp, config), item)
    if (tp is dict or origin is dict) and _native_ok(dict):
        key, value = args if args else (Any, Any)
        return (
            rs.K_DICT,
            _name(tp),
            _python(tp, config),
            _spec(key, config),
            _spec(value, config)
        )
    if isinstance(tp, type) and issubclass(tp, _model_base):
        return (rs.K_MODELREF, tp.__name__, _python(tp, config), tp)

    # Everything else goes through the regular Python converters
    return (
        rs.K_PYFUNC,
        _name(tp),
        None,
        tp if isinstance(tp, type) else None,
        _python(tp, config)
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
        fields = cls._fields()
        names = tuple(intern(f.name) for f in fields)
        validator = rs.build(
            (
                rs.K_MODEL,
                cls.__name__,
                None,
                cls,
                # (name, key, node, has_default, factory, info for MissingFieldError)
                tuple(
                    (
                        f.name,
                        f.key,
                        _spec(f.type, f.config),
                        f.default is not MISSING,
                        f.default_factory,
                        f
                    )
                    for f in fields
                ),
                bool(cls._config().forbid_extra),
                _needs_setattr(cls, names),
                # A nested instance of this class must be dumped by its own to_dict
                cls.to_dict is not _model_base.to_dict
            )
        )
        type.__setattr__(cls, "_rs_validator", validator)
        # Later calls go straight to Rust, without a Python frame
        type.__setattr__(cls, "from_dict", validator.validate)
    return validator


def lazy_from_dict(cls: Any, data: dict) -> Any:
    return resolve(cls).validate(data)


def dump(obj: Any) -> dict:
    return resolve(type(obj)).dump(obj)
