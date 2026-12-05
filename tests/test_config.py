from enum import Enum
from typing import Annotated, Any, TypeVar

import pytest
from conftest import both

from pydantist import (
    A,
    Config,
    DantistModel,
    ExtraFieldError,
    Field,
    MissingFieldError,
    StrictError,
    UnparseableError,
)

T = TypeVar("T")
Strict = Annotated[T, Config(strict=True)]
Lax = Annotated[T, Config(strict=False)]


class Color(Enum):
    RED = "red"


# ---------- Config object ----------


def test_merge_skips_unset_values() -> None:
    merged = Config(strict=True, forbid_extra=False) | Config(forbid_extra=True)
    assert merged == Config(strict=True, forbid_extra=True)
    assert Config(strict=True) | Config() == Config(strict=True)


def test_config_is_immutable() -> None:
    with pytest.raises(AttributeError):
        Config().strict = True  # type: ignore[misc]


def test_config_inherited_and_overridden() -> None:
    class Base(DantistModel, config=Config(strict=True, forbid_extra=True)):
        pass

    class Child(Base, config=Config(strict=False)):
        pass

    class GrandChild(Child):
        pass

    assert Base.pydantist_config == Config(strict=True, forbid_extra=True)
    assert Child.pydantist_config == Config(strict=False, forbid_extra=True)
    assert GrandChild.pydantist_config == Child.pydantist_config


def test_config_from_mixins_in_mro_order() -> None:
    class StrictMixin(DantistModel, config=Config(strict=True)):
        pass

    class ForbidMixin(DantistModel, config=Config(forbid_extra=True, strict=False)):
        pass

    class M(StrictMixin, ForbidMixin):
        pass

    # The class listed first wins, like attribute lookup
    assert M.pydantist_config == Config(strict=True, forbid_extra=True)


# ---------- strict ----------


class StrictAddress(DantistModel, config=Config(strict=True)):
    city: str
    zip: int


class StrictUser(DantistModel, config=Config(strict=True)):
    age: int
    score: float
    tags: list[int]
    meta: dict[str, int]
    nick: int | None
    color: Color
    address: StrictAddress


STRICT_OK = {
    "age": 1,
    "score": 1.5,
    "tags": [1, 2],
    "meta": {"a": 1},
    "nick": None,
    "color": "red",
    "address": {"city": "a", "zip": 1},
}


def test_strict_accepts_exact_types_enum_values_and_nested_dicts() -> None:
    for user in both(StrictUser, STRICT_OK):
        assert (user.age, user.score, user.tags, user.meta, user.nick) == (1, 1.5, [1, 2], {"a": 1}, None)
        assert user.color is Color.RED
        assert type(user.address) is StrictAddress


@pytest.mark.parametrize(
    "change",
    [
        {"age": "1"},
        {"age": True},
        {"age": 1.0},
        {"score": 1},
        {"score": "1.5"},
        {"tags": [1, "2"]},
        {"tags": "[1, 2]"},
        {"meta": {"a": "1"}},
        {"meta": '{"a": 1}'},
        {"address": '{"city": "a", "zip": 1}'},
        {"address": {"city": "a", "zip": "1"}},
    ],
)
def test_strict_rejects_conversions(change: dict) -> None:
    for got in both(StrictUser, {**STRICT_OK, **change}):
        assert isinstance(got, StrictError), got


def test_strict_error_message() -> None:
    with pytest.raises(StrictError) as exc:
        StrictAddress.from_dict({"city": "a", "zip": "1"})
    assert isinstance(exc.value, UnparseableError)
    assert str(exc.value) == "Unable to parse '1' as int (conversions are disabled by strict mode)"


def test_strict_without_any_converter_is_unparseable() -> None:
    """No rule at all: UnparseableError, not StrictError."""
    for got in both(StrictUser, {**STRICT_OK, "age": None}):
        assert type(got) is UnparseableError


def test_strict_union() -> None:
    for got in both(StrictUser, {**STRICT_OK, "nick": "5"}):
        assert isinstance(got, UnparseableError)
    for got in both(StrictUser, {**STRICT_OK, "nick": 5}):
        assert got.nick == 5


def test_nested_model_uses_its_own_config() -> None:
    class Inner(DantistModel):
        x: int

    class Outer(DantistModel, config=Config(strict=True)):
        inner: Inner

    for got in both(Outer, {"inner": {"x": "5"}}):
        assert got.inner.x == 5


