---
title: Identifiants structurés
description: Analyseurs pour e-mails, URL, téléphones, codes produits, UUID, adresses IP et codes postaux
---

# Identifiants structurés

Une adresse e-mail, un numéro de téléphone ou un EAN est une valeur en plusieurs parties, pas une phrase. Un analyseur de texte la coupe au mauvais endroit, et un nombre perd ses zéros. Les analyseurs de `whoosh_modern.analysis.structured` gardent la valeur, lui donnent une forme canonique, en extraient les parties et la vérifient.

```python
from whoosh.fields import TEXT, Schema
from whoosh_modern.analysis.structured import EmailAnalyzer, GTINAnalyzer, PhoneNumberAnalyzer

schema = Schema(
    email=TEXT(analyzer=EmailAnalyzer(), phrase=False, stored=True),
    ean=TEXT(analyzer=GTINAnalyzer(), phrase=False, stored=True),
    telephone=TEXT(analyzer=PhoneNumberAnalyzer(region="FR"), phrase=False, stored=True),
)

result = EmailAnalyzer().analyze("John.Doe+Shop@Example.COM")
result.raw                     # "John.Doe+Shop@Example.COM"
result.normalized              # "John.Doe+Shop@example.com"
result.components["domain"]    # "example.com"
result.validation.status       # "valid"
```

## Analyseurs

| Nom | Classe | Forme canonique | Composants (indexés en gras) |
|---|---|---|---|
| `email` | `EmailAnalyzer` | Domaine en minuscules ; points et `+tag` gardés | **local**, **domain**, user, tag |
| `url` | `URLAnalyzer` | Équivalences de la RFC 3986, sans mot de passe | scheme, **host**, **domain**, subdomain, port, **path**, query, fragment, user |
| `phone` | `PhoneNumberAnalyzer(region=...)` | E.164 : `+33612345678` | country_code, region, **national**, extension |
| `gtin` | `GTINAnalyzer(canonical=...)` | Chiffres seuls, zéros gardés | format, gtin14, check_digit |
| `sscc` | `SSCCAnalyzer(company_prefix_length=...)` | 18 chiffres, sans `(00)` | extension_digit, company_prefix, serial_reference, check_digit |
| `gs1` | `GS1Analyzer(extra=...)` | `(01)...(10)...` | **gtin**, **sscc**, **lot**, **serial**, **expiration_date**, **order_number**... |
| `uuid` | `UUIDAnalyzer` | Minuscules, avec tirets | version |
| `ip` | `IPAddressAnalyzer` | Forme la plus courte | version, scope |
| `postal_code` | `PostalCodeAnalyzer(country=...)` | Sans espace, majuscules, zéros gardés | country, area |

`phone` demande `pip install "whoosh-ng[phone]"`. Sans `region`, seuls les numéros qui commencent par `+` sont compris.

### Entreprises, personnes et produits

| Nom | Options | Forme canonique | Composants |
|---|---|---|---|
| `siren` | | 9 chiffres | |
| `siret` | | 14 chiffres | **siren**, nic |
| `vat` | `country` des numéros écrits sans pays | `FR40303265045` | country, **national_number** (en France, le SIREN) |
| `iban` | | sans espaces | country, bank_code |
| `nir` | `components` | sans espaces | sur demande : sex, birth_year, birth_month, department |
| `isbn` | | 13 chiffres | **isbn10** |
| `issn` | | `0378-5955` | |
| `isrc` | | 12 caractères | country, registrant, year, designation |
| `vin` | | 17 caractères | wmi, vds, **vis** (les huit derniers) |
| `sku` | `separators`, `names` des parties | `VISM620` | **parts**, ou vos noms |

La clé du numéro de TVA est vérifiée pour l'Allemagne, la Belgique, le Danemark, la France, l'Italie, le Luxembourg, la Pologne et le Portugal. Ailleurs, seule la forme l'est, avec l'avertissement `format_only`. Aucun service n'est appelé : un identifiant valide peut ne pas exister.

