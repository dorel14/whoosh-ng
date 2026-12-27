"""Learned sparse retrieval (SPLADE-style) on the inverted index.

A sparse vector such as a SPLADE embedding maps vocabulary terms to
weights. :class:`SPARSE` indexes each active term as a posting whose
weight is the vector weight, so the regular inverted index serves sparse
retrieval: :class:`SparseQuery` scores a document by the dot product of
the query vector and the document vector over their shared terms.

Example:
    >>> from whoosh.fields import ID, Schema
    >>> from whoosh.filedb.filestore import RamStorage
    >>> from whoosh_modern.sparse import SPARSE, SparseQuery
    >>> schema = Schema(id=ID(stored=True), terms=SPARSE())
    >>> ix = RamStorage().create_index(schema)
    >>> with ix.writer() as w:
    ...     w.add_document(id="a", terms={"cat": 1.2, "pet": 0.4})
    ...     w.add_document(id="b", terms={"dog": 1.1, "pet": 0.9})
    >>> with ix.searcher() as s:
    ...     [hit["id"] for hit in s.search(SparseQuery("terms", {"pet": 1.0, "cat": 0.5}))]
    ['a', 'b']
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Generator, Iterator, Mapping
from typing import Any

from whoosh import formats
from whoosh.fields import FieldType
from whoosh.matching import WrappingMatcher
from whoosh.query import Or, Term
from whoosh.scoring import WeightingModel, WeightScorer

__all__ = [
    "SPARSE",
    "EncodedSparse",
    "SparseDotProduct",
    "SparseModelMismatchError",
    "SparseQuery",
    "SparseWeights",
    "to_sparse_dict",
]


class SparseModelMismatchError(ValueError):
    """A sparse vector comes from another encoder than the field's."""


class EncodedSparse(dict[str, float]):
    """A ``{term: weight}`` mapping that remembers which encoder made it.

    :class:`SPARSE` and :class:`SparseQuery` compare ``model_id`` with the
    field's ``model``. It is stored and pickled as a plain ``dict``, so index
    files never depend on this class; copies keep the identifier.
    """

    def __init__(self, weights: Any, model_id: str) -> None:
        super().__init__(weights)
        self.model_id = model_id

    def __copy__(self) -> EncodedSparse:
        return EncodedSparse(self, self.model_id)

    def __deepcopy__(self, memo: dict[int, Any]) -> EncodedSparse:
        return EncodedSparse(self, self.model_id)

    def __reduce__(self) -> tuple[type, tuple[dict[str, float]]]:
        return dict, (dict(self),)


def _check_model(fieldname: str, expected: str | None, model_id: str | None) -> None:
    """Raise if both identifiers are known and differ."""
    if expected is not None and model_id is not None and model_id != expected:
        raise SparseModelMismatchError(
            f"Sparse field {fieldname!r} was declared with encoder {expected!r}, "
            f"but the vector comes from {model_id!r}. Encode with {expected!r}, "
            "or rebuild the index to change encoder."
        )


def to_sparse_dict(value: Any, top_terms: int | None = None) -> dict[str, float]:
    """Normalise a sparse vector to a ``{term: weight}`` dictionary.

    Accepted inputs: a mapping of term (``str`` or ``int`` index) to
    weight, a ``(indices, values)`` pair, or an object with ``indices``
    and ``values`` attributes (for example ``libembedding.SparseEmbedding``
    or ``fastembed.SparseEmbedding``). Integer indices become their
    decimal string. Non-positive weights are dropped; duplicate terms keep
    the sum of their weights.

    Args:
        value: The sparse vector.
        top_terms: Keep only the ``top_terms`` heaviest terms.

    Returns:
        The term to weight mapping.

    Raises:
        TypeError: If ``value`` has an unsupported type, or a term is
            neither a string nor an integer index.
        ValueError: If a weight is NaN or infinite, or the indices and
            values have different lengths.
    """
    if isinstance(value, Mapping):
        pairs: Any = value.items()
    elif hasattr(value, "indices") and hasattr(value, "values"):
        pairs = _zip_checked(value.indices, value.values)
    elif isinstance(value, tuple | list) and len(value) == 2:
        pairs = _zip_checked(value[0], value[1])
    else:
        raise TypeError(
            f"cannot read a sparse vector from {type(value).__name__}: "
            "use a {term: weight} mapping, an (indices, values) pair or a SparseEmbedding"
        )

    result: dict[str, float] = {}
    for term, weight in pairs:
        w = float(weight)
        if not math.isfinite(w):
            raise ValueError(f"sparse weight for {term!r} is not finite: {weight!r}")
        if w <= 0.0:
            continue
        if isinstance(term, str):
            key = term
        else:
            try:
                key = str(int(term))
            except (TypeError, ValueError) as exc:
                raise TypeError(
                    f"sparse term must be a string or an integer index, got {term!r}"
                ) from exc
        result[key] = result.get(key, 0.0) + w

    if top_terms is not None and len(result) > top_terms:
        result = dict(heapq.nlargest(top_terms, result.items(), key=lambda kv: kv[1]))
    return result