def test_field_strict() -> None:
    class M(DantistModel):
        a: Strict[int]
        b: int

    for got in both(M, {"a": 1, "b": "2"}):
        assert (got.a, got.b) == (1, 2)
    for got in both(M, {"a": "1", "b": 2}):
        assert isinstance(got, StrictError)


def test_field_overrides_model_config() -> None:
    class M(DantistModel, config=Config(strict=True)):
        a: Lax[int]
        b: int

    for got in both(M, {"a": "1", "b": 2}):
        assert (got.a, got.b) == (1, 2)
    for got in both(M, {"a": 1, "b": "2"}):
        assert isinstance(got, StrictError)


def test_strict_list_items_only() -> None:
    class M(DantistModel):
        v: list[Strict[int]]

    for got in both(M, {"v": [1, 2]}):
        assert got.v == [1, 2]
    for got in both(M, {"v": [1, "2"]}):
        assert isinstance(got, StrictError)
    # The list itself is not strict, so a JSON string is still accepted
    assert M.from_dict({"v": "[1, 2]"}).v == [1, 2]


def test_strict_dict_values_only() -> None:
    class M(DantistModel):
        v: dict[str, Strict[int]]

    assert M.from_dict({"v": {"a": 1}}).v == {"a": 1}
    with pytest.raises(StrictError):
        M.from_dict({"v": {"a": "1"}})


def test_several_configs_merge_in_order() -> None:
    class M(DantistModel):
        v: Annotated[int, Config(strict=True), Config(strict=False)]
        # Nested Annotated is flattened: the outer wrapper comes last and wins
        w: Lax[Strict[int]]
        s: Strict[Lax[int]]

    got = M.from_dict({"v": "1", "w": "2", "s": 3})
    assert (got.v, got.w, got.s) == (1, 2, 3)
    with pytest.raises(StrictError):
        M.from_dict({"v": "1", "w": "2", "s": "3"})


# ---------- forbid_extra ----------


class Closed(DantistModel, config=Config(forbid_extra=True)):
    a: int
    b: int


def test_forbid_extra_lists_keys_in_order() -> None:
    for got in both(Closed, {"a": 1, "z": 1, "b": 2, "y": 2}):
        assert isinstance(got, ExtraFieldError)
        assert isinstance(got, KeyError)
        assert got.fields == ["z", "y"]
        assert str(got) == "Got unexpected extra fields: z, y"


def test_forbid_extra_checked_before_fields() -> None:
    for got in both(Closed, {"a": "x", "z": 1}):
        assert isinstance(got, ExtraFieldError)


def test_forbid_extra_passes_without_extras() -> None:
    for got in both(Closed, {"a": 1, "b": "2"}):
        assert (got.a, got.b) == (1, 2)


def test_forbid_extra_non_str_key() -> None:
    with pytest.raises(ExtraFieldError):
        Closed.from_dict({"a": 1, "b": 2, 5: 1})


def test_forbid_extra_in_nested_model() -> None:
    class Outer(DantistModel):
        inner: Closed

    for got in both(Outer, {"inner": {"a": 1, "b": 2, "c": 3}}):
        assert isinstance(got, ExtraFieldError)


# ---------- alias ----------


class Person(DantistModel, config=Config(forbid_extra=True)):
    user_name: A[str, Field(alias="userName")]
    age: int


def test_alias_reads_key_and_sets_attribute() -> None:
    for got in both(Person, {"userName": "Bob", "age": "30"}):
        assert (got.user_name, got.age) == ("Bob", 30)
        assert not hasattr(got, "userName")


def test_alias_missing_reports_key() -> None:
    class Open(DantistModel):
        user_name: A[str, Field(alias="userName")]

    for got in both(Open, {"user_name": "Bob"}):
        assert isinstance(got, MissingFieldError)
        assert str(got) == "Missing required field 'userName'"
        assert got.field.name == "user_name"


def test_field_name_is_extra_when_aliased() -> None:
    for got in both(Person, {"userName": "a", "age": 1, "user_name": "b"}):
        assert isinstance(got, ExtraFieldError)
        assert got.fields == ["user_name"]


def test_alias_with_config() -> None:
    class M(DantistModel):
        v: A[int, Field(alias="V"), Config(strict=True)]

    assert M.from_dict({"V": 1}).v == 1
    with pytest.raises(StrictError):
        M.from_dict({"V": "1"})


def test_alias_inherited() -> None:
    class Child(Person):
        extra: Any

    got = Child.from_dict({"userName": "a", "age": 1, "extra": None})
    assert got.user_name == "a"
