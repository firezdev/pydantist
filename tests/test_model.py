import json
from typing import Any, ClassVar

import pytest
from conftest import RUST, both

from pydantist import (
    A,
    Config,
    DantistModel,
    Field,
    MissingFieldError,
    UnparseableError,
)


class Address(DantistModel):
    city: str
    zip: int


class User(DantistModel):
    name: str
    age: int
    address: Address
    friends: list[Address]
    places: dict[str, Address]
    best: Address | None
    count: ClassVar[int] = 0

    def __init__(self, name: str) -> None:
        self.name = name
        self.age = 0


class Node(DantistModel):
    value: int
    children: list["Node"]


DATA = {
    "name": "Bob",
    "age": "42",
    "address": {"city": "Paris", "zip": "75001"},
    "friends": [{"city": "a", "zip": 1}, {"city": "b", "zip": "2"}],
    "places": {"home": {"city": "c", "zip": 3}},
    "best": None,
}


def test_from_dict_and_from_json() -> None:
    for user in both(User, DATA):
        assert type(user) is User
        assert (user.name, user.age) == ("Bob", 42)
        assert type(user.address) is Address
        assert (user.address.city, user.address.zip) == ("Paris", 75001)
        assert [f.zip for f in user.friends] == [1, 2]
        assert user.places["home"].zip == 3
        assert user.best is None


def test_from_json_bytes() -> None:
    assert Address.from_json(b'{"city": "a", "zip": "1"}').zip == 1


def test_own_init_untouched() -> None:
    user = User("x")
    assert (user.name, user.age) == ("x", 0)
    assert not hasattr(user, "address")


def test_init_not_called() -> None:
    class Loud(DantistModel):
        x: int

        def __init__(self) -> None:
            raise AssertionError("__init__ must not be called")

    assert Loud.from_dict({"x": 1}).x == 1


def test_classvar_is_not_a_field() -> None:
    user = User.from_dict({**DATA, "count": 5})
    assert "count" not in vars(user)
    assert User.count == 0


def test_input_not_mutated() -> None:
    data = {"city": "a", "zip": "1", "extra": 1}
    Address.from_dict(data)
    assert data == {"city": "a", "zip": "1", "extra": 1}


def test_extra_keys_ignored_by_default() -> None:
    for got in both(Address, {"city": "a", "zip": 1, "other": 2}):
        assert not hasattr(got, "other")


def test_missing_field() -> None:
    for got in both(Address, {"city": "a"}):
        assert isinstance(got, MissingFieldError)
        assert isinstance(got, KeyError)
        assert str(got) == "Missing required field 'zip'"
        assert got.field.name == "zip"


def test_missing_nested_field() -> None:
    with pytest.raises(MissingFieldError):
        User.from_dict({**DATA, "address": {"city": "a"}})


def test_nested_model_from_json_string() -> None:
    for value in ('{"city": "a", "zip": "1"}', b'{"city": "a", "zip": "1"}'):
        user = User.from_dict({**DATA, "best": value})
        assert type(user.best) is Address and user.best.zip == 1


def test_nested_model_instance_kept() -> None:
    address = Address.from_dict({"city": "a", "zip": 1})
    assert User.from_dict({**DATA, "best": address}).best is address


def test_nested_model_bad_type() -> None:
    with pytest.raises(UnparseableError):
        User.from_dict({**DATA, "best": 5})


def test_recursive_model() -> None:
    data = {"value": "1", "children": [{"value": 2, "children": [{"value": "3", "children": []}]}]}
    for node in both(Node, data):
        assert node.children[0].children[0].value == 3


def test_inherited_fields() -> None:
    class Base(DantistModel):
        a: int

    class Child(Base):
        b: str

    child = Child.from_dict({"a": "1", "b": 2})
    assert type(child) is Child
    assert (child.a, child.b) == (1, "2")
    # The parent keeps its own fields and returns its own type
    base = Base.from_dict({"a": "1", "b": 2})
    assert type(base) is Base
    assert not hasattr(base, "b")


def test_parent_built_first_does_not_affect_child() -> None:
    class Base(DantistModel):
        a: int

    class Child(Base):
        b: int

    Base.from_dict({"a": 1})
    with pytest.raises(MissingFieldError):
        Child.from_dict({"a": 1})


def test_property_setter_and_slots() -> None:
    class WithProp(DantistModel):
        __slots__ = ("_x",)
        x: int

        @property
        def x(self) -> int:
            return self._x

        @x.setter
        def x(self, value: int) -> None:
            self._x = value * 10

    assert WithProp.from_dict({"x": "2"}).x == 20


def test_custom_setattr_is_used() -> None:
    class Logged(DantistModel):
        x: int
        log: ClassVar[list] = []

        def __setattr__(self, name: str, value: Any) -> None:
            self.log.append(name)
            super().__setattr__(name, value)

    Logged.from_dict({"x": 1})
    assert Logged.log == ["x"]


