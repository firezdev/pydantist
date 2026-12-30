from datetime import date, datetime, time, timedelta
from enum import Enum
from json import loads
from math import isfinite
from typing import Any, get_args, get_origin

from pydantist.config import Config
from pydantist.format import allow_inherit, format_value, register


def _str2bool(v: str):
    v = v.lower().strip()
    if v in ("true", "t", "yes", "on", "+", "y", "1"):
        return True
    elif v in ("false", "f", "no", "off", "-", "n", "0"):
        return False
    else:
        raise ValueError(f"not a boolean string: {v!r}")


def _str2int(v: str) -> int:
    v = v.strip()
    if v.isascii() and "_" not in v:
        return int(v)
    raise ValueError(f"invalid integer: {v!r}")


def _str2float(v: str) -> float:
    v = v.strip()
    if v.isascii() and "_" not in v:
        return float(v)
    raise ValueError(f"invalid float: {v!r}")


def _list2list(v: list, dst, config: Config):
    args = get_args(dst)
    if not args:
        return v

    item_type = args[0]
    if item_type is Any:
        return v

    return [format_value(x, item_type, config) for x in v]


def _str2list(v: str, dst, config: Config):
    v = loads(v)
    if not isinstance(v, list):
        raise ValueError("value must be list")

    return _list2list(v, dst, config)


def _dict2dict(x: dict, dst, config: Config):
    args = get_args(dst)
    if not args:
        return x

    key_type, value_type = args
    if key_type is Any and value_type is Any:
        return x

    return {
        format_value(k, key_type, config): format_value(v, value_type, config)
        for k, v in x.items()
    }


def _str2dict(x: str, dst, config: Config):
    x = loads(x)
    if not isinstance(x, dict):
        raise ValueError("value must be dict")

    return _dict2dict(x, dst, config)


def _iter2tuple(x: list | tuple, dst, config: Config):
    args = get_args(dst)

    if len(args) == 2 and args[1] is Ellipsis:
        return tuple(format_value(v, args[0], config) for v in x)
    if get_origin(dst) is None:
        return tuple(x)
    if len(x) != len(args):
        raise ValueError(f"tuple length mismatch: expected {len(args)}, got {len(x)}")
    return tuple(format_value(v, t, config) for v, t in zip(x, args))


def _iter2set(x: list | tuple | set | frozenset, dst, config: Config):
    args = get_args(dst)
    cls = get_origin(dst) or dst

    if args:
        return cls(format_value(v, args[0], config) for v in x)
    return cls(x)


def _num2bool(x: int | float):
    if x == 0:
        return False
    elif x == 1:
        return True
    raise ValueError("value must be 0 or 1")


def _float2int(x: float):
    if int(x) == x:
        return int(x)
    raise ValueError("value must be whole integer")


def _num2time(x: int | float):
    if 0 <= x < 86400:
        return (datetime.min + timedelta(seconds=x)).time()
    raise ValueError("value must be between 0 and 86400")


def _num2datetime(v: float) -> datetime:
    if not isfinite(v):
        raise ValueError(f"timestamp must be a finite number, got {v!r}")

    while abs(v) > 2e10:
        v /= 1000

    return datetime.fromtimestamp(v)


def _num2date(v: float) -> date:
    return _num2datetime(v).date()


def register_builtin_converters():
    register(str, int, _str2int)
    register(str, float, _str2float)
    register(str, bool, _str2bool)
    register(str, list, _str2list)
    register(str, dict, _str2dict)
    register(str, bytes, lambda x: x.encode())
    register(str, datetime, datetime.fromisoformat)
    register(str, date, date.fromisoformat)
    register(str, time, time.fromisoformat)
    register(str, Enum, lambda x, dst: dst(x))

    register(int, str, str)
    register(int, float, float)
    register(int, bool, _num2bool)
    register(int, datetime, _num2datetime)
    register(int, date, _num2date)
    register(int, time, _num2time)
    register(int, timedelta, lambda x: timedelta(seconds=x))
    register(int, Enum, lambda x, dst: dst(x))

    register(bool, int, lambda x: 1 if x else 0)
    register(bool, float, lambda x: 1.0 if x else 0.0)
    register(bool, str, lambda x: "true" if x else "false")
    register(bool, Enum, lambda x, dst: dst(x))

    register(float, int, _float2int)
    register(float, str, str)
    register(float, bool, _num2bool)
    register(float, datetime, _num2datetime)
    register(float, date, _num2date)
    register(float, time, _num2time)
    register(float, timedelta, lambda x: timedelta(seconds=x))
    register(float, Enum, lambda x, dst: dst(x))

    register(list, list, _list2list)
    register(list, tuple, _iter2tuple)
    register(list, set, _iter2set)
    register(list, frozenset, _iter2set)

    register(dict, dict, _dict2dict)

    register(tuple, tuple, _iter2tuple)
    register(tuple, set, _iter2set)
    register(tuple, frozenset, _iter2set)

    register(set, set, _iter2set)
    register(set, frozenset, _iter2set)

    register(frozenset, set, _iter2set)
    register(frozenset, frozenset, _iter2set)

    register(Enum, object, lambda x, dst, config: format_value(x.value, dst, config))
    allow_inherit(Enum)

    allow_inherit(object)
