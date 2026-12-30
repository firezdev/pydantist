# The library returns naive datetimes, so the tests compare with naive ones
# ruff: noqa: DTZ001, DTZ006
from datetime import date, datetime, time, timedelta
from enum import Enum
from typing import Any, Optional

import pytest
from conftest import RUST, both

from pydantist import DantistModel, UnparseableError


def model(tp: Any) -> type[DantistModel]:
    class M(DantistModel):
        v: tp

    return M


def parse(tp: Any, value: Any) -> Any:
    return model(tp).from_dict({"v": value}).v


class Color(Enum):
    RED = "red"
    ONE = 1


@pytest.mark.parametrize(
    ("tp", "value", "expected"),
    [
        (int, 5, 5),
        (int, "5", 5),
        (int, " -7 ", -7),
        (int, 3.0, 3),
        (int, True, 1),
        (int, False, 0),
        (int, 10**30, 10**30),
        (float, 1.5, 1.5),
        (float, "1.5", 1.5),
        (float, "-1e3", -1000.0),
        (float, 3, 3.0),
        (float, True, 1.0),
        (str, "x", "x"),
        (str, 5, "5"),
        (str, 1.5, "1.5"),
        (str, True, "true"),
        (str, False, "false"),
        (bool, True, True),
        (bool, 1, True),
        (bool, 0, False),
        (bool, 1.0, True),
        (bool, 0.0, False),
        (bytes, "abc", b"abc"),
        (None, None, None),
    ],
)
def test_scalars(tp: Any, value: Any, expected: Any) -> None:
    for got in both(model(tp), {"v": value}):
        assert got.v == expected
        assert type(got.v) is type(expected)


@pytest.mark.parametrize(
    "value", ["true", "True", " yes ", "on", "1", "y", "t", "+"]
)
def test_bool_true_strings(value: str) -> None:
    assert parse(bool, value) is True


@pytest.mark.parametrize("value", ["false", "FALSE", "no", "off", "0", "n", "f", "-"])
def test_bool_false_strings(value: str) -> None:
    assert parse(bool, value) is False


@pytest.mark.parametrize(
    ("tp", "value"),
    [
        (int, "x"),
        (int, "1e3"),
        (int, "1.5"),
        (int, ""),
        (int, 1.5),
        (float, "x"),
        (bool, 2),
        (bool, -1),
        (bool, 0.5),
        (bool, "maybe"),
        (bool, ""),
    ],
)
def test_invalid_value_is_value_error(tp: Any, value: Any) -> None:
    """A converter exists, but the value is wrong: a plain ValueError, not UnparseableError."""
    with pytest.raises(ValueError) as exc:
        parse(tp, value)
    assert not isinstance(exc.value, UnparseableError)


@pytest.mark.parametrize(
    ("tp", "value", "name"),
    [
        (int, None, "int"),
        (int, [1], "int"),
        (str, None, "str"),
        (str, b"x", "str"),
        (str, [1], "str"),
        (str, {"a": 1}, "str"),
        (bool, None, "bool"),
        (float, None, "float"),
        (None, 0, "NoneType"),
        (list[int], 5, "list[int]"),
        (list[int], (1, 2), "list[int]"),
        (dict[str, int], [1], "dict[str, int]"),
        (timedelta, "5", "timedelta"),
    ],
)
def test_no_converter(tp: Any, value: Any, name: str) -> None:
    with pytest.raises(UnparseableError) as exc:
        parse(tp, value)
    assert exc.value.src is value or exc.value.src == value
    assert str(exc.value) == f"Unable to parse {value!r} as {name}"


@pytest.mark.parametrize(
    ("tp", "value"),
    [(int, "1_000"), (int, "١٢"), (float, "1_0.5"), (float, "١.٥")],
)
def test_only_ascii_digits_without_underscores(tp: Any, value: str) -> None:
    """int() and float() accept these, the Rust core doesn't: both modes reject them."""
    for got in both(model(tp), {"v": value}):
        assert isinstance(got, ValueError)
        assert not isinstance(got, UnparseableError)


