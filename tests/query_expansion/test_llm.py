"""Tests for the LLM query expander and its ``query_expansion.llm`` config."""

from __future__ import annotations

import logging
import sys
import time
import types
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from whoosh_modern.config.engine import ConfigEngine
from whoosh_modern.query_expansion import (
    DictionaryExpander,
    ExpansionExplanation,
    ExpansionGenerator,
    LLMExpander,
    MultiSourceExpander,
)
from whoosh_modern.query_expansion.llm import DEFAULT_PROMPT, parse_terms, resolve_generator


class _Gen:
    def __init__(self, answer: Any = "feline, kitten") -> None:
        self.answer = answer
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> Any:
        self.prompts.append(prompt)
        return self.answer


def _terms(expander: LLMExpander, *terms: str) -> list[str]:
    return [t.term for t in expander.expand(list(terms))]


class TestParsing:
    @pytest.mark.parametrize(
        "answer",
        [
            '["feline", "kitten"]',
            '```json\n["feline", "kitten"]\n```',
            '{"terms": ["feline", "kitten"]}',
            "feline, kitten",
            "feline; kitten",
            "feline\nkitten",
            "1. feline\n2) kitten",
            "- feline\n* kitten",
            "Here are some terms:\n- feline\n- kitten",
            "\"feline\", 'kitten'",
            ["feline", "kitten"],
        ],
    )
    def test_formats(self, answer: Any) -> None:
        assert parse_terms(answer) == ["feline", "kitten"]

    def test_invalid_json_falls_back_to_text(self) -> None:
        assert parse_terms('["feline", kitten') == ["feline", "kitten"]

    def test_json_dict_without_list(self) -> None:
        assert parse_terms('{"a": 1}') == []

    def test_dedup_case_and_multiword(self) -> None:
        assert parse_terms("Ice cream, ICE, cream") == ["ice", "cream"]

    def test_keep_case(self) -> None:
        assert parse_terms("Paris", lowercase=False) == ["Paris"]

    def test_long_and_empty_items_dropped(self) -> None:
        assert parse_terms("a" * 41 + ", ,ok", max_length=40) == ["ok"]

    def test_empty_answer(self) -> None:
        assert parse_terms("") == []


class TestLLMExpander:
    def test_protocol(self) -> None:
        assert isinstance(_Gen(), ExpansionGenerator)

    def test_prompt_templating(self) -> None:
        gen = _Gen()
        exp = LLMExpander(gen, max_terms=3, prompt="N={max_terms} Q={query} {other}")
        exp.expand(["red", "cat"])
        assert gen.prompts == ["N=3 Q=red cat {other}"]
        assert LLMExpander(gen).build_prompt("x") == DEFAULT_PROMPT.replace("{query}", "x").replace(
            "{max_terms}", "5"
        )

    def test_terms_weight_and_source(self) -> None:
        out = LLMExpander(_Gen(), weight=0.2).expand(["cat"])
        assert [(t.term, t.weight, t.source, t.original) for t in out] == [
            ("feline", 0.2, "llm", None),
            ("kitten", 0.2, "llm", None),
        ]

    def test_default_weight_is_low(self) -> None:
        assert LLMExpander(_Gen()).weight < 0.5

    def test_originals_removed_and_cap(self) -> None:
        exp = LLMExpander(_Gen("Cat, a, b, c, d"), max_terms=2)
        assert _terms(exp, "cat") == ["a", "b"]

    def test_empty_query(self) -> None:
        gen = _Gen()
        assert LLMExpander(gen).expand([]) == []
        assert gen.prompts == []

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"weight": 0},
            {"weight": 1.5},
            {"max_terms": 0},
            {"cache_size": -1},
            {"timeout": 0},
            {"on_error": "boom"},
            {"prompt": "no placeholder"},
        ],
    )
    def test_invalid_arguments(self, kwargs: dict[str, Any]) -> None:
        with pytest.raises(ValueError, match="must"):
            LLMExpander(_Gen(), **kwargs)

    def test_not_callable(self) -> None:
        with pytest.raises(TypeError):
            LLMExpander("nope")  # type: ignore[arg-type]

    def test_error_ignored_with_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        def boom(prompt: str) -> str:
            raise RuntimeError("down")

        with caplog.at_level(logging.WARNING):
            assert LLMExpander(boom).expand(["cat"]) == []
        assert "down" in caplog.text

    def test_error_raised(self) -> None:
        def boom(prompt: str) -> str:
            raise RuntimeError("down")

        with pytest.raises(RuntimeError, match="down"):
            LLMExpander(boom, on_error="raise").expand(["cat"])

    def test_failure_is_not_cached(self) -> None:
        calls = []

        def flaky(prompt: str) -> str:
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("once")
            return "feline"

        exp = LLMExpander(flaky)
        assert exp.expand(["cat"]) == []
        assert _terms(exp, "cat") == ["feline"]

    def test_timeout(self, caplog: pytest.LogCaptureFixture) -> None:
        def slow(prompt: str) -> str:
            time.sleep(0.5)
            return "feline"

        with caplog.at_level(logging.WARNING):
            assert LLMExpander(slow, timeout=0.05).expand(["cat"]) == []
        assert "did not answer" in caplog.text
        with pytest.raises(TimeoutError):
            LLMExpander(slow, timeout=0.05, on_error="raise").expand(["cat"])

    def test_timeout_fast_generator(self) -> None:
        assert _terms(LLMExpander(_Gen(), timeout=5), "cat") == ["feline", "kitten"]

    def test_cache_hit(self) -> None:
        gen = _Gen()
        exp = LLMExpander(gen)
        exp.expand(["cat"])
        exp.expand(["cat"])
        assert len(gen.prompts) == 1
        exp.expand(["dog"])
        assert len(gen.prompts) == 2

    def test_cache_disabled(self) -> None:
        gen = _Gen()
        exp = LLMExpander(gen, cache_size=0)
        exp.expand(["cat"])
        exp.expand(["cat"])
        assert len(gen.prompts) == 2

    def test_cache_is_lru(self) -> None:
        gen = _Gen()
        exp = LLMExpander(gen, cache_size=2)
        for q in ("a", "b", "a", "c", "a", "b"):
            exp.expand([q])
        # a,b,c miss; a hit; "a" kept, "b" evicted by c -> miss at the end.
        assert len(gen.prompts) == 4

    def test_multi_source(self) -> None:
        multi = MultiSourceExpander(
            [DictionaryExpander({"cat": ["pet"]}, weight=0.5), LLMExpander(_Gen("pet, feline"))]
        )
        out = {t.term: t for t in multi.expand(["cat"])}
        assert set(out) == {"pet", "feline"}
        assert out["pet"].source == "dictionary"
        assert out["feline"].source == "llm"

    def test_explanation_source(self) -> None:
        added = LLMExpander(_Gen()).expand(["cat"])
        expl = ExpansionExplanation(original_terms=["cat"], added=added)
        assert "source=llm" in str(expl)
        assert expl.to_dict()["added"][0]["source"] == "llm"


