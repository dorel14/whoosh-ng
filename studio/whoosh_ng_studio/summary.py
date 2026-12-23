"""Plain-French reading of an engine explanation, for the hit detail.

:func:`summarize` turns a :class:`SearchExplanation` into short sentences a
newcomer can read: which fields matched which terms, how much each weighs,
and, for hybrid search, what each stage did. It only reads the values the
engine computed; nothing is scored here.
"""

from __future__ import annotations

from typing import Any

from whoosh_modern.searching.explanation import SearchExplanation

__all__ = ["matched_label", "summarize"]

#: ``idf`` thresholds of the rarity words (BM25 idf, natural log).
_RARE = 6.0
_COMMON = 3.0


def matched_label(matched: dict[str, list[str]]) -> str:
    """One-line "where it matched" text: ``"Website : novak.com · Email : x"``."""
    return " · ".join(f"{name} : {', '.join(terms)}" for name, terms in matched.items())


def summarize(explanation: SearchExplanation) -> list[str]:
    """Return the sentences that explain one hit, most telling first.

    Args:
        explanation: The engine's explanation of the hit.

    Returns:
        Sentences in French; empty when the explanation holds nothing to say.
    """
    lines: list[str] = []
    hybrid = explanation.fusion is not None or explanation.vector is not None
    if hybrid:
        lines += _stages(explanation)
    if explanation.lexical_tree is not None:
        lines += _lexical(explanation.lexical_tree, None if hybrid else explanation.lexical)
    return lines


def _terms(node: Any, found: list[Any], missing: list[Any]) -> None:
    if node.term is not None:
        (found if node.matched else missing).append(node)
    for child in node.children:
        _terms(child, found, missing)


def _rarity(idf: float | None) -> str:
    if idf is None:
        return ""
    if idf >= _RARE:
        return " Terme rare dans ce champ : il pèse lourd dans le score."
    if idf >= _COMMON:
        return " Terme assez fréquent : poids moyen."
    return " Terme très courant : il pèse peu."


def _lexical(tree: Any, stage: Any) -> list[str]:
    """Sentences of the BM25 tree; ``stage`` adds the rank (plain lexical search)."""
    found: list[Any] = []
    missing: list[Any] = []
    _terms(tree, found, missing)
    lines: list[str] = []
    total = tree.score or 0.0
    for node in sorted(found, key=lambda n: -n.score):
        name, text = node.term
        share = f", {node.score / total:.0%} du score" if total > 0 else ""
        lines.append(f"Trouvé dans « {name} » : {text}{share}.{_rarity(node.details.get('idf'))}")
    matched_fields = {n.term[0] for n in found}
    absent = sorted({n.term[0] for n in missing} - matched_fields)
    if absent:
        lines.append(f"Absent de {len(absent)} autre(s) champ(s) : {', '.join(absent)}.")
    if not found:
        lines.append("Aucun terme de la requête n'apparaît dans ce document.")
    if stage is not None and stage.rank is not None:
        lines.append(f"Rang {stage.rank + 1} de la recherche lexicale.")
    return lines


def _stages(explanation: SearchExplanation) -> list[str]:
    lines: list[str] = []
    for label, stage, what in (
        ("lexicale", explanation.lexical, "score BM25"),
        ("vectorielle", explanation.vector, "similarité"),
    ):
        if stage is None or stage.rank is None:
            lines.append(f"Recherche {label} : n'a pas trouvé ce document.")
        else:
            lines.append(f"Recherche {label} : rang {stage.rank + 1} ({what} {stage.score:.4f}).")
    fusion = explanation.fusion
    if fusion is not None:
        if fusion.method == "rrf":
            lines.append(
                "Fusion RRF : seuls les rangs comptent ; un document trouvé par les deux "
                "recherches remonte."
            )
        else:
            alpha = fusion.params.get("alpha")
            weights = f" ({alpha:.0%} lexical)" if isinstance(alpha, int | float) else ""
            lines.append(f"Fusion pondérée des scores normalisés{weights}.")
    rerank = explanation.rerank
    if (
        rerank is not None
        and rerank.reranked
        and rerank.fused_rank is not None
        and explanation.rank is not None
    ):
        lines.append(
            f"Reranking : le modèle l'a déplacé du rang {rerank.fused_rank + 1} "
            f"au rang {explanation.rank + 1}."
        )
    return lines