def test_float_special_values() -> None:
    assert parse(float, "inf") == float("inf")
    assert parse(float, "nan") != parse(float, "nan")
    assert model(float).from_json('{"v": Infinity}').v == float("inf")


# ---------- dates and times ----------


def test_datetime_from_iso_string() -> None:
    for got in both(model(datetime), {"v": "2024-01-02T03:04:05"}):
        assert got.v == datetime(2024, 1, 2, 3, 4, 5)


def test_date_and_time_from_iso_string() -> None:
    assert parse(date, "2024-01-02") == date(2024, 1, 2)
    assert parse(time, "03:04:05") == time(3, 4, 5)


@pytest.mark.parametrize(
    "value", [1_700_000_000, 1_700_000_000_000, 1_700_000_000_000_000, 1_700_000_000.0]
)
def test_datetime_from_timestamp_guesses_unit(value: float) -> None:
    """Seconds, milliseconds and microseconds give the same moment."""
    for got in both(model(datetime), {"v": value}):
        assert got.v == datetime.fromtimestamp(1_700_000_000)


def test_date_from_timestamp() -> None:
    assert parse(date, 1_700_000_000) == datetime.fromtimestamp(1_700_000_000).date()


def test_time_from_seconds() -> None:
    assert parse(time, 3661) == time(1, 1, 1)
    assert parse(time, 0.5) == time(0, 0, 0, 500000)


@pytest.mark.parametrize("value", [-1, 86400])
def test_time_out_of_range(value: int) -> None:
    with pytest.raises(ValueError):
        parse(time, value)


def test_timedelta_from_seconds() -> None:
    assert parse(timedelta, 5) == timedelta(seconds=5)
    assert parse(timedelta, 1.5) == timedelta(seconds=1.5)


@pytest.mark.parametrize("value", [float("inf"), float("nan")])
def test_datetime_from_infinite_timestamp(value: float) -> None:
    with pytest.raises(ValueError):
        parse(datetime, value)


def test_datetime_bad_string() -> None:
    with pytest.raises(ValueError):
        parse(datetime, "nope")


def test_datetime_instance_kept() -> None:
    value = datetime(2020, 1, 1)
    assert parse(datetime, value) is value


# ---------- Enum ----------


@pytest.mark.parametrize(("value", "expected"), [("red", Color.RED), (1, Color.ONE), (True, Color.ONE)])
def test_enum_from_value(value: Any, expected: Color) -> None:
    for got in both(model(Color), {"v": value}):
        assert got.v is expected


def test_enum_instance_kept() -> None:
    assert parse(Color, Color.RED) is Color.RED


@pytest.mark.parametrize("value", ["blue", "1", 2])
def test_enum_bad_value(value: Any) -> None:
    with pytest.raises(ValueError):
        parse(Color, value)


def test_enum_to_its_value_type() -> None:
    assert parse(str, Color.RED) == "red"
    assert parse(int, Color.ONE) == 1
    assert parse(float, Color.ONE) == 1.0


# ---------- containers ----------


def test_typed_list() -> None:
    for got in both(model(list[int]), {"v": [1, "2", 3.0]}):
        assert got.v == [1, 2, 3]


def test_nested_list() -> None:
    assert parse(list[list[float]], [["1"], [2, "3.5"]]) == [[1.0], [2.0, 3.5]]


def test_list_from_json_string() -> None:
    for got in both(model(list[int]), {"v": '[1, "2"]'}):
        assert got.v == [1, 2]


def test_list_from_json_string_not_list() -> None:
    with pytest.raises(ValueError):
        parse(list[int], '{"a": 1}')


def test_list_bad_item() -> None:
    with pytest.raises(ValueError):
        parse(list[int], [1, "x"])


def test_typed_list_is_new_object() -> None:
    value = ["1"]
    result = parse(list[int], value)
    assert result == [1]
    assert value == ["1"]