:::warning Données privées
`iban` et `nir` sont *sensibles* : ils se trouvent entiers, jamais par un préfixe, un joker ou un composant, et un dataset les laisse de côté tant que vous ne choisissez pas autrement. Le numéro de sécurité sociale (NIR) dit le sexe, la date et le lieu de naissance d'une personne, et la loi française encadre son usage : vérifiez que vous avez le droit de le traiter avant de l'indexer. Un champ *stocké* montre toujours sa valeur dans les résultats.
:::

### Douane et commerce international

| Nom | Options | Forme canonique | Composants |
|---|---|---|---|
| `incoterm` | | `FCA Rouen` | **rule**, place, version, group (`any`, `sea`) |
| `customs_code` | `region` (`EU` par défaut) | `1806101500` | chapter, **heading**, **subheading**, **cn**, **taric**, additional_code |
| `eori` | | `FR73282932000074` | country, **national_number** |
| `mrn` | | 18 caractères | year, country, reference |
| `container` | | `CSQU3054383` | owner, category, **serial**, check_digit |

- **Codes douaniers** : ils commencent par les six chiffres du Système harmonisé (SH), les mêmes partout. L'Union européenne en ajoute deux (nomenclature combinée, NC), puis deux (TARIC), puis des codes additionnels. `1806` trouve tous les produits de cette position, `1806 10` tous ceux de la sous-position. Pour un autre tarif, `region="US"` par exemple, les codes ont jusqu'à 14 chiffres et l'ensemble est `national_code`.
- **Incoterms** : les onze règles de 2020, et celles des anciennes éditions (`DAT`, `DDU`...) avec l'avertissement `former_rule`. `DAT` avec `2020` est `partial` : cette règle n'est pas dans cette édition. Le lieu se cherche mot par mot, sans accents.
- **MRN** : une clé fausse donne `partial` et non `invalid`, car tous les systèmes douaniers ne la calculent pas de la même façon.
- L'existence d'un code dans le tarif de l'année n'est pas vérifiée.

## Ce que trouve une recherche

- **L'identifiant, quelle que soit son écriture.** `06 12 34 56 78` et `+33612345678` se trouvent l'un l'autre, tout comme un UPC de 12 chiffres et le même EAN de 13. Avec un `QueryParser` seul, mettez entre guillemets une valeur qui contient des espaces.
- **Une de ses parties.** `example.com` trouve les adresses de ce domaine. Une adresse complète ne trouve que cette adresse. `components=["domain"]` choisit ce qui est indexé, `components=[]` n'indexe que la forme canonique.
- **Une valeur fausse, telle qu'elle est écrite.** La validation n'arrête jamais une indexation et ne corrige jamais : un EAN dont la clé est fausse se trouve par ses propres chiffres.

La casse ne compte pas dans une recherche. Les paramètres d'une URL ne sont pas indexés, car ils contiennent souvent des clés ou des données personnelles.

## Validation

`result.validation` contient un `status` (`valid`, `invalid`, `partial`, `unknown`, `not_applicable`) et des codes : `check_digit`, `length`, `no_scheme`, `no_region`... Elle juge la forme, pas l'existence de l'adresse ou du produit. Aucun appel réseau n'est fait. La valeur n'apparaît jamais dans une erreur, un journal ou le `repr` d'un résultat.

## Codes-barres GS1-128

`gs1` lit le contenu des codes GS1-128 (anciennement EAN-128), GS1 DataMatrix et GS1 QR, tel qu'il est imprimé avec des parenthèses ou envoyé par une douchette (`]C1`, et le séparateur `GS` ou ses écritures habituelles, `<GS>`, `{GS}`, `[FNC1]`). Les images ne sont pas décodées.

```python
from whoosh_modern.analysis.structured import GS1Analyzer, parse_gs1

for element in parse_gs1("(01)03017620422003(10)LOT26A(17)261231(3102)001250"):
    print(element.ai, element.name, element.data, element.error)
# 01 gtin 03017620422003
# 10 lot LOT26A
# 17 expiration_date 2026-12-31
# 3102 net_weight_kg 12.50
```

- Les 232 identifiants d'application (AI) du dictionnaire GS1 sont connus, avec leurs longueurs, caractères, clés et dates. `extra=("91 N..10 pallet_position",)` ajoute les vôtres.
- `(10)LOT26A` trouve le lot, et pas un numéro de série de même texte. Plusieurs éléments doivent tous être présents, dans n'importe quel ordre. Produits, palettes, lots, numéros de série, commandes et dates limites se trouvent aussi par leur seule valeur.
- Un élément faux ne cache pas les autres : le statut est `partial`, et l'avertissement le nomme (`check_digit:01`).

