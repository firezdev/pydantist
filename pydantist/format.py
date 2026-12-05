from functools import cache, wraps
from inspect import signature
from types import UnionType
from typing import Annotated, Any, Callable, TypeVar, Union, cast, get_args, get_origin

from pydantist.config import DEFAULT_CONFIG, Config
from pydantist.exceptions import StrictError, UnparseableError

Converter = Callable[[Any, Any, Config], Any]
_registry: dict[type, dict[type, Converter]] = {}
_inheritable: set[type] = set()
# Rules that still apply with strict=True (building models from dict, Enum from value)
_strict_safe: set[tuple[type, type]] = set()


def _accepts(fn: Callable, n: int) -> bool:
    try:
        signature(fn).bind(*([None] * n))
    except (ValueError, TypeError):
        return False
    return True


def register(
    src: type,
    dst: type,
    fn: Callable[[Any], Any] | Callable[[Any, Any], Any] | Converter,
    *,
    strict_safe: bool = False
) -> None:
    """
    Register a converter from src to dst.

    fn takes the value, and optionally the target type and the field config.
    strict_safe=True keeps the rule available with strict=True.
    """
    if _accepts(fn, 3):
        _fn = cast(Converter, fn)

    elif _accepts(fn, 2):
        two_args = cast(Callable[[Any, Any], Any], fn)

        @wraps(two_args)
        def _fn(value, typ, _):
            return two_args(value, typ)

    else:
        one_arg = cast(Callable[[Any], Any], fn)

        @wraps(one_arg)
        def _fn(value, _, __):
            return one_arg(value)

    _registry.setdefault(src, {})[dst] = _fn
    if strict_safe:
        _strict_safe.add((src, dst))
    else:
        _strict_safe.discard((src, dst))
    _find.cache_clear()


def allow_inherit(typ: type):
    _inheritable.add(typ)
    _find.cache_clear()


@cache
def _find(src: type, dst: type, strict: bool) -> Converter | None:
    """
    Find nearest converter that converts src to dst (or their parent classes).
    Parent class must allow inheriting. With strict, only strict-safe rules are used.
    """
    for s in src.__mro__:
        # find converters for nearest src's mro
        if (s is src or s in _inheritable) and (converters := _registry.get(s)):
            for d in dst.__mro__:
                # find converters for nearest dst's mro (from converters that converts type of src)
                if (d is dst or d in _inheritable) and (converter := converters.get(d)):
                    if strict and (s, d) not in _strict_safe:
                        continue
                    return converter
    return None


T = TypeVar("T")


def format_value(v: Any, dst: type[T], config: Config = DEFAULT_CONFIG) -> T:
    """
    Convert v to dst type.

    If dst is Any or type(v) is dst, value will return unchanged.

    Converter search order:
        1. By exact pair.
        2. By nearest pair of src and dst parents. Parent class must be allowed with allow_inherit()

    With config.strict, only strict-safe rules are used (models from dict, Enum from value).
    """
    src = type(v)

    if dst is Any or src is dst:
        return v

    full_dst = dst
    dst = get_origin(dst) or dst  # only base type, e.g list instead list[int]

    if dst is Annotated:
        # Nested Annotated, e.g. list[Strict[int]]: its Config applies to this value
        dst, *meta = get_args(full_dst)
        for m in meta:
            if isinstance(m, Config):
                config = config | m
        return format_value(v, dst, config)

    if dst is Union or dst is UnionType:
        args = get_args(full_dst)
        if src in args or Any in args:
            return v

        for arg in args:
            try:
                return format_value(v, arg, config)
            except ValueError:
                continue

        raise UnparseableError(v, full_dst)

    if not isinstance(dst, type):
        raise UnparseableError(v, full_dst)

    if converter := _find(src, dst, bool(config.strict)):
        return converter(v, full_dst, config)

    if config.strict and _find(src, dst, False):
        # A converter exists, but strict mode forbids it
        raise StrictError(v, full_dst)

    raise UnparseableError(v, full_dst)
