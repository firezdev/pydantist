# pydantist

[![AI-DECLARATION: assist](https://img.shields.io/badge/䷼%20AI--DECLARATION-assist-fef9c3?labelColor=fef9c3)](https://ai-declaration.md)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![PyPI](https://img.shields.io/pypi/v/pydantist)](https://pypi.org/project/pydantist/)
![Downloads](https://img.shields.io/pypi/dm/pydantist)

Lightweight and dependency-free alternative to pydantic.

![becnhmark](benchmark.svg)

```py
from pydantist import DantistModel

class User(DantistModel):
    name: str
    age: int
    active: bool

    def __init__(self, name: str, age: int):
        self.name = name
        self.age = age
        self.active = True


user = User('Foo', 30)
print(user.name)  # Foo
print(user.age)  # 30
print(user.active)  # True

user = User.from_dict({'name': 'Bar', 'age': '67', 'active': 'no'})
print(user.name)  # Bar
print(user.age)  # 67
print(user.active)  # False
```

## Key features
 - Set your own **`__init__`** - pydantist doesn't touch it
 - Typed containers - `list[int]` / `dict[str, float]`, nested like `list[list[int]]`
 - Strict mode, field aliases (camelCase keys in one line), default values and `to_dict`
 - Custom converters registry - you can easily add your own type
 - Lightweight and zero dependencies - the whole lib is about 11 KB
 - Optional Rust core for speed - `pydantist[rust]`

## Custom converters

```py
from pydantist import DantistModel, register_converter


class RGB:
    def __init__(self, r: int, g: int, b: int):
        self.r, self.g, self.b = r, g, b
    
    @classmethod
    def from_hex(cls, value: str) -> "RGB":
        value = value.removeprefix("#")
        return cls(*(int(value[i:i + 2], 16) for i in (0, 2, 4)))

register_converter(str, RGB, RGB.from_hex)

class Theme(DantistModel):
    background: RGB

theme = Theme.from_dict({"background": "#1e1e2e"})
print(theme.background.r)  # 30
```

Converters are used only for the exact types they are registered for.
To apply a converter to subclasses too, add the parent class to the allow-list.
The converter gets the field type as its second argument, so one converter builds both `RGB` and `RGBA`:
```py
from pydantist.format import allow_inherit

register_converter(str, RGB, lambda value, target_type: target_type.from_hex(value))
allow_inherit(RGB)

class RGBA(RGB):
    def __init__(self, r: int, g: int, b: int, a: int):
        super().__init__(r, g, b)
        self.a = a

    @classmethod
    def from_hex(cls, value: str) -> "RGBA":
        value = value.removeprefix("#")
        return cls(*(int(value[i:i + 2], 16) for i in (0, 2, 4, 6)))


class Theme(DantistModel):
    background: RGB
    overlay: RGBA

theme = Theme.from_dict({"background": "#1e1e2e", "overlay": "#00000080"})
print(theme.background.r)  # 30
print(theme.overlay.a)  # 128
```

## Config

Options come in two kinds: `Config` sets how a model (or a single field) is validated,
and `Field` describes one field of the data.

### Model config

Model options are set with `Config` in the class header. A subclass inherits its parent's config and can change part of it.

```py
from pydantist import Config, DantistModel


class User(DantistModel, config=Config(strict=True, forbid_extra=True)):
    name: str
    age: int


User.from_dict({"name": "Bob", "age": 30})    # ok
User.from_dict({"name": "Bob", "age": "30"})  # StrictError: no conversions in strict mode
User.from_dict({"name": "Bob", "age": 30, "admin": True})  # ExtraFieldError
```

| Option | Default | Meaning |
|---|---|---|
| `strict` | `False` | No conversions: a value must already have the field's type. Items of `list` and `dict` are checked too |
| `strict_allow_subclasses` | `False` | With `strict`, also accept subclasses of the field's type, e.g. `bool` for `int` |
| `forbid_extra` | `False` | Raise `ExtraFieldError` for keys the model doesn't have |
| `auto_field_factory` | `True` | Give every instance its own copy of a mutable default, see [Default values](#default-values) |
| `alias_factory` | `None` | Function that makes the data key from a field name, see [Field aliases](#field-aliases) |

A single field can have its own config with `A` (short for `typing.Annotated`):

```py
from pydantist import A, Config, DantistModel


class Order(DantistModel):
    id: A[int, Config(strict=True)]  # strict only for this field
    amount: float                    # "9.99" is still converted


Order.from_dict({"id": 1, "amount": "9.99"}).amount  # 9.99
```

To share options across a project, put them in a base class and inherit your models from it:

```py
from pydantist import Config, DantistModel


class Model(DantistModel, config=Config(forbid_extra=True)):
    pass


class User(Model):  # forbid_extra=True
    name: str


class Event(Model, config=Config(strict=True)):  # forbid_extra=True and strict=True
    kind: str
```

### Field config

`Field` goes into `A[...]` next to the field's type, and can be combined with a `Config` there:

```py
from pydantist import A, Config, DantistModel, Field


class Post(DantistModel):
    post_id: A[int, Field("postId")]
    tags: A[list[str], Field(default_factory=list)]
    views: A[int, Field("viewCount"), Config(strict=True)]


post = Post.from_dict({"postId": 1, "viewCount": 10})
print(post.post_id, post.tags, post.views)  # 1 [] 10
```

| Option | Default | Meaning |
|---|---|---|
| `alias` | `None` | Key of the field in the data, the first positional argument. See [Field aliases](#field-aliases) |
| `default_factory` | `None` | Function called for every instance when the key is missing. See [Default values](#default-values) |

## Field aliases

Use `Field` when the key in the data differs from the attribute name:

```py
from pydantist import A, DantistModel, Field


class User(DantistModel):
    user_id: A[int, Field("userId")]   # same as Field(alias="userId")


user = User.from_dict({"userId": "7"})
print(user.user_id)    # 7
print(user.to_dict())  # {'userId': 7}
```

To build keys from all field names at once, set `alias_factory`. A function from `pydantist.alias_factories`
(`to_camel`, `to_pascal`) or any `str -> str` function works, and an explicit `Field` alias still wins:

```py
from pydantist import A, Config, DantistModel, Field
from pydantist.alias_factories import to_camel


class Order(DantistModel, config=Config(alias_factory=to_camel)):
    order_id: int
    created_at: str
    total: A[float, Field("sum")]


order = Order.from_dict({"orderId": 1, "createdAt": "today", "sum": 9.99})
print(order.to_dict())  # {'orderId': 1, 'createdAt': 'today', 'sum': 9.99}
```

## Default values

A class attribute is the default for a field that is missing from the data:

```py
from pydantist import A, DantistModel, Field


class Post(DantistModel):
    title: str
    draft: bool = True
    tags: list[str] = []
    views: A[list[int], Field(default_factory=lambda: [0])]


post = Post.from_dict({"title": "Hello"})
print(post.draft, post.tags, post.views)  # True [] [0]
```

Mutable defaults (`list`, `dict`, `set` and other unhashable values, and model instances) are copied for every instance,
so `post.tags.append(...)` never changes another post. Turn it off with `Config(auto_field_factory=False)`.
`Field(default_factory=...)` calls the function for every instance; linters such as ruff (`RUF012`)
don't warn about it, unlike `tags: list[str] = []`.

Defaults are used only by `from_dict` and `from_json`. Your own `__init__` sets fields itself.

## Serialization

`to_dict()` returns a dict with the same keys `from_dict` reads (aliases included).
Nested models become dicts, lists and dicts are copied:

```py
from pydantist import DantistModel


class Address(DantistModel):
    city: str


class User(DantistModel):
    name: str
    address: Address


user = User.from_json('{"name": "Bob", "address": {"city": "Paris"}}')
print(user.to_dict())  # {'name': 'Bob', 'address': {'city': 'Paris'}}
```

## Errors

| Exception | Base | Raised when |
|---|---|---|
| `UnparseableError` | `ValueError` | A value can't be converted to the field's type |
| `StrictError` | `UnparseableError` | A value has a wrong type in strict mode |
| `MissingFieldError` | `KeyError` | A required field is missing from the data, or is not set in `to_dict` |
| `ExtraFieldError` | `KeyError` | The data has unknown keys and `forbid_extra` is on |

A converter that gets a wrong value, e.g. `"abc"` for `int`, raises a plain `ValueError`.

## Installation
Requires Python 3.11+.

### uv
```bash
uv add pydantist
```

### pip
```bash
pip install pydantist
```

### Rust core
The optional [rustdantist](https://github.com/firezdev/rustdantist) core validates the same models several times faster.
Nothing changes in your code: pydantist uses it when it is installed.
```bash
uv add "pydantist[rust]"
```
Set `PYDANTIST_NO_RUST=1` to turn the core off.

## Roadmap
 - [x] `to_dict`
 - [x] Strict mode
 - [ ] `to_json`
 - [ ] `set` and `tuple` fields
 - [ ] Custom field validators/serializers (like pydantic)
 - [ ] Extended and meaningful exceptions
