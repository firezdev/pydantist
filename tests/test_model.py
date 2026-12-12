from typing import Any, ClassVar

import pytest
from conftest import RUST, both

from pydantist import DantistModel, MissingFieldError, UnparseableError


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


@pytest.mark.xfail(not RUST, reason="pure Python path checks only `in`, not that data is a dict", strict=True)
@pytest.mark.parametrize("data", [[1], "zip", None])
def test_from_dict_requires_dict(data: Any) -> None:
    with pytest.raises(ValueError):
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


@pytest.mark.xfail(reason="default values are not supported yet", strict=True)
def test_default_value_used_when_missing() -> None:
    class WithDefault(DantistModel):
        x: int = 5

    assert WithDefault.from_dict({}).x == 5


class Custom(DantistModel):
    x: int

    @classmethod
    def from_dict(cls, data: dict) -> "Custom":
        instance = super().from_dict({**data, "x": data["x"] * 2})
        return instance


@pytest.mark.xfail(RUST, reason="Rust core replaces an overridden from_dict and skips it in from_json", strict=True)
def test_overridden_from_dict_is_kept() -> None:
    assert Custom.from_dict({"x": 1}).x == 2
    assert Custom.from_json('{"x": 1}').x == 2
    assert Custom.from_dict({"x": 1}).x == 2


def test_invalid_json() -> None:
    with pytest.raises(ValueError):
        Address.from_json("{")
