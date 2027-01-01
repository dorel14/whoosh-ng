"""Plain-French reading of an engine explanation, for the hit detail.

:func:`summarize` turns a :class:`SearchExplanation` into short sentences a
newcomer can read: which fields matched which terms, how much each weighs,
and, for hybrid search, what each stage did. It only reads the values the
engine computed; nothing is scored here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from whoosh_modern.searching.explanation import SearchExplanation

__all__ = ["label_order", "matched_label", "summarize"]

#: No label: fields keep their own name.
_PLAIN: Mapping[str, str] = {}

#: ``idf`` thresholds of the rarity words (BM25 idf, natural log).
_RARE = 6.0
_COMMON = 3.0


def label_order(names: Iterable[str], labels: Mapping[str, str]) -> list[str]:
    """Return ``names`` with the labelled fields first, in the order of ``labels``."""
    rank = {name: position for position, name in enumerate(labels)}
    return sorted(names, key=lambda name: rank.get(name, len(rank)))  # stable


def matched_label(matched: dict[str, list[str]], labels: Mapping[str, str] = _PLAIN) -> str:
    """One-line "where it matched" text: ``"Website : novak.com · Email : x"``.

    Fields that share a label are one entry.
    """
    merged: dict[str, list[str]] = {}
    for name in label_order(matched, labels):
        merged.setdefault(labels.get(name, name), []).extend(matched[name])
    return " · ".join(
        f"{name} : {', '.join(dict.fromkeys(terms))}" for name, terms in merged.items()
    )


def summarize(explanation: SearchExplanation, labels: Mapping[str, str] = _PLAIN) -> list[str]:
    """Return the sentences that explain one hit, most telling first.

    Args:
        explanation: The engine's explanation of the hit.
        labels: Field name -> name to show; a field without one keeps its name.

    Returns:
        Sentences in French; empty when the explanation holds nothing to say.
    """
    lines: list[str] = []
    hybrid = explanation.fusion is not None or explanation.vector is not None
    if hybrid:
        lines += _stages(explanation)
    if explanation.lexical_tree is not None:
        stage = None if hybrid else explanation.lexical
        lines += _lexical(explanation.lexical_tree, stage, labels)
    return lines


def _percent(share: float) -> str:
    return f"{share * 100:.0f}\u202f%"


def _lexical(tree: Any, stage: Any, labels: Mapping[str, str]) -> list[str]:
    """Sentences of the BM25 tree; ``stage`` adds the rank (plain lexical search).

    One sentence per field, heaviest first, then the terms whose rarity stands out.
    """

    def shown(name: str) -> str:
        return labels.get(name, name)

    terms = [node for node in tree.walk() if node.term is not None]
    found = sorted((node for node in terms if node.matched), key=lambda n: -n.score)
    missing = [node for node in terms if not node.matched]
    lines: list[str] = []
    total = tree.score or 0.0
    by_field: dict[str, list[Any]] = {}
    for node in found:
        by_field.setdefault(shown(node.term[0]), []).append(node)
    for name, nodes in sorted(by_field.items(), key=lambda kv: -sum(n.score for n in kv[1])):
        words = ", ".join(
            f"{n.term[1]} ({_percent(n.score / total)})" if total > 0 else n.term[1] for n in nodes
        )
        lines.append(f"Trouvé dans « {name} » : {words}.")
    if total > 0 and lines:
        lines[0] = lines[0].replace("%)", "% du score)", 1)  # say once what the figures are
    idfs = [(node.term, node.details.get("idf")) for node in found]
    rare = [f"{text} (« {shown(name)} »)" for (name, text), idf in idfs if idf and idf >= _RARE]
    common = [
        f"{text} (« {shown(name)} »)"
        for (name, text), idf in idfs
        if idf is not None and idf < _COMMON
    ]
    # Only what stands out: when every term is rare (or common), rarity explains nothing.
    if 0 < len(rare) < len(found):
        lines.append(f"Rare, donc pèse lourd : {', '.join(dict.fromkeys(rare))}.")
    if 0 < len(common) < len(found):
        lines.append(f"Très courant, donc pèse peu : {', '.join(dict.fromkeys(common))}.")
    matched_fields = {shown(n.term[0]) for n in found}
    absent = sorted({shown(n.term[0]) for n in missing} - matched_fields)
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
            lines.append(f"Recherche {label} : pas parmi ses premiers résultats.")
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
            weights = f" ({_percent(alpha)} lexical)" if isinstance(alpha, int | float) else ""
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
