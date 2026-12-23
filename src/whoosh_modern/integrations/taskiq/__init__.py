"""Taskiq dispatch backend for the enrichment outbox (extra ``enrichment-taskiq``).

Importing this package does not import ``taskiq``: the dependency is loaded when a
dispatcher or a task is built, with an error naming the extra to install. The
flow pipeline lives in :mod:`whoosh_modern.integrations.taskiq.flow`.

Author: dorel14
Version: 0.1.0
"""

from __future__ import annotations

from whoosh_modern.integrations.taskiq.dispatcher import (
    DEFAULT_TASK_NAME,
    TaskiqDispatcher,
    make_enrichment_task,
)

__all__ = ["DEFAULT_TASK_NAME", "TaskiqDispatcher", "make_enrichment_task"]
