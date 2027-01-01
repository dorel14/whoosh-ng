"""Plain-French summaries of engine explanations."""

from __future__ import annotations

from whoosh.searching.explain import Explanation
from whoosh_modern.searching.explanation import (
    FusionExplanation,
    RerankExplanation,
    SearchExplanation,
    StageScore,
)
from whoosh_ng_studio.summary import matched_label, summarize


def _term(field: str, text: str, score: float, idf: float | None = None, matched: bool = True):
    details = {} if idf is None else {"idf": idf}
    return Explanation(score, f"term {field}:{text}", matched, details, term=(field, text))


def _explanation(tree: Explanation | None, **kwargs: object) -> SearchExplanation:
    return SearchExplanation("q", "q", {}, "doc", 1.0, 0, lexical_tree=tree, **kwargs)  # type: ignore[arg-type]


def test_matched_label() -> None:
    assert matched_label({}) == ""
    assert matched_label({"title": ["a", "b"], "mail": ["x"]}) == "title : a, b · mail : x"


def test_lexical_summary_orders_terms_and_words_rarity() -> None:
    tree = Explanation(
        10.0,
        "sum of",
        children=[
            _term("title", "common", 2.0, idf=1.0),
            _term("title", "rare", 5.0, idf=7.0),
            _term("body", "mid", 3.0, idf=4.0),
            _term("tags", "gone", 0.0, matched=False),
        ],
    )
    explanation = _explanation(tree, lexical=StageScore(10.0, 2))
    lines = summarize(explanation)
    assert lines[:4] == [
        "Trouvé dans « title » : rare (50\u202f% du score), common (20\u202f%).",
        "Trouvé dans « body » : mid (30\u202f%).",
        "Rare, donc pèse lourd : rare (« title »).",
        "Très courant, donc pèse peu : common (« title »).",
    ]
    assert "Absent de 1 autre(s) champ(s) : tags." in lines
    assert lines[-1] == "Rang 3 de la recherche lexicale."


def test_a_field_with_some_match_is_not_absent() -> None:
    tree = Explanation(
        1.0, "sum", children=[_term("t", "a", 1.0), _term("t", "b", 0.0, matched=False)]
    )
    assert not any(line.startswith("Absent") for line in summarize(_explanation(tree)))


def test_no_matched_term() -> None:
    tree = Explanation(0.0, "sum", children=[_term("t", "a", 0.0, matched=False)])
    assert "Aucun terme de la requête" in summarize(_explanation(tree))[-1] or any(
        "Aucun terme" in line for line in summarize(_explanation(tree))
    )


def test_nothing_to_say() -> None:
    assert summarize(_explanation(None)) == []


def test_hybrid_rrf_with_rerank() -> None:
    explanation = _explanation(
        None,
        lexical=StageScore(3.0, 0),
        vector=None,
        fusion=FusionExplanation("rrf", 0.03, 0.02, 0.01),
        rerank=RerankExplanation(True, 4, 0.03, 0.9),
    )
    explanation.rank = 1
    lines = summarize(explanation)
    assert lines[0] == "Recherche lexicale : rang 1 (score BM25 3.0000)."
    assert lines[1] == "Recherche vectorielle : pas parmi ses premiers résultats."
    assert lines[2].startswith("Fusion RRF")
    assert lines[3] == "Reranking : le modèle l'a déplacé du rang 5 au rang 2."


def test_hybrid_weighted_shows_alpha_and_hybrid_tree_has_no_rank_line() -> None:
    tree = Explanation(1.0, "sum", children=[_term("t", "a", 1.0)])
    explanation = _explanation(
        tree,
        lexical=StageScore(1.0, 0),
        vector=StageScore(0.5, 1),
        fusion=FusionExplanation("weighted", 0.7, 0.4, 0.3, params={"alpha": 0.6}),
        rerank=RerankExplanation(False, None, None, None),
    )
    lines = summarize(explanation)
    assert "Fusion pondérée des scores normalisés (60\u202f% lexical)." in lines
    assert "Recherche vectorielle : rang 2 (similarité 0.5000)." in lines
    assert not any(line.startswith(("Rang ", "Reranking")) for line in lines)