def _zip_checked(indices: Any, values: Any) -> Iterator[tuple[Any, Any]]:
    """Zip indices and values, refusing a length mismatch.

    Args:
        indices: Term indices or strings.
        values: Weights.

    Returns:
        The pairs.

    Raises:
        ValueError: If the lengths differ.
    """
    indices = list(indices)
    values = list(values)
    if len(indices) != len(values):
        raise ValueError(f"sparse vector has {len(indices)} indices but {len(values)} values")
    return zip(indices, values, strict=True)


class SparseWeights(formats.Format):
    """Posting format whose weight is the sparse vector weight.

    Each active term gets one posting with frequency 1 and the vector
    weight (times ``field_boost``) as posting weight. No per-posting value
    is stored.
    """

    posting_size = 0

    def __init__(
        self, field_boost: float = 1.0, top_terms: int | None = None, **options: Any
    ) -> None:
        """Create the format.

        Args:
            field_boost: Factor applied to every weight.
            top_terms: Keep only the heaviest ``top_terms`` terms per value.
            **options: Kept for the :class:`~whoosh.formats.Format` API.
        """
        super().__init__(field_boost=field_boost, **options)
        self.top_terms = top_terms

    def word_values(
        self, value: Any, analyzer: Any, **kwargs: Any
    ) -> Iterator[tuple[str, int, float, bytes]]:
        """Yield ``(term, 1, weight, b"")`` for every active term.

        Args:
            value: A sparse vector accepted by :func:`to_sparse_dict`.
            analyzer: Unused; sparse vectors are already tokenised.
            **kwargs: Unused.

        Yields:
            One tuple per active term.
        """
        fb = self.field_boost
        for term, weight in to_sparse_dict(value, self.top_terms).items():
            yield term, 1, weight * fb, b""

    def decode_frequency(self, valuestring: bytes) -> int:
        """Return the frequency of a posting (always 1).

        Args:
            valuestring: The encoded posting value (empty).

        Returns:
            ``1``.
        """
        return 1

    def decode_weight(self, valuestring: bytes) -> float:
        """Return the field boost.

        The real weight lives in the posting weight, read with
        ``matcher.weight()``; the value string does not hold it.

        Args:
            valuestring: The encoded posting value (empty).

        Returns:
            The field boost.
        """
        return self.field_boost

    def combine(self, vs: Any) -> bytes:
        """Combine posting values (nothing to combine).

        Args:
            vs: Encoded values.

        Returns:
            An empty byte string.
        """
        return b""


class SPARSE(FieldType):
    """Field indexing a sparse vector (``{term: weight}``) for retrieval.

    Index the output of a SPLADE-like model (see
    :class:`~whoosh_modern.sparse.LibEmbeddingSparseEncoder`) and query it
    with :class:`SparseQuery`. Terms are compared as strings, so documents
    and queries must come from the same model and vocabulary.

    Args:
        stored: Store the original value with the document.
        field_boost: Factor applied to every weight of this field.
        top_terms: Keep only the heaviest ``top_terms`` terms per document.
        model: Identifier of the encoder, saved with the schema. Documents and
            queries carrying another identifier (see :class:`EncodedSparse`)
            are refused with :class:`SparseModelMismatchError`. Plain mappings are
            not checked.
    """

    scorable = False
    spelling = False
    # Class default: schemas saved before 8.1 have no such attribute
    model: str | None = None

    def __init__(
        self,
        stored: bool = False,
        field_boost: float = 1.0,
        top_terms: int | None = None,
        model: str | None = None,
    ) -> None:
        self.model = model
        self.format = SparseWeights(field_boost=field_boost, top_terms=top_terms)
        self.analyzer = None
        self.stored = stored
        self.unique = False
        self.vector = None
        self.column_type = None

    @property
    def checks_values(self) -> bool:
        """Whether writers must call :meth:`check_value` (a model is declared)."""
        return self.model is not None

    def check_value(self, fieldname: str, value: Any) -> None:
        """Refuse a vector made by another encoder, before anything is written.

        Args:
            fieldname: The field name, for the message.
            value: The document's sparse vector.

        Raises:
            SparseModelMismatchError: If ``value`` names another encoder.
        """
        _check_model(fieldname, self.model, getattr(value, "model_id", None))

    def index(
        self, value: Any, **kwargs: Any
    ) -> Generator[tuple[bytes, int, float, bytes], None, None]:
        """Turn a sparse vector into postings.

        Args:
            value: A sparse vector accepted by :func:`to_sparse_dict`.
            **kwargs: Unused.

        Yields:
            ``(term_bytes, 1, weight, b"")`` per active term.
        """
        for term, freq, weight, vbytes in self.format.word_values(value, None):
            yield term.encode("utf-8"), freq, weight, vbytes

    def tokenize(self, value: Any, **kwargs: Any) -> Iterator[Any]:
        """Not supported: sparse vectors are not text.

        Args:
            value: Ignored.
            **kwargs: Ignored.

        Raises:
            TypeError: Always.
        """
        raise TypeError("SPARSE fields hold sparse vectors, not text")

    def self_parsing(self) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        """Claim query parsing so text queries do not reach the analyzer.

        Returns:
            ``True``.
        """
        return True

    def parse_query(self, fieldname: str, qstring: str, boost: float = 1.0) -> Any:
        """Parse ``term`` or ``term:weight`` pairs separated by spaces.

        :class:`~whoosh.qparser.QueryParser` hands this method one word at
        a time and joins the results with its default operator; build a
        :class:`SparseQuery` directly to search with a full vector.

        Args:
            fieldname: The field name.
            qstring: For example ``"2023 1996:0.5"``.
            boost: Query boost.

        Returns:
            A :class:`SparseQuery`.

        Raises:
            ValueError: If a weight is not a number.
        """
        weights: dict[str, float] = {}
        for part in qstring.split():
            term, _, weight = part.rpartition(":") if ":" in part else (part, "", "1")
            try:
                value = float(weight)
            except ValueError as exc:
                raise ValueError(
                    f"invalid sparse query weight in {part!r}: expected term or term:weight"
                ) from exc
            weights[term] = weights.get(term, 0.0) + value
        return SparseQuery(fieldname, weights, boost=boost)


