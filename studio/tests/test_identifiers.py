"""Identifiers in the creation page: proposal, country, facet, change of mind."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from nicegui.testing import user_simulation

from whoosh_modern.analysis.structured import get_registry
from whoosh_modern.searching.hub import SearchHub
from whoosh_ng_studio import LocalBackend, Workspace, build_root
from whoosh_ng_studio.query import QueryRequest

ROWS = [
    f"C{n};0{n + 1}000;04 75 12 34 {n + 10};client{n}@{'acme.fr' if n % 2 else 'nordik.com'}"
    for n in range(8)
]


@pytest.fixture
def backend(tmp_path: Path) -> Iterator[LocalBackend]:
    files = tmp_path / "files"
    files.mkdir()
    (files / "clients.csv").write_text("\n".join(["ref;cp;tel;mail", *ROWS]))
    made = LocalBackend(SearchHub(), workspace=Workspace(tmp_path / "ws", source_roots=[files]))
    yield made
    made.close()


async def test_identifiers_in_the_page(backend: LocalBackend) -> None:
    async with user_simulation(build_root(backend)) as user:

        def widget(marker: str):
            return next(iter(user.find(marker=marker).elements))

        await user.open("/datasets/new")
        user.find(marker="server-path").type("clients.csv")
        user.find(marker="use-path").click()
        await user.should_see(marker="role-mail", retries=20)
        assert [widget(f"role-{c}").value for c in ("cp", "tel", "mail")] == [
            "postal_code",
            "phone",
            "email",
        ]
        assert widget("part-mail").value is True
        assert widget("part-cp").value is False
        widget("part-cp").value = True
        assert widget("country").value == "FR"
        widget("country").value = "BE"
        widget("role-cp").value = "keyword"  # no longer a code: no part, back to plain values
        await user.should_not_see(marker="part-cp")
        widget("language").value = "fr"
        user.find(marker="create").click()
        await user.should_see("8 documents dans l'index « clients ».", retries=50)
        fields = {f.target: f for f in backend.dataset("clients").mapping.fields}
        assert set(fields) == {"ref", "cp", "tel", "mail", "mail_domain"}
        assert fields["tel"].analyzer_options == {"region": "BE"}
        assert fields["mail"].analyzer == "email"  # the language is for texts only

        await user.open("/dataset/clients")
        await user.should_see(marker="mapping")
        assert "email : domain" in {row["analyzer"] for row in widget("mapping").rows}
        await user.open("/dataset/clients/edit")
        await user.should_see(marker="role-tel", retries=20)
        assert widget("country").value == "BE"
        assert widget("role-cp").value == "keyword"
        widget("part-mail").value = False
        widget("role-tel").value = "text"
        await user.should_not_see("Pays des téléphones et codes postaux")
        user.find(marker="save").click()
        await user.should_see("8 documents dans l'index « clients ».", retries=50)
    fields = {f.target: f for f in backend.dataset("clients").mapping.fields}
    assert set(fields) == {"ref", "cp", "tel", "mail"}
    assert (fields["tel"].analyzer, fields["tel"].analyzer_options) == (None, {})
    assert backend.query("clients", QueryRequest("acme.fr")).total == 4


async def test_trade_and_private_data(backend: LocalBackend, tmp_path: Path) -> None:
    rows = ["ref;incoterm;code douane;iban"]
    rows += [
        f"E{n};{'FCA Rouen' if n % 2 else 'DAP Lyon'};0803{n}010;DE89370400440532013000"
        for n in range(8)
    ]
    (tmp_path / "files" / "envois.csv").write_text("\n".join(rows))
    definition = {"name": "shelf", "label": "Étagère", "pattern": r"S\d+"}
    get_registry().define(definition)
    try:
        async with user_simulation(build_root(backend)) as user:

            def widget(marker: str):
                return next(iter(user.find(marker=marker).elements))

            await user.open("/datasets/new")
            user.find(marker="server-path").type("envois.csv")
            user.find(marker="use-path").click()
            await user.should_see(marker="role-incoterm", retries=20)
            roles = [widget(f"role-{c}").value for c in ("incoterm", "code_douane", "iban")]
            assert roles == ["incoterm", "customs_code", "exclude"]
            await user.should_see("Donnée sensible : ignorée")
            assert widget("part-code_douane").value is True
            assert widget("role-incoterm").options["shelf"] == "Étagère"
            assert "custom" not in widget("role-incoterm").options
            user.find(marker="create").click()
            await user.should_see("8 documents dans l'index « envois ».", retries=50)
    finally:
        get_registry().unregister("shelf")
    assert "iban" not in {
        f.target for f in backend.dataset("envois").mapping.fields if f.role != "exclude"
    }
    for query, count in (("fca rouen", 4), ("0803", 8), ("08033010", 1), ("DE89*", 0)):
        assert backend.query("envois", QueryRequest(query)).total == count, query
