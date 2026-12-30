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
from pydantist.alias_factories import to_camel, to_pascal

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
    nick: int | None
    color: Color
    address: StrictAddress


ADDRESS = StrictAddress.from_dict({"city": "a", "zip": 1})
STRICT_OK = {
    "age": 1,
    "score": 1.5,
    "tags": [1, 2],
    "nick": None,
    "color": Color.RED,
    "address": ADDRESS,
}


def test_strict_accepts_values_of_field_type() -> None:
    user = StrictUser.from_dict(STRICT_OK)
    assert (user.age, user.score, user.tags, user.nick) == (1, 1.5, [1, 2], None)
    assert user.color is Color.RED
    assert user.address is ADDRESS


class Special(StrictAddress):
    pass


SPECIAL = Special.from_dict({"city": "a", "zip": 1})


@pytest.mark.parametrize("change", [{"age": True}, {"address": SPECIAL}])
def test_strict_rejects_subclasses_by_default(change: dict) -> None:
    with pytest.raises(StrictError):
        StrictUser.from_dict({**STRICT_OK, **change})


def test_strict_allow_subclasses() -> None:
    class M(StrictUser, config=Config(strict_allow_subclasses=True)):
        pass

    user = M.from_dict({**STRICT_OK, "age": True, "address": SPECIAL})
    assert user.age is True
    assert user.address is SPECIAL


def test_strict_allow_subclasses_on_field() -> None:
    class M(DantistModel, config=Config(strict=True)):
        a: A[int, Config(strict_allow_subclasses=True)]
        b: int

    assert M.from_dict({"a": True, "b": 1}).a is True
    with pytest.raises(StrictError):
        M.from_dict({"a": 1, "b": True})


@pytest.mark.parametrize(
    "change",
    [
        {"age": "1"},
        {"age": 1.0},
        {"age": None},
        {"score": 1},
        {"score": "1.5"},
        {"tags": "[1, 2]"},
        {"color": "red"},
        {"address": {"city": "a", "zip": 1}},
        {"address": '{"city": "a", "zip": 1}'},
    ],
)
def test_strict_rejects_other_types(change: dict) -> None:
    with pytest.raises(StrictError):
        StrictUser.from_dict({**STRICT_OK, **change})


def test_strict_json_needs_json_types() -> None:
    for got in both(StrictAddress, {"city": "a", "zip": 1}):
        assert (got.city, got.zip) == ("a", 1)
    for got in both(StrictAddress, {"city": "a", "zip": "1"}):
        assert isinstance(got, StrictError)


def test_strict_checks_items() -> None:
    class M(DantistModel, config=Config(strict=True)):
        tags: list[int]
        meta: dict[str, float]
        nested: list[dict[str, int]]

    ok = {"tags": [1, 2], "meta": {"a": 1.5}, "nested": [{"a": 1}]}
    for got in both(M, ok):
        assert (got.tags, got.meta, got.nested) == ([1, 2], {"a": 1.5}, [{"a": 1}])

    for change in ({"tags": [1, "2"]}, {"meta": {"a": 1}}, {"nested": [{"a": "1"}]}):
        for got in both(M, {**ok, **change}):
            assert isinstance(got, StrictError), change


def test_strict_checks_items_of_container_subclass() -> None:
    from collections import OrderedDict

    class M(DantistModel, config=Config(strict=True, strict_allow_subclasses=True)):
        meta: dict[str, int]

    assert M.from_dict({"meta": OrderedDict(a=1)}).meta == {"a": 1}
    with pytest.raises(StrictError):
        M.from_dict({"meta": OrderedDict(a="1")})


def test_strict_returns_containers_as_is() -> None:
    class M(DantistModel, config=Config(strict=True)):
        tags: list[int]
        meta: dict[str, int]

    tags, meta = [1], {"a": 1}
    got = M.from_dict({"tags": tags, "meta": meta})
    assert got.tags is tags and got.meta is meta


def test_strict_error_keeps_type() -> None:
    with pytest.raises(StrictError) as exc:
        StrictAddress.from_dict({"city": "a", "zip": "1"})
    assert exc.value.typ is int


def test_strict_object_accepts_anything() -> None:
    class M(DantistModel, config=Config(strict=True)):
        v: object
        items: list[object]

    for value in (1, "a", [1], None):
        got = M.from_dict({"v": value, "items": [value]})
        assert got.v is value and got.items[0] is value


def test_strict_variadic_tuple() -> None:
    class M(DantistModel):
        v: Strict[tuple[int, ...]]

    assert M.from_dict({"v": (1, 2)}).v == (1, 2)
    for value in [(1, "2"), (1, True), [1, 2]]:
        with pytest.raises(StrictError):
            M.from_dict({"v": value})


def test_strict_fixed_tuple() -> None:
    class M(DantistModel):
        v: Strict[tuple[int, str]]

    assert M.from_dict({"v": (1, "a")}).v == (1, "a")
    for value in [(1, 2), ("a", 1), (1, "a", 3), (1,)]:
        with pytest.raises(StrictError):
            M.from_dict({"v": value})


def test_strict_bare_tuple() -> None:
    class M(DantistModel):
        v: Strict[tuple]

    assert M.from_dict({"v": (1, "a")}).v == (1, "a")
    with pytest.raises(StrictError):
        M.from_dict({"v": [1, "a"]})