@pytest.mark.parametrize("tp", [list, list[Any]])
def test_untyped_list_items_unchanged(tp: Any) -> None:
    assert parse(tp, [1, "a", None]) == [1, "a", None]


def test_typed_dict() -> None:
    for got in both(model(dict[int, float]), {"v": {"1": "2.5", "3": 4}}):
        assert got.v == {1: 2.5, 3: 4.0}


def test_dict_from_json_string() -> None:
    assert parse(dict[str, int], '{"a": "1"}') == {"a": 1}


def test_dict_from_json_string_not_dict() -> None:
    with pytest.raises(ValueError):
        parse(dict[str, int], "[1]")


@pytest.mark.parametrize("tp", [dict, dict[Any, Any]])
def test_untyped_dict_unchanged(tp: Any) -> None:
    assert parse(tp, {1: "a"}) == {1: "a"}


def test_dict_of_lists() -> None:
    assert parse(dict[str, list[int]], {"a": ["1", 2]}) == {"a": [1, 2]}


# ---------- tuple ----------


@pytest.mark.parametrize("value", [[1, "2", 3.0], (1, "2", 3.0)])
def test_variadic_tuple(value: Any) -> None:
    for got in both(model(tuple[int, ...]), {"v": value}):
        assert got.v == (1, 2, 3)
        assert type(got.v) is tuple


def test_fixed_tuple_converts_each_position() -> None:
    for got in both(model(tuple[int, str, float]), {"v": ["1", 2, "3.5"]}):
        assert got.v == (1, "2", 3.5)


@pytest.mark.parametrize("value", [[1], [1, "a", 3], []])
def test_fixed_tuple_wrong_length(value: list) -> None:
    for got in both(model(tuple[int, str]), {"v": value}):
        assert isinstance(got, ValueError)


def test_empty_tuple() -> None:
    for got in both(model(tuple[()]), {"v": []}):
        assert got.v == ()
    for got in both(model(tuple[()]), {"v": [1]}):
        assert isinstance(got, ValueError)


def test_bare_tuple_items_unchanged() -> None:
    for got in both(model(tuple), {"v": [1, "a", None]}):
        assert got.v == (1, "a", None)
    assert parse(tuple, (1, "a")) == (1, "a")


def test_tuple_bad_item() -> None:
    for got in both(model(tuple[int, ...]), {"v": [1, "x"]}):
        assert isinstance(got, ValueError)


def test_tuple_of_lists() -> None:
    for got in both(model(tuple[list[int], ...]), {"v": [["1"], [2]]}):
        assert got.v == ([1], [2])


def test_tuple_of_models() -> None:
    class Point(DantistModel):
        x: int

    for got in both(model(tuple[Point, ...]), {"v": [{"x": "1"}, {"x": 2}]}):
        assert [type(p) for p in got.v] == [Point, Point]
        assert [p.x for p in got.v] == [1, 2]


@pytest.mark.xfail(RUST, reason="the Rust core dumps only list and dict items", strict=True)
def test_tuple_of_models_to_dict() -> None:
    class Point(DantistModel):
        x: int

    class M(DantistModel):
        points: tuple[Point, ...]
        pair: tuple[int, str]

    got = M.from_dict({"points": [{"x": 1}], "pair": [1, "a"]})
    assert got.to_dict() == {"points": ({"x": 1},), "pair": (1, "a")}


def test_tuple_to_dict_keeps_tuple() -> None:
    class M(DantistModel):
        pair: tuple[int, str]

    assert M.from_dict({"pair": [1, "a"]}).to_dict() == {"pair": (1, "a")}


# ---------- set and frozenset ----------


@pytest.mark.parametrize("tp", [set, frozenset])
@pytest.mark.parametrize("value", [[1, "2", 2.0], (1, "2")])
def test_typed_set(tp: Any, value: Any) -> None:
    for got in both(model(tp[int]), {"v": value}):
        assert got.v == {1, 2}
        assert type(got.v) is tp


