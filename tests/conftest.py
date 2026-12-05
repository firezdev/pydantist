import json
from typing import Any

import pytest

from pydantist import _native
from pydantist import format as fmt

RUST = _native.AVAILABLE


def pytest_report_header() -> str:
    return f"pydantist core: {'rust' if RUST else 'python'}"


def both(cls: Any, data: Any) -> list[Any]:
    """
    Result of from_dict(data) and from_json(json.dumps(data)): the Rust core
    has a separate JSON path, so both must behave the same.
    """
    out = []
    for call, arg in ((cls.from_dict, data), (cls.from_json, json.dumps(data))):
        try:
            out.append(call(arg))
        except Exception as e:  # noqa: BLE001
            out.append(e)
    return out


@pytest.fixture
def registry():
    """Restores the global converter registry after a test registers its own rules."""
    saved = {src: dict(rules) for src, rules in fmt._registry.items()}
    inheritable, strict_safe = set(fmt._inheritable), set(fmt._strict_safe)
    yield
    fmt._registry.clear()
    fmt._registry.update(saved)
    fmt._inheritable.clear()
    fmt._inheritable.update(inheritable)
    fmt._strict_safe.clear()
    fmt._strict_safe.update(strict_safe)
    fmt._find.cache_clear()