@pytest.mark.parametrize("tp", [set, frozenset])
def test_strict_set(tp: Any) -> None:
    class M(DantistModel):
        v: Strict[tp[int]]

    assert M.from_dict({"v": tp({1, 2})}).v == {1, 2}
    for value in [tp({1, "2"}), tp({True}), [1, 2], (1, 2)]:
        with pytest.raises(StrictError):
            M.from_dict({"v": value})


def test_strict_error_message() -> None:
    with pytest.raises(StrictError) as exc:
        StrictAddress.from_dict({"city": "a", "zip": "1"})
    assert isinstance(exc.value, UnparseableError)
    assert str(exc.value) == "Unable to parse '1' as int (conversions are disabled by strict mode)"


def test_strict_union() -> None:
    assert StrictUser.from_dict({**STRICT_OK, "nick": 5}).nick == 5
    with pytest.raises(UnparseableError):
        StrictUser.from_dict({**STRICT_OK, "nick": "5"})


def test_nested_model_uses_its_own_config() -> None:
    class Inner(DantistModel, config=Config(strict=True)):
        x: int

    class Outer(DantistModel):
        inner: Inner

    for got in both(Outer, {"inner": {"x": 5}}):
        assert got.inner.x == 5
    for got in both(Outer, {"inner": {"x": "5"}}):
        assert isinstance(got, StrictError)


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


# ---------- alias factory ----------


@pytest.mark.parametrize(
    ("name", "camel", "pascal"),
    [
        ("id", "id", "Id"),
        ("user_id", "userId", "UserId"),
        ("created_at_utc", "createdAtUtc", "CreatedAtUtc"),
        ("http_URL", "httpURL", "HttpURL"),
    ],
)
def test_case_functions(name: str, camel: str, pascal: str) -> None:
    assert to_camel(name) == camel
    assert to_pascal(name) == pascal


class Camel(DantistModel, config=Config(alias_factory=to_camel, forbid_extra=True)):
    user_id: int
    created_at: str = ""


def test_alias_factory_reads_generated_keys() -> None:
    for got in both(Camel, {"userId": "1", "createdAt": "now"}):
        assert (got.user_id, got.created_at) == (1, "now")


def test_alias_factory_field_name_is_extra() -> None:
    for got in both(Camel, {"userId": 1, "user_id": 2}):
        assert isinstance(got, ExtraFieldError)
        assert got.fields == ["user_id"]


def test_alias_factory_missing_reports_generated_key() -> None:
    for got in both(Camel, {}):
        assert isinstance(got, MissingFieldError)
        assert str(got) == "Missing required field 'userId'"
        assert got.field.name == "user_id"


def test_alias_factory_to_dict() -> None:
    got = Camel.from_dict({"userId": 1})
    assert got.to_dict() == {"userId": 1, "createdAt": ""}
    assert Camel.from_dict(got.to_dict()).user_id == 1


def test_alias_factory_gets_field_name() -> None:
    class M(DantistModel, config=Config(alias_factory=str.upper)):
        a_b: int

    for got in both(M, {"A_B": 1}):
        assert got.a_b == 1


def test_explicit_alias_wins_over_factory() -> None:
    class M(DantistModel, config=Config(alias_factory=to_camel)):
        user_id: A[int, Field("uid")]
        user_name: str

    for got in both(M, {"uid": 1, "userName": "a"}):
        assert (got.user_id, got.user_name) == (1, "a")


def test_alias_factory_on_one_field() -> None:
    class M(DantistModel):
        user_id: A[int, Config(alias_factory=to_camel)]
        user_name: str

    for got in both(M, {"userId": 1, "user_name": "a"}):
        assert (got.user_id, got.user_name) == (1, "a")


def test_alias_factory_inherited() -> None:
    class Child(Camel):
        last_seen: int = 0

    for got in both(Child, {"userId": 1, "lastSeen": 2}):
        assert (got.user_id, got.last_seen) == (1, 2)


def test_alias_factory_overridden_in_subclass() -> None:
    class Child(Camel, config=Config(alias_factory=to_pascal)):
        pass

    for got in both(Child, {"UserId": 1}):
        assert got.user_id == 1
    # The parent keeps its own keys
    assert Camel.from_dict({"userId": 1}).user_id == 1


def test_alias_factory_disabled_in_subclass() -> None:
    # None means "not set" and keeps the parent's factory, an identity function turns it off
    class Child(Camel, config=Config(alias_factory=str)):
        pass

    for got in both(Child, {"user_id": 1}):
        assert got.user_id == 1


def test_alias_factory_from_base_class() -> None:
    class Base(DantistModel, config=Config(alias_factory=to_camel)):
        pass

    class Inner(Base):
        zip_code: int

    class Outer(Base):
        home_address: Inner
        old_addresses: list[Inner]

    data = {"homeAddress": {"zipCode": 1}, "oldAddresses": [{"zipCode": 2}]}
    for got in both(Outer, data):
        assert got.home_address.zip_code == 1
        assert got.old_addresses[0].zip_code == 2
        assert got.to_dict() == data


def test_nested_model_keeps_its_own_keys() -> None:
    class Inner(DantistModel):
        zip_code: int

    class Outer(DantistModel, config=Config(alias_factory=to_camel)):
        home_address: Inner

    for got in both(Outer, {"homeAddress": {"zip_code": 1}}):
        assert got.home_address.zip_code == 1