class TestResolveGenerator:
    def test_resolves(self) -> None:
        assert resolve_generator("json:dumps").__name__ == "dumps"  # type: ignore[attr-defined]

    @pytest.mark.parametrize("path", ["nocolon", ":x", "mod:"])
    def test_malformed(self, path: str) -> None:
        with pytest.raises(ValueError, match="package.module:callable"):
            resolve_generator(path)

    def test_missing_module_and_attr(self) -> None:
        with pytest.raises(ValueError, match="cannot resolve"):
            resolve_generator("no_such_module_xyz:f")
        with pytest.raises(ValueError, match="cannot resolve"):
            resolve_generator("json:nope")

    def test_not_callable(self) -> None:
        with pytest.raises(ValueError, match="not callable"):
            resolve_generator("json:__name__")


@pytest.fixture
def fake_module(monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    mod = types.ModuleType("fake_llm_mod")
    mod.calls = []  # type: ignore[attr-defined]

    def gen(prompt: str) -> str:
        mod.calls.append(prompt)  # type: ignore[attr-defined]
        return '["feline"]'

    mod.gen = gen  # type: ignore[attr-defined]
    mod.value = 3  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "fake_llm_mod", mod)
    return mod


def _config(tmp_path: Path, **expansion: Any) -> dict[str, Any]:
    csv = tmp_path / "docs.csv"
    csv.write_text(
        "id,title,content\n1,a,the cat sleeps\n2,b,a feline naps\n3,c,dogs bark\n",
        encoding="utf-8",
    )
    (tmp_path / "index").mkdir()
    return {
        "data_source": {"type": "csv", "path": str(csv), "id_field": "id"},
        "storage": {"type": "file", "path": str(tmp_path / "index")},
        "fields": {
            "id": {"type": "id", "stored": True},
            "content": {"type": "text", "stored": True},
        },
        "query_expansion": {"enabled": True, **expansion},
    }


def _app(config: dict[str, Any]) -> Any:
    engine = ConfigEngine()
    engine.merge(config)
    return engine.build().build()


