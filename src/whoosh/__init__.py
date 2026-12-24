# Copyright 2008 Matt Chaput. All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
#    1. Redistributions of source code must retain the above copyright notice,
#       this list of conditions and the following disclaimer.
#
#    2. Redistributions in binary form must reproduce the above copyright
#       notice, this list of conditions and the following disclaimer in the
#       documentation and/or other materials provided with the distribution.
#
# THIS SOFTWARE IS PROVIDED BY MATT CHAPUT ``AS IS'' AND ANY EXPRESS OR
# IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF
# MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO
# EVENT SHALL MATT CHAPUT OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
# INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
# LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA,
# OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
# LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
# NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE,
# EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
#
# The views and conclusions contained in the software and documentation are
# those of the authors and should not be interpreted as representing official
# policies, either expressed or implied, of Matt Chaput.

from __future__ import annotations

import re

__version__ = (8, 0, 0)
__version_string__ = "8.0.0"

__all__ = ["WhooshError", "__version__", "__version_string__", "versionstring"]


_LAZY_SUBMODULES = frozenset(
    {
        "analysis", "codec", "collectors", "columns", "fields", "filedb", "formats",
        "highlight", "index", "qparser", "query", "reading", "scoring", "searching",
        "sorting", "spelling", "util", "writing",
    }
)  # fmt: skip


def __getattr__(name):
    """Import the main submodules on first access (``whoosh.index`` after ``import whoosh``)."""
    if name in _LAZY_SUBMODULES:
        import importlib

        return importlib.import_module(f"whoosh.{name}")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class WhooshError(Exception):
    """Base class for all Whoosh exceptions."""


def versionstring(build=True, extra=True):
    """Returns the version number of Whoosh as a string.

    :param build: Whether to include the build number in the string.
    :param extra: Whether to include alpha/beta/rc etc. tags. Only
        checked if build is True.
    :rtype: str
    """
    match = re.match(r"^(\d+)\.(\d+)\.?(\d+)?", __version_string__)
    if not match:
        return __version_string__

    major, minor, patch = match.groups()
    if not build:
        return f"{major}.{minor}"

    if not patch:
        return f"{major}.{minor}"
    if not extra:
        return f"{major}.{minor}.{patch}"
    return __version_string__