## Dans un dataset

`analyze()` reconnaît ces types d'après les valeurs d'une colonne, et d'après son nom quand les valeurs ne suffisent pas : `FieldReport.logical_type`. Le mapping proposé garde alors les valeurs en texte, même quand un fichier les montre comme des nombres, et ajoute une facette quand plusieurs lignes partagent un domaine ou un département :

```python
from whoosh_modern.datasets.propose import file_ref, propose_dataset

dataset = propose_dataset("clients", file_ref("clients.csv"))
# ean  -> text, analyseur "gtin"         mail        -> text, analyseur "email"
# tel  -> text, analyseur "phone"        mail_domain -> keyword, composant "domain"
```

`detect_identifier(values, name)` donne la même réponse pour une liste de valeurs, ou `None`. Les codes postaux demandent un nom de colonne explicite, et les téléphones nationaux aussi : des chiffres seuls ne prouvent rien. Les pays sont essayés dans l'ordre de `COUNTRIES`, la France d'abord ; Studio permet de changer le pays.

`parse_query()` et Studio cherchent aussi la requête entière comme un identifiant : `06 12 34 56 78` s'y tape sans guillemets.

## Choisir comment chercher

Quand l'application sait ce qu'on lui donne, `StructuredQuery` dit comment le chercher :

```python
from whoosh_modern.analysis.structured import StructuredQuery

StructuredQuery("phone", "06 12 34 56 78").build(schema)
StructuredQuery("email", "acme.fr", mode="component").build(schema)
StructuredQuery("sku", "VIS-M", mode="partial").build(schema)
StructuredQuery("sku", "VISM620", mode=["exact", "normalized", "component"]).build(schema)
```

| Mode | Trouve | Score |
|---|---|---|
| `exact` | la valeur telle quelle, jamais réécrite : un identifiant valide se trouve sous sa seule forme canonique | 4 |
| `normalized` (par défaut) | l'identifiant, quelle que soit son écriture | 3 |
| `component` | les documents qui ont cette partie | 1 |
| `partial` | les termes qui commencent par ces caractères, ou avec `match="suffix"` ou `"contains"`, finissent par eux ou les contiennent ; trois caractères au moins, jamais sur un identifiant sensible | 0,5 |

Avec plusieurs modes, un document compte une fois, avec son meilleur score ; `weights={"component": 2}` change les scores. `exact` et `normalized` ne trouvent rien pour une valeur qui n'est pas un identifiant complet. Un analyseur qui ne vérifie rien, comme `sku` sans noms, ne sait pas distinguer une partie d'un tout.

Un préréglage limite la détection à ce que contient une application : `detect_identifier(values, name, registry=StructuredAnalyzerRegistry.preset("trade"))`. Préréglages : `catalog`, `contacts`, `logistics`, `trade`, `vehicles`, `technical`.

Un analyseur coûte de 6 à 20 µs par valeur, et environ 70 µs pour un code GS1-128 de six éléments ou un téléphone, contre 4 à 8 µs pour l'analyseur de texte standard. Mesurez les vôtres avec `python -m benchmark.bench_identifiers`.

## Vos propres identifiants

[Identifiants personnalisés](custom-identifiers.md) montre comment en décrire un sans code, et comment partager des analyseurs dans un paquet. En bref :


```python
from whoosh_modern.analysis.structured import StructuredAnalyzer, get_registry

class BinAnalyzer(StructuredAnalyzer):
    name = "warehouse_bin"
    searchable = ("aisle",)            # composants à indexer

    def normalize(self, value):
        return value.strip().upper().replace(" ", "")

    def extract(self, value):
        return {"aisle": self.normalize(value)[:3]}

get_registry().register(BinAnalyzer)
```

Tout le reste a une valeur par défaut. `get_registry().create("phone", {"region": "FR"})` construit un analyseur à partir d'une configuration. Un index garde l'analyseur avec lequel il a été créé ; la classe doit pouvoir être importée pour l'ouvrir.
