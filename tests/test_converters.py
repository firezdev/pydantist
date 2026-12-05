from typing import Any

import pytest

from pydantist import (
    Config,
    DantistModel,
    StrictError,
    UnparseableError,
    register_converter,
)
from pydantist.format import allow_inherit, format_value

pytestmark = pytest.mark.usefixtures("registry")


class Money:
    def __init__(self, cents: int) -> None:
        self.cents = cents


class Euro(Money):
    pass


def test_one_arg_converter() -> None:
    register_converter(str, Money, lambda s: Money(round(float(s) * 100)))

    class M(DantistModel):
        m: Money
        many: list[Money]

    got = M.from_dict({"m": "1.5", "many": ["0.01"]})
    assert got.m.cents == 150
    assert [x.cents for x in got.many] == [1]
    assert M.from_json('{"m": "2", "many": []}').m.cents == 200


def test_two_arg_converter_gets_target_type() -> None:
    register_converter(int, list, lambda v, dst: (v, dst))
    assert format_value(1, list[int]) == (1, list[int])


def test_three_arg_converter_gets_config() -> None:
    register_converter(float, Money, lambda v, dst, config: (dst, config))
    dst, config = format_value(1.5, Money, Config(strict=False, forbid_extra=True))
    assert dst is Money
    assert config == Config(strict=False, forbid_extra=True)


@pytest.mark.xfail(reason="optional parameters are filled with the target type and config", strict=True)
def test_converter_with_default_args() -> None:
    def convert(value: str, scale: int = 100) -> Money:
        return Money(int(value) * scale)

    register_converter(str, Money, convert)
    assert format_value("2", Money).cents == 200


@pytest.mark.xfail(reason="Decimal(value, context=None) gets the target type as context", strict=True)
def test_class_as_converter() -> None:
    from decimal import Decimal

    register_converter(str, Decimal, Decimal)
    assert format_value("1.5", Decimal) == Decimal("1.5")


def test_converter_error_passes_through() -> None:
    def fail(value: str) -> Money:
        raise ValueError("bad money")

    register_converter(str, Money, fail)
    with pytest.raises(ValueError, match="bad money"):
        format_value("1", Money)


def test_no_converter_for_custom_type() -> None:
    with pytest.raises(UnparseableError):
        format_value(None, Money)


def test_instance_of_target_type_kept() -> None:
    money = Money(1)
    assert format_value(money, Money) is money


def test_strict_disables_custom_converters() -> None:
    register_converter(str, Money, lambda s: Money(int(s)))

    class M(DantistModel, config=Config(strict=True)):
        m: Money

    with pytest.raises(StrictError):
        M.from_dict({"m": "1"})


def test_strict_safe_converter() -> None:
    register_converter(bytes, Money, lambda b: Money(int(b)), strict_safe=True)

    class M(DantistModel, config=Config(strict=True)):
        m: Money

    assert M.from_dict({"m": b"7"}).m.cents == 7


def test_reregister_without_strict_safe() -> None:
    register_converter(bytes, Money, lambda b: Money(int(b)), strict_safe=True)
    register_converter(bytes, Money, lambda b: Money(int(b)))
    with pytest.raises(StrictError):
        format_value(b"1", Money, Config(strict=True))


def test_subclass_target_needs_allow_inherit() -> None:
    register_converter(str, Money, lambda s, dst: dst(int(s)))
    with pytest.raises(UnparseableError):
        format_value("1", Euro)

    allow_inherit(Money)
    euro = format_value("1", Euro)
    assert type(euro) is Euro and euro.cents == 1


def test_subclass_source_needs_allow_inherit() -> None:
    class Text(str):
        pass

    register_converter(str, Money, lambda s: Money(int(s)))
    with pytest.raises(UnparseableError):
        format_value(Text("1"), Money)

    allow_inherit(str)
    assert format_value(Text("1"), Money).cents == 1


def test_exact_rule_wins_over_inherited() -> None:
    register_converter(str, Money, lambda s: Money(1))
    register_converter(str, Euro, lambda s: Euro(2))
    allow_inherit(Money)
    assert format_value("x", Euro).cents == 2
    assert format_value("x", Money).cents == 1


def test_override_builtin_converter() -> None:
    """A user rule for a type the Rust core handles natively must still be used."""
    register_converter(str, int, len)

    class M(DantistModel):
        v: int
        items: list[int]

    for got in (M.from_dict({"v": "abc", "items": ["ab"]}), M.from_json('{"v": "abc", "items": ["ab"]}')):
        assert (got.v, got.items) == (3, [2])


def test_any_target() -> None:
    value: Any = object()
    assert format_value(value, Any) is value