@pytest.mark.parametrize("data", [[1], "zip", None, '{"city": "a", "zip": 1}', b'{"city": "a", "zip": 1}'])
def test_from_dict_requires_dict(data: Any) -> None:
    with pytest.raises(UnparseableError):
        Address.from_dict(data)


def test_subclass_instance_for_model_field() -> None:
    class Special(Address):
        pass

    special = Special.from_dict({"city": "a", "zip": 1})
    assert User.from_dict({**DATA, "best": special}).best is special


def test_other_model_instance_for_model_field() -> None:
    other = Node.from_dict({"value": 1, "children": []})
    with pytest.raises(UnparseableError):
        User.from_dict({**DATA, "best": other})


# ---------- default values ----------


class WithDefaults(DantistModel):
    required: str
    x: int = 1
    user_id: A[int, Field(alias="userId")] = 0


class ChildDefaults(WithDefaults):
    x: int = 2


def test_default_value_used_when_missing() -> None:
    for got in both(WithDefaults, {"required": "a"}):
        assert (got.x, got.user_id) == (1, 0)
        # Taken from the class, not stored in the instance
        assert vars(got) == {"required": "a"}


def test_given_value_replaces_default() -> None:
    for got in both(WithDefaults, {"required": "a", "x": "5", "userId": "7"}):
        assert (got.x, got.user_id) == (5, 7)


def test_subclass_overrides_default() -> None:
    for got in both(ChildDefaults, {"required": "a"}):
        assert got.x == 2


def test_field_without_default_still_required() -> None:
    for got in both(WithDefaults, {"x": 1}):
        assert isinstance(got, MissingFieldError)
        assert got.field.name == "required"


def test_property_is_not_a_default() -> None:
    class WithProp(DantistModel):
        __slots__ = ("_v",)
        v: int

        @property
        def v(self) -> int:
            return self._v

        @v.setter
        def v(self, value: int) -> None:
            self._v = value

    with pytest.raises(MissingFieldError):
        WithProp.from_dict({})


# ---------- default factories ----------

# rustdantist 0.5 skips such fields only by has_default, so a mutable default is required there
NEEDS_CORE_FACTORY = pytest.mark.xfail(RUST, reason="Rust core calls field factories from schema 6", strict=True)


class WithMutable(DantistModel):
    tags: list[str] = []  # noqa: RUF012
    meta: dict[str, list[int]] = {"a": []}  # noqa: RUF012
    seen: set[int] = set()  # noqa: RUF012
    point: tuple[int, int] = (0, 0)
    log: ClassVar[list[str]] = []


@NEEDS_CORE_FACTORY
def test_mutable_default_copied_for_each_instance() -> None:
    for a, b in zip(both(WithMutable, {}), both(WithMutable, {})):
        a.tags.append("x")
        a.meta["a"].append(1)
        a.seen.add(1)
        assert (b.tags, b.meta, b.seen) == ([], {"a": []}, set())
    assert (WithMutable.tags, WithMutable.meta, WithMutable.seen) == ([], {"a": []}, set())


@NEEDS_CORE_FACTORY
def test_mutable_default_stored_in_instance() -> None:
    for got in both(WithMutable, {}):
        assert set(vars(got)) == {"tags", "meta", "seen"}
        # Hashable defaults are immutable and still come from the class
        assert got.point == (0, 0)


def test_given_value_replaces_mutable_default() -> None:
    class M(DantistModel):
        tags: list[int] = []  # noqa: RUF012
        meta: dict[str, int] = {"a": 1}  # noqa: RUF012

    for got in both(M, {"tags": ["1"], "meta": {}}):
        assert (got.tags, got.meta) == ([1], {})


def test_class_var_is_not_copied() -> None:
    assert "log" not in {f.name for f in WithMutable._fields()}


def test_auto_field_factory_off_keeps_class_default() -> None:
    class Shared(DantistModel, config=Config(auto_field_factory=False)):
        tags: list[str] = []  # noqa: RUF012

    for got in both(Shared, {}):
        assert got.tags is Shared.tags


@NEEDS_CORE_FACTORY
def test_mutable_default_in_to_dict() -> None:
    class M(DantistModel):
        tags: list[str] = []  # noqa: RUF012

    got = M.from_dict({})
    got.tags.append("x")
    assert M.from_dict({}).to_dict() == {"tags": []}
    assert got.to_dict() == {"tags": ["x"]}


@NEEDS_CORE_FACTORY
def test_explicit_default_factory() -> None:
    calls = []

    def make() -> list[int]:
        calls.append(1)
        return [len(calls)]

    class M(DantistModel):
        ids: A[list[int], Field(default_factory=make)]

    assert M.from_dict({}).ids == [1]
    assert M.from_dict({}).ids == [2]
    assert M.from_dict({"ids": ["7"]}).ids == [7]
    assert len(calls) == 2


@pytest.mark.xfail(reason="from_dict checks the class default before default_factory", strict=True)
def test_explicit_factory_wins_over_class_default() -> None:
    class M(DantistModel):
        ids: A[list[int], Field(default_factory=lambda: [1])] = []  # noqa: RUF012

    for got in both(M, {}):
        assert got.ids == [1]