class SparseDotProduct(WeightingModel):
    """Weighting that scores a posting by its stored weight.

    Summed over the terms of a :class:`SparseQuery` whose term boosts are
    the query weights, this gives the sparse dot product.
    """

    def scorer(self, searcher: Any, fieldname: str, text: bytes, qf: int = 1) -> WeightScorer:
        """Return a scorer reading the posting weight.

        Args:
            searcher: The searcher.
            fieldname: The field name.
            text: The term.
            qf: Unused.

        Returns:
            A :class:`~whoosh.scoring.WeightScorer` with block-max support.
        """
        return WeightScorer.for_(searcher, fieldname, text)


class SparseQuery(Or):
    """Query scoring documents by sparse dot product.

    Each query term contributes ``query_weight * document_weight`` for
    documents containing it, whatever weighting the searcher uses for other
    fields. Combine it with other queries like any query, for example in
    ``Or([SparseQuery(...), Term("body", "cat")])``.

    Args:
        fieldname: Name of a :class:`SPARSE` field.
        vector: Query sparse vector, accepted by :func:`to_sparse_dict`.
        top_terms: Keep only the heaviest ``top_terms`` query terms, which
            bounds query cost.
        boost: Boost applied to the whole query.
        model_id: Encoder of the query vector. Defaults to the one the vector
            carries, if any.

    Raises:
        SparseModelMismatchError: When searching, if the encoder differs from the
            field's ``model``.
    """

    def __init__(
        self,
        fieldname: str,
        vector: Any,
        top_terms: int | None = None,
        boost: float = 1.0,
        model_id: str | None = None,
    ) -> None:
        self.model_id = model_id or getattr(vector, "model_id", None)
        self.fieldname = fieldname
        self.vector = to_sparse_dict(vector, top_terms)
        terms = [Term(fieldname, term, boost=w) for term, w in sorted(self.vector.items())]
        super().__init__(terms, boost=boost)

    def __repr__(self) -> str:
        """Return a readable representation.

        Returns:
            ``SparseQuery(field, n terms)``.
        """
        return f"SparseQuery({self.fieldname!r}, {len(self.vector)} terms)"

    def normalize(self) -> Any:
        """Keep the query as is (no flattening into a plain ``Or``).

        Returns:
            ``self``, even when the query has no term (it then matches
            nothing).
        """
        return self

    def matcher(self, searcher: Any, context: Any = None) -> Any:
        """Build the matcher with dot-product weighting.

        Args:
            searcher: The searcher.
            context: Search context; its weighting is replaced for this query.

        Returns:
            A matcher summing the per-term products.
        """
        if self.fieldname in searcher.schema:
            field = searcher.schema[self.fieldname]
            _check_model(self.fieldname, getattr(field, "model", None), self.model_id)
        sparse_context = (
            searcher.context(weighting=SparseDotProduct())
            if context is None
            else context.set(weighting=SparseDotProduct())
        )
        m = super().matcher(searcher, sparse_context)
        if self.boost != 1.0:
            m = WrappingMatcher(m, boost=self.boost)
        return m
