"""E-mail addresses, URLs and IP addresses."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable, Mapping
from typing import Any, ClassVar
from urllib.parse import parse_qsl, unquote, urlsplit, urlunsplit

from whoosh_modern.analysis.structured.base import StructuredAnalyzer
from whoosh_modern.analysis.structured.results import (
    AnalysisResult,
    ValidationResult,
    ValidationStatus,
)

__all__ = ["EmailAnalyzer", "IPAddressAnalyzer", "URLAnalyzer", "split_host"]

#: Endings under which names are sold although they have two labels. The full
#: list changes every week (publicsuffix.org): these are the usual ones.
_TWO_LABELS = frozenset(
    """
    co.uk org.uk ac.uk gov.uk me.uk ltd.uk plc.uk com.au net.au org.au edu.au gov.au co.nz
    org.nz govt.nz co.za org.za co.jp ne.jp or.jp ac.jp go.jp co.kr or.kr com.br org.br
    gov.br com.mx org.mx gob.mx com.ar com.co com.pe com.tr org.tr gov.tr com.cn net.cn
    org.cn gov.cn com.hk com.tw com.sg com.my co.id co.in net.in org.in gov.in co.il org.il
    com.ua com.pl com.pt com.es gouv.fr asso.fr com.fr tm.fr co.at or.at
    """.split()  # noqa: SIM905
)
_LABEL = re.compile(r"(?!-)[a-z0-9_-]{1,63}(?<!-)\Z")
_PERCENT = re.compile(r"%([0-9A-Fa-f]{2})")
_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")
_PORTS = {"http": 80, "https": 443, "ftp": 21}


def _ascii_host(host: str) -> str:
    """Return ``host`` in lower case, international names as ``xn--``."""
    host = host.rstrip(".").lower()
    if host.isascii():
        return host
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host


def _is_host(host: str) -> bool:
    return len(host) <= 253 and all(_LABEL.match(label) for label in host.split("."))


def split_host(host: str) -> tuple[str, str]:
    """Return ``(domain, subdomain)`` of a host name.

    The domain is the part someone registers: ``example.com``,
    ``example.co.uk``. Usual two-label endings are known, not all of them.
    """
    labels = host.split(".")
    size = 3 if ".".join(labels[-2:]) in _TWO_LABELS else 2
    return ".".join(labels[-size:]), ".".join(labels[:-size])


class EmailAnalyzer(StructuredAnalyzer):
    """E-mail addresses.

    Only the domain is put in lower case: the standard leaves the meaning of
    the local part to each server, so dots and ``+tags`` are kept too. Terms
    being case folded, the case of an address does not matter in a search.

    Components: ``local``, ``domain``, ``user`` (local part without tag) and
    ``tag``. The domain and the local part are indexed.
    """

    name: ClassVar[str] = "email"
    searchable: ClassVar[tuple[str, ...]] = ("domain", "local")
    facet: ClassVar[str] = "domain"

    @staticmethod
    def _split(value: str) -> tuple[str, str]:
        local, _, domain = value.strip().rpartition("@")
        return local, domain

    def normalize(self, value: str) -> str:
        """Return the address with its domain in lower case."""
        local, domain = self._split(value)
        return f"{local}@{_ascii_host(domain)}" if local else value.strip()

    def validate(self, value: str) -> ValidationResult:
        """Check the local part, the domain and their lengths."""
        local, domain = self._split(value)
        host = _ascii_host(domain)
        if not local or not domain:
            return ValidationResult.invalid("no_at_sign")
        quoted = len(local) > 2 and local[0] == local[-1] == '"'
        if len(local.encode()) > 64 or (
            not quoted
            and (
                local[0] == "."
                or local[-1] == "."
                or ".." in local
                or re.search(r'[\s"(),:;<>@\[\\\]]', local)
            )
        ):
            return ValidationResult.invalid("local_part")
        if not _is_host(host):
            return ValidationResult.invalid("domain")
        return ValidationResult.ok(*(() if "." in host else ("no_dot_in_domain",)))

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return ``local``, ``domain``, ``user`` and ``tag``."""
        local, domain = self._split(value)
        if not local or not domain:
            return {}
        user, plus, tag = local.partition("+")
        parts = {"local": local, "domain": _ascii_host(domain), "user": user or local}
        return {**parts, "tag": tag} if plus and user else parts


