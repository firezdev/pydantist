from functools import cache, wraps
from inspect import signature
from types import UnionType
from typing import Any, Callable, TypeVar, Union, cast, get_args, get_origin

from pydantist.config import DEFAULT_CONFIG, Config
from pydantist.exceptions import StrictError, UnparseableError

Converter = Callable[[Any, type], Any]
_registry: dict[type, dict[type, Converter]] = {}
_inheritable: set[type] = set()


def register(src: type, dst: type, fn: Callable[[Any], Any] | Converter) -> None:
    try:
        signature(fn).bind(None, None)

    except (ValueError, TypeError):
        fn = cast(Callable[[Any], Any], fn)

        @wraps(fn)
        def _fn(value, _):
            return fn(value)

    else:
        _fn = cast(Converter, fn)

    _registry.setdefault(src, {})[dst] = _fn
    _find.cache_clear()


def allow_inherit(typ: type):
    _inheritable.add(typ)
    _find.cache_clear()


@cache
def _find(src: type, dst: type) -> Converter | None:
    """
    Find nearest converter that converts src to dst (or their parent classes).
    Parent class must allow inheriting.
    """
    for s in src.__mro__:
        # find converters for nearest src's mro
        if (s is src or s in _inheritable) and (converters := _registry.get(s)):
            for d in dst.__mro__:
                # find converters for nearest dst's mro (from converters that converts type of src)
                if (d is dst or d in _inheritable) and (converter := converters.get(d)):
                    return converter


T = TypeVar("T")


def format_value(v: Any, dst: type[T], config: Config = DEFAULT_CONFIG) -> T:
    """
    Convert v to dst type.

    If dst is Any or type(v) is dst, value will return unchanged.

    Converter search order:
        1. By exact pair.
        2. By nearest pair of src and dst parents. Parent class must be allowed with allow_inherit()
    """
    src = type(v)

    if dst is Any or src is dst:
        return v

    full_dst = dst
    dst = get_origin(dst) or dst  # only base type, e.g list instead list[int]

    if dst is Union or dst is UnionType:
        args = get_args(full_dst)
        if src in args or Any in args:
            return v

        for arg in args:
            try:
                return format_value(v, arg)
            except ValueError:
                continue

        raise UnparseableError(v, full_dst)

    if converter := _registry.get(src, {}).get(dst):
        return converter(v, full_dst)

    if config.strict:
        raise StrictError(src, full_dst)

    if converter := _find(src, dst):
        return converter(v, full_dst)

    raise UnparseableError(v, full_dst)
