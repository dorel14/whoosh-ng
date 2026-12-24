"""Tests for entry-point plugin discovery (canonical group, legacy, isolation)."""

from __future__ import annotations

import logging
import warnings
from importlib.metadata import entry_points

import pytest

from whoosh.plugins.manager import CANONICAL_GROUP, Plugin, PluginManager

EXPECTED = {
    "whoosh_autocomplete",
    "whoosh_vector",
    "whoosh_fastapi",
    "whoosh_observability",
    "whoosh_admin",
}


class _EP:
    def __init__(self, name: str, target: object) -> None:
        self.name = name
        self._target = target

    def load(self) -> object:
        if isinstance(self._target, Exception):
            raise self._target
        return self._target


def _patch(monkeypatch: pytest.MonkeyPatch, groups: dict[str, list[_EP]]) -> None:
    class Eps:
        def select(self, group: str = "") -> list[_EP]:
            return groups.get(group, [])

    monkeypatch.setattr("importlib.metadata.entry_points", lambda: Eps())


class _Good(Plugin):
    name = "good"
    version = "1.0.0"


class _Other(Plugin):
    name = "other"
    version = "1.0.0"


class _Unavailable(Plugin):
    name = "unavailable"
    version = "1.0.0"

    @classmethod
    def is_available(cls) -> bool:
        return False


class _NeedsArgs(Plugin):
    name = "needs-args"
    version = "1.0.0"

    def __init__(self, required: int) -> None:
        self.required = required


def test_installed_entry_points_all_declared() -> None:
    names = {ep.name for ep in entry_points(group=CANONICAL_GROUP)}
    assert names >= EXPECTED


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_installed_entry_point_loads_plugin(name: str) -> None:
    (ep,) = [e for e in entry_points(group=CANONICAL_GROUP) if e.name == name]
    plugin_cls = ep.load()
    assert issubclass(plugin_cls, Plugin)
    if not plugin_cls.is_available():
        pytest.skip(f"optional dependency of {name} missing")
    assert isinstance(plugin_cls(), Plugin)


def test_load_real_entry_points_strict() -> None:
    manager = PluginManager()
    manager._load(CANONICAL_GROUP, strict=True)
    assert set(manager.list_plugins()) <= EXPECTED
    assert "whoosh_autocomplete" in manager.list_plugins()


def test_legacy_groups_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    legacy = ("whoosh.plugins", "whoosh.datasources", "whoosh.middlewares")
    _patch(monkeypatch, {**{g: [_EP("old", _Good)] for g in legacy}, CANONICAL_GROUP: []})
    monkeypatch.setattr(PluginManager, "default", None)
    PluginManager.load_plugins()
    assert PluginManager.default is not None
    assert PluginManager.default.list_plugins() == []


def test_no_warning_on_canonical_group(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch(monkeypatch, {CANONICAL_GROUP: [_EP("good", _Good)]})
    manager = PluginManager()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        manager._load(CANONICAL_GROUP)
    assert manager.list_plugins() == ["good"]


def test_failure_isolation(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _patch(
        monkeypatch,
        {
            CANONICAL_GROUP: [
                _EP("import-fail", ImportError("nope")),
                _EP("not-plugin", int),
                _EP("needs-args", _NeedsArgs),
                _EP("unavailable", _Unavailable),
                _EP("good", _Good),
                _EP("other", _Other),
            ]
        },
    )
    manager = PluginManager()
    with caplog.at_level(logging.WARNING, logger="whoosh.plugins.manager"):
        manager._load(CANONICAL_GROUP)
    assert manager.list_plugins() == ["good", "other"]
    skipped = [r for r in caplog.records if "Skipping plugin" in r.getMessage()]
    assert len(skipped) == 3
    assert all(r.exc_info for r in skipped)


def test_strict_reraises(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch(monkeypatch, {CANONICAL_GROUP: [_EP("bad", ImportError("nope")), _EP("good", _Good)]})
    manager = PluginManager()
    with pytest.raises(RuntimeError, match="Failed to load plugin 'bad'"):
        manager._load(CANONICAL_GROUP, strict=True)