# ---------- to_dict ----------


class Profile(DantistModel):
    user_id: A[int, Field(alias="userId")]
    active: bool = False
    score: int = 0
    tags: list[str]
    meta: dict[str, Address]
    address: Address
    friends: list[Address]

    def __init__(self, user_id: int) -> None:
        self.user_id = user_id


PROFILE = {
    "userId": "1",
    "tags": ["a"],
    "meta": {"home": {"city": "c", "zip": "3"}},
    "address": {"city": "P", "zip": "1"},
    "friends": [{"city": "Q", "zip": 2}],
}


def test_to_dict() -> None:
    assert Profile.from_dict(PROFILE).to_dict() == {
        "userId": 1,
        "active": False,
        "score": 0,
        "tags": ["a"],
        "meta": {"home": {"city": "c", "zip": 3}},
        "address": {"city": "P", "zip": 1},
        "friends": [{"city": "Q", "zip": 2}],
    }


def test_to_dict_round_trip() -> None:
    data = Profile.from_dict(PROFILE).to_dict()
    assert Profile.from_dict(data).to_dict() == data
    assert Profile.from_json(json.dumps(data)).to_dict() == data


def test_to_dict_copies_containers() -> None:
    profile = Profile.from_dict(PROFILE)
    data = profile.to_dict()
    data["tags"].append("x")
    data["friends"].clear()
    assert profile.tags == ["a"]
    assert len(profile.friends) == 1


def test_to_dict_keeps_other_values() -> None:
    value = object()

    class M(DantistModel):
        v: Any

    assert M.from_dict({"v": value}).to_dict()["v"] is value


def test_to_dict_field_not_set() -> None:
    with pytest.raises(MissingFieldError) as exc:
        Profile(1).to_dict()
    assert exc.value.field.name == "tags"


class TaggedAddress(Address):
    tag: str


class ShortAddress(Address):
    def to_dict(self) -> dict:
        return {"short": self.city}


def test_to_dict_subclass_instance_uses_its_own_fields() -> None:
    tagged = TaggedAddress.from_dict({"city": "a", "zip": 1, "tag": "t"})
    profile = Profile.from_dict({**PROFILE, "address": tagged, "friends": [tagged]})
    data = profile.to_dict()
    assert data["address"] == data["friends"][0] == {"city": "a", "zip": 1, "tag": "t"}


def test_to_dict_calls_overridden_to_dict_of_nested_model() -> None:
    short = ShortAddress.from_dict({"city": "a", "zip": 1})
    data = Profile.from_dict({**PROFILE, "address": short, "meta": {"x": short}}).to_dict()
    assert data["address"] == data["meta"]["x"] == {"short": "a"}


def test_to_dict_model_inside_any() -> None:
    class M(DantistModel):
        v: Any

    address = Address.from_dict({"city": "a", "zip": 1})
    assert M.from_dict({"v": [address, {"k": address}]}).to_dict() == {
        "v": [{"city": "a", "zip": 1}, {"k": {"city": "a", "zip": 1}}]
    }


class Custom(DantistModel):
    x: int

    @classmethod
    def from_dict(cls, data: dict) -> "Custom":
        instance = super().from_dict({**data, "x": data["x"] * 2})
        return instance


def test_overridden_from_dict_is_kept() -> None:
    assert Custom.from_dict({"x": 1}).x == 2
    assert Custom.from_json('{"x": 1}').x == 2
    assert Custom.from_dict({"x": 1}).x == 2


class CustomChild(Custom):
    y: int = 0


def test_overridden_from_dict_is_inherited() -> None:
    for got in both(CustomChild, {"x": 1, "y": "3"}):
        assert type(got) is CustomChild
        assert (got.x, got.y) == (2, 3)


class Plain(DantistModel):
    x: int


def test_super_from_dict_builds_subclass() -> None:
    # The parent's from_dict is already in use before the subclass appears
    assert Plain.from_dict({"x": 1}).x == 1

    class Doubled(Plain):
        @classmethod
        def from_dict(cls, data: dict) -> "Doubled":
            return super().from_dict({**data, "x": data["x"] * 2})

    for got in both(Doubled, {"x": 1}):
        assert type(got) is Doubled
        assert got.x == 2
    assert type(Plain.from_dict({"x": 1})) is Plain


class HoldsCustom(DantistModel):
    one: Custom
    many: list[Custom]


def test_nested_model_uses_overridden_from_dict() -> None:
    for got in both(HoldsCustom, {"one": {"x": 1}, "many": [{"x": 2}]}):
        assert (got.one.x, got.many[0].x) == (2, 4)


class FromDictMixin:
    @classmethod
    def from_dict(cls, data: dict) -> Any:
        instance = super().from_dict(data)  # type: ignore[misc]
        instance.x += 100
        return instance


class WithMixin(FromDictMixin, DantistModel):
    x: int


def test_from_dict_from_mixin() -> None:
    for got in both(WithMixin, {"x": 1}):
        assert got.x == 101


def test_invalid_json() -> None:
    with pytest.raises(ValueError):
        Address.from_json("{")