class URLAnalyzer(StructuredAnalyzer):
    """URLs and bare host names.

    The canonical form follows RFC 3986 equivalences only: scheme and host in
    lower case, no default port, ``/`` for an empty path, percent encoding of
    unreserved characters removed. Parameters keep their order, the path is
    not shortened, and a missing scheme is not invented (``PARTIAL`` status).

    Components: ``scheme``, ``host``, ``domain``, ``subdomain``, ``port``,
    ``path`` (list of segments), ``query`` (mapping), ``fragment`` and
    ``user``. The host, the domain and the path are indexed, the parameters are
    not: they often hold keys or personal data. A password is never a
    component, nor a part of the canonical form.

    Args:
        schemes: Schemes that are valid.
        components: Names of the components to index.
    """

    name: ClassVar[str] = "url"
    searchable: ClassVar[tuple[str, ...]] = ("host", "domain", "path")
    facet: ClassVar[str] = "domain"

    def __init__(
        self,
        *,
        schemes: Iterable[str] = ("http", "https"),
        components: Iterable[str] | None = None,
    ) -> None:
        super().__init__(components=components)
        self.schemes = tuple(schemes)

    @staticmethod
    def _split(value: str) -> Any:
        """Return the split URL, or ``None`` when it cannot be one."""
        text = value.strip()
        try:
            parts = urlsplit(text if _SCHEME.match(text) else f"//{text}")
            _ = parts.port
        except ValueError:
            return None
        return parts if parts.hostname else None

    @staticmethod
    def _host(parts: Any) -> str:
        host = str(parts.hostname)
        return f"[{host}]" if ":" in host else _ascii_host(host)

    def normalize(self, value: str) -> str:
        """Return the URL in its canonical form, without any password."""
        parts = self._split(value)
        if parts is None:
            return value.strip()
        netloc = self._host(parts)
        if parts.username:
            netloc = f"{parts.username}@{netloc}"
        if parts.port is not None and parts.port != _PORTS.get(parts.scheme):
            netloc = f"{netloc}:{parts.port}"

        def clean(text: str) -> str:
            def decode(match: re.Match[str]) -> str:
                char = chr(int(match[1], 16))
                return char if char in _UNRESERVED else match[0].upper()

            return _PERCENT.sub(decode, text)

        url = urlunsplit(
            (
                parts.scheme,
                netloc,
                clean(parts.path) or "/",
                clean(parts.query),
                clean(parts.fragment),
            )
        )
        return url if parts.scheme else url.removeprefix("//").removesuffix("/")

    def validate(self, value: str) -> ValidationResult:
        """Check the scheme, the host and the port."""
        parts = self._split(value)
        if parts is None or re.search(r"\s", value.strip()):
            return ValidationResult.invalid("format")
        host = self._host(parts)
        if not host.startswith("[") and not _is_host(host):
            return ValidationResult.invalid("host")
        if not parts.scheme:
            # "12.5" or "n/a" would pass for a host: ask for a name with a letter at its end.
            if not re.search(r"\.[a-z][a-z0-9-]*\Z", host):
                return ValidationResult.invalid("host")
            return ValidationResult(ValidationStatus.PARTIAL, warnings=("no_scheme",))
        if parts.scheme not in self.schemes:
            return ValidationResult.invalid("scheme")
        return ValidationResult.ok(*(("password",) if parts.password else ()))

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return the parts of the URL that are present."""
        parts = self._split(value)
        if parts is None or self.validate(value).status not in (
            ValidationStatus.VALID,
            ValidationStatus.PARTIAL,
        ):
            return {}
        host = self._host(parts)
        found: dict[str, Any] = {"scheme": parts.scheme, "host": host}
        if not host.startswith("[") and not re.fullmatch(r"[\d.]+", host):
            found["domain"], found["subdomain"] = split_host(host)
        found["port"] = parts.port
        found["path"] = [unquote(segment) for segment in parts.path.split("/") if segment]
        found["query"] = dict(parse_qsl(parts.query, keep_blank_values=True))
        found["fragment"] = parts.fragment
        found["user"] = parts.username
        return {k: v for k, v in found.items() if v not in (None, "", [], {})}

    def extra_terms(self, result: AnalysisResult) -> Iterable[str]:
        """Index the URL without its scheme too: ``example.com/a`` finds it."""
        _, mark, rest = result.normalized.partition("://")
        return (rest.removesuffix("/"),) if mark else ()


class IPAddressAnalyzer(StructuredAnalyzer):
    """IPv4 and IPv6 addresses, in their shortest form.

    Components: ``version`` and ``scope`` (``private``, ``loopback``,
    ``link_local``, ``multicast`` or ``global``).
    """

    name: ClassVar[str] = "ip"

    @staticmethod
    def _address(value: str) -> Any:
        try:
            return ipaddress.ip_address(value.strip().removeprefix("[").removesuffix("]"))
        except ValueError:
            return None

    def normalize(self, value: str) -> str:
        """Return the shortest form of the address."""
        address = self._address(value)
        return value.strip() if address is None else str(address)

    def validate(self, value: str) -> ValidationResult:
        """Check that the value is an address."""
        if self._address(value) is None:
            return ValidationResult.invalid("format")
        return ValidationResult.ok()

    def extract(self, value: str) -> Mapping[str, Any]:
        """Return ``version`` and ``scope``."""
        address = self._address(value)
        if address is None:
            return {}
        scopes = ("loopback", "link_local", "multicast", "private")
        scope = next((s for s in scopes if getattr(address, f"is_{s}")), "global")
        return {"version": address.version, "scope": scope}
