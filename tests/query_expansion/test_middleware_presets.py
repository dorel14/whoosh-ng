"""Tests for QueryExpansionMiddleware and QueryExpansionPresets."""

from __future__ import annotations

import pytest

from whoosh import classify
from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.middleware.base import CacheMiddleware, Middleware
from whoosh.middleware.integration import apply_middleware_to_searcher
from whoosh.query import Term
from whoosh_modern.query_expansion import (
    DictionaryExpander,
    ExpansionExplanation,
    MultiSourceExpander,
    PseudoRelevanceFeedbackExpander,
    QueryExpander,
    QueryExpansionMiddleware,
    QueryExpansionPresets,
)

DOCS = [
    "car engine repair",
    "automobile engine maintenance",
    "car engine oil change",
    "fruit salad recipe",
]


@pytest.fixture
def ix():
    schema = Schema(id=ID(stored=True), body=TEXT(stored=True, vector=True))
    index = RamStorage().create_index(schema)
    with index.writer() as w:
        for i, text in enumerate(DOCS):
            w.add_document(id=str(i), body=text)
    return index


def _expander() -> QueryExpander:
    return QueryExpander(DictionaryExpander({"car": ["automobile"]}), "body")


pytestmark = pytest.mark.filterwarnings("ignore:CacheMiddleware is deprecated:DeprecationWarning")


class _Recorder(Middleware):
    """Records the query string and kwargs seen after expansion."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, dict]] = []

    def before_search(self, context):
        self.seen.append((context.query, dict(context.metadata["search_kwargs"])))
        return context


class TestMiddleware:
    def test_expand_true_rewrites_query(self, ix) -> None:
        recorder = _Recorder()
        with apply_middleware_to_searcher(
            ix.searcher(), [QueryExpansionMiddleware(_expander()), recorder]
        ) as s:
            results = s.search(Term("body", "car"), expand=True)
            assert sorted(h["id"] for h in results) == ["0", "1", "2"]
            assert isinstance(results.expansion, ExpansionExplanation)
            assert [t.term for t in results.expansion.added] == ["automobile"]
        query, kwargs = recorder.seen[0]
        assert "automobile" in query
        assert "expand" not in kwargs

    def test_off_by_default_and_kwarg_removed(self, ix) -> None:
        with apply_middleware_to_searcher(
            ix.searcher(), [QueryExpansionMiddleware(_expander())]
        ) as s:
            assert sorted(h["id"] for h in s.search(Term("body", "car"))) == ["0", "2"]
            results = s.search(Term("body", "car"), expand=False)
            assert sorted(h["id"] for h in results) == ["0", "2"]
            assert not hasattr(results, "expansion")

    def test_non_bool_expand_raises(self, ix) -> None:
        with (
            apply_middleware_to_searcher(
                ix.searcher(), [QueryExpansionMiddleware(_expander())]
            ) as s,
            pytest.raises(TypeError, match="expand must be a bool"),
        ):
            s.search(Term("body", "car"), expand="false")

    def test_default_on_and_custom_kwarg(self, ix) -> None:
        mw = QueryExpansionMiddleware(_expander(), default=True, kwarg="qe")
        with apply_middleware_to_searcher(ix.searcher(), [mw]) as s:
            assert len(s.search(Term("body", "car"))) == 3
            assert len(s.search(Term("body", "car"), qe=False)) == 2

    def test_search_page_and_find(self, ix) -> None:
        with apply_middleware_to_searcher(
            ix.searcher(), [QueryExpansionMiddleware(_expander())]
        ) as s:
            page = s.search_page(Term("body", "car"), 1, pagelen=10, expand=True)
            assert page.total == 3
            # find() takes a query string: never expanded (only Query objects are),
            # but the expand kwarg is still removed.
            assert len(s.find("body", "car", expand=True)) == 2

    def test_nothing_added_keeps_query(self, ix) -> None:
        mw = QueryExpansionMiddleware(QueryExpander(DictionaryExpander({}), "body"))
        with apply_middleware_to_searcher(ix.searcher(), [mw]) as s:
            results = s.search(Term("body", "car"), expand=True)
            assert len(results) == 2
            assert results.expansion.added == []

    def test_cache_keys_on_expanded_query(self, ix) -> None:
        cache = CacheMiddleware()
        with apply_middleware_to_searcher(
            ix.searcher(), [QueryExpansionMiddleware(_expander()), cache]
        ) as s:
            assert len(s.search(Term("body", "car"))) == 2
            assert len(s.search(Term("body", "car"), expand=True)) == 3
            assert len(s.search(Term("body", "car"), expand=True)) == 3


class TestPresets:
    @pytest.mark.parametrize("name", ["fast", "precise", "aggressive"])
    def test_prf_only_presets_search(self, ix, name: str) -> None:
        expander = getattr(QueryExpansionPresets, name)("body")
        assert isinstance(expander.expander, PseudoRelevanceFeedbackExpander)
        with ix.searcher() as s:
            results, explanation = expander.search(s, Term("body", "car"))
            assert {"0", "2"} <= {h["id"] for h in results}
            assert explanation.original_terms == ["car"]

    def test_settings(self) -> None:
        precise = QueryExpansionPresets.precise("body")
        assert precise.original_boost == 2.0
        assert precise.expander.model is classify.KLModel
        aggressive = QueryExpansionPresets.aggressive("body").expander
        assert (aggressive.top_docs, aggressive.max_terms) == (20, 10)

    @pytest.mark.parametrize("name", ["fast", "precise", "semantic", "aggressive"])
    def test_with_synonyms(self, ix, name: str) -> None:
        expander = getattr(QueryExpansionPresets, name)("body", {"car": ["automobile"]})
        assert isinstance(expander.expander, MultiSourceExpander)
        with ix.searcher() as s:
            results, explanation = expander.search(s, Term("body", "car"))
            assert "automobile" in [t.term for t in explanation.added]
            assert "1" in {h["id"] for h in results}

    def test_semantic_needs_synonyms(self) -> None:
        with pytest.raises(ValueError, match="synonym"):
            QueryExpansionPresets.semantic("body", None)