@pytest.mark.parametrize("tp", [set, frozenset])
@pytest.mark.parametrize("value", [{1, "2"}, frozenset({1, "2"})])
def test_typed_set_from_set(tp: Any, value: Any) -> None:
    got = parse(tp[int], value)
    assert got == {1, 2}
    assert type(got) is tp


@pytest.mark.parametrize("tp", [set, frozenset])
def test_bare_set_items_unchanged(tp: Any) -> None:
    for got in both(model(tp), {"v": [1, "a", None, 1]}):
        assert got.v == {1, "a", None}
        assert type(got.v) is tp


def test_set_converts_other_set_type() -> None:
    assert type(parse(set, frozenset({1}))) is set
    assert type(parse(frozenset, {1})) is frozenset


def test_set_of_tuples() -> None:
    for got in both(model(set[tuple[int, int]]), {"v": [["1", 2], [3, "4"], [1, 2]]}):
        assert got.v == {(1, 2), (3, 4)}


def test_set_bad_item() -> None:
    for got in both(model(set[int]), {"v": [1, "x"]}):
        assert isinstance(got, ValueError)


def test_set_from_str_is_unparseable() -> None:
    for got in both(model(set[str]), {"v": "abc"}):
        assert isinstance(got, UnparseableError)


def test_set_to_dict() -> None:
    class M(DantistModel):
        tags: set[str]
        ids: frozenset[int]

    got = M.from_dict({"tags": ["a"], "ids": [1]})
    assert got.to_dict() == {"tags": {"a"}, "ids": frozenset({1})}
    assert type(got.to_dict()["ids"]) is frozenset


@pytest.mark.xfail(RUST, reason="the Rust core dumps only list and dict items", strict=True)
def test_set_to_dict_is_copy() -> None:
    class M(DantistModel):
        tags: set[str]

    got = M.from_dict({"tags": ["a"]})
    assert got.to_dict()["tags"] is not got.tags


# ---------- Union, Optional, Any ----------


@pytest.mark.parametrize("tp", [int | None, Optional[int]])  # noqa: UP045
def test_optional(tp: Any) -> None:
    for got in both(model(tp), {"v": None}):
        assert got.v is None
    for got in both(model(tp), {"v": "5"}):
        assert got.v == 5


def test_optional_still_required() -> None:
    from pydantist import MissingFieldError

    with pytest.raises(MissingFieldError):
        model(int | None).from_dict({})


def test_union_exact_type_wins() -> None:
    for got in both(model(int | str), {"v": "5"}):
        assert got.v == "5"
    for got in both(model(str | int), {"v": 5}):
        assert got.v == 5


def test_union_tries_options_in_order() -> None:
    assert parse(int | str, 5.0) == 5
    assert parse(float | int, "5") == 5.0
    assert parse(int | float, "5.5") == 5.5


def test_union_no_option_fits() -> None:
    with pytest.raises(UnparseableError) as exc:
        parse(int | str, [])
    assert str(exc.value) == "Unable to parse [] as int | str"


def test_union_with_any() -> None:
    value = object()
    assert parse(int | Any, value) is value


def test_any_keeps_value() -> None:
    value = object()
    for got in [model(Any).from_dict({"v": value})]:
        assert got.v is value


@pytest.mark.parametrize("value", [1, "a", [1], {"k": 1}, None, Color.RED, object()])
def test_object_accepts_anything(value: Any) -> None:
    assert parse(object, value) is value
    assert parse(list[object], [value])[0] is value


def test_object_from_json() -> None:
    for got in both(model(object), {"v": [1, "a"]}):
        assert got.v == [1, "a"]


def test_not_a_class_annotation() -> None:
    from typing import Literal

    with pytest.raises(UnparseableError):
        parse(Literal["a", "b"], "a")
    # Not a ValueError would stop Union from trying the next option
    assert parse(Literal["a"] | int, "5") == 5
