"""Codes of the company: simple and expert description, use in a dataset."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from nicegui.testing import user_simulation

from whoosh_modern.analysis.structured import get_registry, sketch_from_examples
from whoosh_modern.searching.hub import SearchHub
from whoosh_ng_studio import LocalBackend, Workspace, build_root
from whoosh_ng_studio.code_form import code_name, describe, explain
from whoosh_ng_studio.query import QueryRequest

EXAMPLES = "WH-01 A-123\nWH-02 B-007\nwh-01 c-040"


@pytest.fixture
def backend(tmp_path: Path) -> Iterator[LocalBackend]:
    files = tmp_path / "files"
    files.mkdir()
    rows = [f"P{n};WH-0{n % 2 + 1} {'ABC'[n % 3]}-{n:03d};Vis {n}" for n in range(12)]
    (files / "stock.csv").write_text("\n".join(["ref;emplacement;nom", *rows]))
    made = LocalBackend(SearchHub(), workspace=Workspace(tmp_path / "ws", source_roots=[files]))
    yield made
    for code in made.workspace.codes.list():
        made.workspace.codes.delete(code["name"])
    made.close()


def _widget(user, marker: str):
    return next(iter(user.find(marker=marker).elements))


async def test_simple_description(backend: LocalBackend) -> None:
    codes = backend.workspace.codes
    async with user_simulation(build_root(backend)) as user:
        await user.open("/codes")
        await user.should_see("Aucun code.")
        await user.open("/codes/new")
        await user.should_see("Collez quelques codes")
        _widget(user, "code-examples").value = EXAMPLES
        await user.should_see("3 exemples reconnus sur 3")
        assert _widget(user, "part-text-0").value == "WH"
        assert _widget(user, "part-kind-1").value == "digits"
        user.find(marker="code-save").click()
        await user.should_see("Donnez un nom")
        _widget(user, "code-label").value = "Emplacement d'entrepôt"
        _widget(user, "part-name-1").value = "Site"
        _widget(user, "part-name-2").value = "Allée"
        _widget(user, "part-search-2").value = True
        _widget(user, "part-max-3").value = 4
        _widget(user, "code-examples").value = f"{EXAMPLES}\nWH-1"
        await user.should_see("3 exemples reconnus sur 4")
        assert _widget(user, "part-max-3").value == 4  # the parts are the user's now
        user.find(marker="code-save").click()
        await user.should_see("Pas encore utilisé", retries=20)
    saved = codes.get("emplacement_d_entrepot")
    assert saved["searchable"] == ["allee"]
    assert saved["pattern"].startswith("WH(?P<site>[0-9]{2,2})(?P<allee>[A-Z]{1,1})")
    assert describe(saved) == "WH + 2 chiffres + 1 lettre + 3 à 4 chiffres"


async def test_expert_description(backend: LocalBackend) -> None:
    async with user_simulation(build_root(backend)) as user:
        await user.open("/codes/new")
        _widget(user, "code-label").value = "Lot"
        _widget(user, "code-examples").value = "L2026-17\nlot 2025/3"
        _widget(user, "code-mode").value = "expert"
        await user.should_see(marker="code-pattern")
        user.find(marker="step-add").click()
        position = len(get_steps(user)) - 1
        _widget(user, f"step-{position}").value = "remove_prefix"
        _widget(user, f"step-text-{position}").value = "LOT"
        _widget(user, "code-pattern").value = r"L?(?P<annee>\d{4})(?P<numero>\d{1,3})"
        await user.should_see("2 exemples reconnus sur 2")
        _widget(user, "code-searchable").value = ["annee"]
        _widget(user, "code-facet").value = "annee"
        user.find(marker="component-add").click()
        _widget(user, "component-partie_1").value = r"(\d)$"
        await user.should_see("2 exemples reconnus sur 2")
        for wrong, message in (
            ("(", "Expression régulière incorrecte"),
            ("(a+)+b", "{1,10}"),
        ):
            _widget(user, "code-pattern").value = wrong
            await user.should_see(message)
        user.find(marker="code-save").click()
        await user.should_see(marker="code-error")
        _widget(user, "code-pattern").value = r"L?(?P<annee>\d{4})(?P<numero>\d{1,3})"
        _widget(user, "code-searchable").value = ["annee"]
        _widget(user, "code-facet").value = "annee"
        _widget(user, "code-mode").value = "simple"  # a sketch cannot say this
        await user.should_see("va plus loin que le mode simple")
        assert _widget(user, "code-mode").value == "expert"
        user.find(marker="code-save").click()
        await user.should_see("Pas encore utilisé", retries=20)
        saved = backend.workspace.codes.get("lot")
        assert saved["facet"] == "annee"
        assert saved["components"] == {"partie_1": r"(\d)$"}
        assert get_registry().create("lot").extract("lot 2025/3")["annee"] == "2025"

        await user.open("/code/lot")  # opens as it was written
        assert _widget(user, "code-mode").value == "expert"
        assert _widget(user, "code-searchable").value == ["annee"]
        assert _widget(user, "code-facet").value == "annee"


def get_steps(user) -> list:
    return [
        marker
        for element in user.find(marker="code-steps").elements
        for child in element.descendants()
        for marker in child._markers
        if marker.startswith("step-remove-")
    ]


async def test_json_and_deletion(backend: LocalBackend) -> None:
    async with user_simulation(build_root(backend)) as user:
        await user.open("/codes/new")
        _widget(user, "code-label").value = "Contrat"
        _widget(user, "code-mode").value = "expert"
        _widget(user, "code-json").value = '{"patern": "x"}'
        user.find(marker="code-json-apply").click()
        await user.should_see("Clé inconnue dans le JSON : patern")
        _widget(user, "code-json").value = '{"pattern": "C[0-9]{4}", "sensitive": true}'
        user.find(marker="code-json-apply").click()
        assert _widget(user, "code-pattern").value == "C[0-9]{4}"
        assert _widget(user, "code-sensitive").value is True
        user.find(marker="code-save").click()
        await user.should_see("Pas encore utilisé", retries=20)
        await user.open("/codes/new")
        _widget(user, "code-label").value = "contrat"
        _widget(user, "code-examples").value = "C1234"
        user.find(marker="code-save").click()
        await user.should_see("Un code porte déjà ce nom.")
        _widget(user, "code-label").value = "Email"
        user.find(marker="code-save").click()
        await user.should_see("Ce nom est déjà pris")
        await user.open("/code/contrat")
        user.find(marker="code-delete").click()
        await user.should_see(marker="confirm-code-delete")
        user.find(marker="confirm-code-delete").click()
        await user.should_see("Aucun code.", retries=20)
        await user.open("/code/contrat")
        await user.should_see("Aucun code « contrat »")
    assert not get_registry().has("contrat")


async def test_from_a_column(backend: LocalBackend, tmp_path: Path) -> None:
    async with user_simulation(build_root(backend)) as user:
        await user.open("/datasets/new")
        user.find(marker="server-path").type("stock.csv")
        user.find(marker="use-path").click()
        await user.should_see(marker="role-emplacement", retries=20)
        role = _widget(user, "role-emplacement")
        before = role.value
        role.value = "+code"
        await user.should_see(marker="code-dialog")
        assert role.value == before
        await user.should_see("12 exemples reconnus sur 12")
        assert _widget(user, "code-label").value == "Emplacement"
        _widget(user, "part-name-2").value = "allee"
        _widget(user, "part-search-2").value = True
        _widget(user, "code-facet").value = "allee"
        user.find(marker="code-save").click()
        assert role.value == "emplacement"
        await user.should_see("Facette par allee")
        _widget(user, "part-emplacement").value = True
        user.find(marker="create").click()
        await user.should_see("12 documents dans l'index « stock ».", retries=50)
        await user.open("/code/emplacement")
        await user.should_see("Utilisé par stock")
        await user.should_not_see(marker="code-delete")
    for query, count in (("wh01a000", 1), ("WH-01 A-000", 1), ("a", 4)):
        assert backend.query("stock", QueryRequest(query)).total == count, query
    fields = {f.target: f for f in backend.dataset("stock").mapping.fields}
    assert fields["emplacement_allee"].component == "allee"

    get_registry().unregister("emplacement")  # as in another process
    again = Workspace(tmp_path / "ws")
    assert again.datasets.get("stock").mapping == backend.dataset("stock").mapping
    assert again.code_users("emplacement") == ["stock"]


async def test_without_workspace() -> None:
    backend = LocalBackend(SearchHub())
    async with user_simulation(build_root(backend)) as user:
        for path in ("/codes", "/codes/new"):
            await user.open(path)
            await user.should_see(marker="codes-off")
        await user.open("/code/x")
        await user.should_see("Aucun code « x »")


def test_words() -> None:
    assert code_name("N° de lot") == "n_de_lot"
    assert code_name("3e étage") == "c_3e_etage"
    assert code_name("--") == ""
    assert explain(ValueError("something new")) == "something new"
    assert describe({"name": "a"}) == "Description avancée"
    definition = sketch_from_examples(["12", "1234"]).definition("a")
    assert describe(definition) == "2 à 4 chiffres"
