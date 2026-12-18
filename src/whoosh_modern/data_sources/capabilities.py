"""Capabilities of a data source, declared or derived from its methods.

A :class:`Capability` names one optional feature of a source (scan, count,
incremental reads, ...). :func:`capabilities_of` returns what a source can do:
an explicit ``capabilities()`` method wins, otherwise the set is derived from
the methods the source exposes, so every existing source and every custom
source works without modification.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

__all__ = ["Capability", "capabilities_of", "derive_capabilities"]


class Capability(StrEnum):
    """One optional feature of a data source."""

    SCHEMA = "schema"
    SCAN = "scan"
    STREAM_BATCHES = "stream_batches"
    GET_BY_ID = "get_by_id"
    INCREMENTAL = "incremental"
    CHANGE_EVENTS = "change_events"
    COUNT = "count"
    VALIDATE = "validate"
    HEALTH_CHECK = "health_check"
    CLOSE = "close"
    ASYNC = "async"
    CHECKPOINT = "checkpoint"


# Capability -> methods, any of which proves it.
_METHODS: dict[Capability, tuple[str, ...]] = {
    Capability.SCHEMA: ("discover_schema", "adiscover_schema"),
    Capability.SCAN: ("iter_documents", "aiter_documents"),
    Capability.STREAM_BATCHES: ("stream_batches", "astream_batches"),
    Capability.GET_BY_ID: ("get",),
    Capability.INCREMENTAL: ("iter_changes", "aiter_changes"),
    Capability.CHANGE_EVENTS: ("iter_change_events",),
    Capability.COUNT: ("document_count",),
    Capability.VALIDATE: ("validate",),
    Capability.HEALTH_CHECK: ("health_check",),
    Capability.CLOSE: ("close", "aclose"),
    Capability.ASYNC: ("aiter_documents",),
    Capability.CHECKPOINT: ("scan_from",),
}


def derive_capabilities(source: Any) -> frozenset[Capability]:
    """Derive capabilities from the methods a source exposes.

    Ignores any explicit ``capabilities()``; use it inside one to start from
    the derived set and remove what a source only pretends to support.

    Args:
        source: A data source instance or class.

    Returns:
        The capabilities whose methods are all callable on ``source``.
    """
    return frozenset(
        cap
        for cap, names in _METHODS.items()
        if any(callable(getattr(source, name, None)) for name in names)
    )


def capabilities_of(source: Any) -> frozenset[Capability]:
    """Return what a source can do.

    If the source defines ``capabilities()``, its answer is used (values may
    be :class:`Capability` members or their string values). Otherwise the
    set is derived with :func:`derive_capabilities`.

    Args:
        source: A data source instance.

    Returns:
        The capabilities of the source.

    Raises:
        ValueError: If an explicit capability is not a known value.
    """
    explicit: Any = getattr(source, "capabilities", None)
    if callable(explicit):
        declared: Any = explicit()
        return frozenset(Capability(c) for c in declared)
    return derive_capabilities(source)