class TestConfig:
    def test_end_to_end(self, tmp_path: Path, fake_module: types.ModuleType) -> None:
        app = _app(
            _config(tmp_path, llm={"generator": "fake_llm_mod:gen", "max_terms": 2, "weight": 0.5})
        )
        assert {h["id"] for h in app.search("cat")} == {"1"}
        results = app.search("cat", expand=True)
        assert {h["id"] for h in results} == {"1", "2"}
        assert [(t.term, t.source) for t in results.expansion.added if t.source == "llm"] == [
            ("feline", "llm")
        ]
        prompt = fake_module.calls[0]  # type: ignore[attr-defined]
        assert "2" in prompt

    def test_custom_prompt_and_cache(self, tmp_path: Path, fake_module: types.ModuleType) -> None:
        app = _app(_config(tmp_path, llm={"generator": "fake_llm_mod:gen", "prompt": "Q:{query}"}))
        app.search("cat", expand=True)
        app.search("cat", expand=True)
        assert fake_module.calls == ["Q:cat"]  # type: ignore[attr-defined]

    def test_works_without_synonyms_with_precise_preset(
        self, tmp_path: Path, fake_module: types.ModuleType
    ) -> None:
        app = _app(_config(tmp_path, preset="precise", llm={"generator": "fake_llm_mod:gen"}))
        assert {h["id"] for h in app.search("cat", expand=True)} >= {"1", "2"}

    def test_unresolvable_path_is_a_build_error(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="cannot resolve generator"):
            _app(_config(tmp_path, llm={"generator": "no_such_module_xyz:f"}))

    def test_not_callable_is_a_build_error(
        self, tmp_path: Path, fake_module: types.ModuleType
    ) -> None:
        with pytest.raises(ValueError, match="not callable"):
            _app(_config(tmp_path, llm={"generator": "fake_llm_mod:value"}))

    @pytest.mark.parametrize(
        "llm",
        [
            {"generator": "nocolon"},
            {"generator": "a:b", "weight": 0},
            {"generator": "a:b", "max_terms": 0},
            {"generator": "a:b", "prompt": "none"},
            {"generator": "a:b", "on_error": "x"},
            {"generator": "a:b", "unknown": 1},
            {},
        ],
    )
    def test_invalid_block(self, llm: dict[str, Any]) -> None:
        with pytest.raises(ValidationError):
            ConfigEngine().merge({"query_expansion": {"enabled": True, "llm": llm}})


def test_placeholder_text_in_query_is_sent_verbatim() -> None:
    prompts: list[str] = []

    def gen(prompt: str) -> str:
        prompts.append(prompt)
        return "x"

    LLMExpander(gen, prompt="Q={query} N={max_terms}", max_terms=3).expand(["{max_terms}"])
    assert prompts == ["Q={max_terms} N=3"]


def test_parse_terms_stops_at_limit() -> None:
    assert parse_terms("a, b, c, d, a", limit=2) == ["a", "b"]


def test_verbose_answer_is_bounded() -> None:
    answer = ", ".join(f"w{i}" for i in range(10_000))
    expander = LLMExpander(lambda prompt: answer, max_terms=3)
    assert [t.term for t in expander.expand(["cat"])] == ["w0", "w1", "w2"]
    assert len(expander._cache[("cat", 3)]) == 4  # max_terms + query words


def test_bytes_answer_is_decoded() -> None:
    assert parse_terms(b"kitten, feline") == ["kitten", "feline"]


def test_sequence_keeps_only_text_items() -> None:
    assert parse_terms(["kitten", None, 3, "feline"]) == ["kitten", "feline"]  # type: ignore[list-item]


def test_resolve_generator_wraps_import_time_errors(tmp_path, monkeypatch) -> None:
    (tmp_path / "broken_gen_mod.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(ValueError, match="cannot resolve"):
        resolve_generator("broken_gen_mod:gen")


def test_timeout_calls_share_one_bounded_pool() -> None:
    import threading

    release = threading.Event()

    def slow(prompt: str) -> str:
        release.wait(5)
        return "x"

    expander = LLMExpander(slow, timeout=0.05, cache_size=0)
    try:
        for word in ("a", "b", "c", "d", "e", "f"):
            assert expander.expand([word]) == []
        pool = expander._pool
        assert pool is not None
        assert len(pool._threads) <= 4
    finally:
        release.set()


def test_close_stops_the_pool_and_allows_reuse() -> None:
    expander = LLMExpander(lambda prompt: "kitten", timeout=1.0, cache_size=0)
    with expander:
        assert [t.term for t in expander.expand(["cat"])] == ["kitten"]
        pool = expander._pool
        assert pool is not None
    assert expander._pool is None
    assert pool._shutdown
    assert [t.term for t in expander.expand(["cat"])] == ["kitten"]  # new pool
    expander.close()


def test_pool_is_shut_down_when_expander_is_collected() -> None:
    import gc

    expander = LLMExpander(lambda prompt: "kitten", timeout=1.0, cache_size=0)
    expander.expand(["cat"])
    pool = expander._pool
    assert pool is not None
    del expander
    gc.collect()
    assert pool._shutdown


def test_close_during_calls_does_not_break_them() -> None:
    import threading

    started = threading.Event()
    release = threading.Event()

    def slow(prompt: str) -> str:
        started.set()
        release.wait(5)
        return "kitten"

    expander = LLMExpander(slow, timeout=5.0, cache_size=0, on_error="raise")
    results: list[list[str]] = []
    errors: list[BaseException] = []

    def run() -> None:
        try:
            results.append([t.term for t in expander.expand(["cat"])])
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(6)]  # more than the pool size
    for t in threads:
        t.start()
    started.wait(5)
    expander.close()
    release.set()
    for t in threads:
        t.join(5)
    assert errors == []
    assert results == [["kitten"]] * 6
