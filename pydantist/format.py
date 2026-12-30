from functools import cache, wraps
from inspect import signature
from types import UnionType
from typing import Annotated, Any, Callable, TypeVar, Union, cast, get_args, get_origin

from pydantist.config import DEFAULT_CONFIG, Config
from pydantist.exceptions import StrictError, UnparseableError

Converter = Callable[[Any, Any, Config], Any]
_registry: dict[type, dict[type, Converter]] = {}
_inheritable: set[type] = set()


def _accepts(fn: Callable, n: int) -> bool:
    try:
        signature(fn).bind(*([None] * n))
    except (ValueError, TypeError):
        return False
    return True


def register(
    src: type,
    dst: type,
    fn: Callable[[Any], Any] | Callable[[Any, Any], Any] | Converter
) -> None:
    """
    Register a converter from src to dst.

    fn takes the value, and optionally the target type and the field config.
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
    return None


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

    if dst is Any or dst is object or src is dst:
        return v

    full_dst = dst
    dst = get_origin(dst) or dst  # only base type, e.g list instead list[int]

    if dst is Union or dst is UnionType:  # type1 | type2
        args = get_args(full_dst)
        if src in args or Any in args:
            return v

        for arg in args:
            try:
                return format_value(v, arg, config)
            except ValueError:
                continue

        raise UnparseableError(v, full_dst)

    if dst is Annotated:  # A[type, Config(...)]
        dst, *meta = get_args(full_dst)
        for m in meta:
            if isinstance(m, Config):
                config = config | m

        return format_value(v, dst, config)

    if not isinstance(dst, type):  # other not supported types
        raise UnparseableError(v, full_dst)

    if config.strict:
        if src is not dst and not (
            config.strict_allow_subclasses and issubclass(src, dst)
        ):
            raise StrictError(v, full_dst)

        args = get_args(full_dst)
        if dst is tuple and args and args[-1] is not Ellipsis:
            if len(v) != len(args):
                raise StrictError(v, full_dst)
            for i, item_dst in zip(v, args):
                format_value(i, item_dst, config)

        elif dst in (list, tuple, set, frozenset) and args:
            item_dst = args[0]  # list[X] or tuple[X, ...]
            for i in v:
                # verify every item is of destination type
                # if i is not item_dst, format_value will fail with StrictError because config.strict is True
                format_value(i, item_dst, config)

        if dst is dict and args:
            key_dst, value_dst = args
            for k, w in v.items():
                format_value(k, key_dst, config)
                format_value(w, value_dst, config)

        return v

    if converter := _find(src, dst):
        return converter(v, full_dst, config)

    raise UnparseableError(v, full_dst)
