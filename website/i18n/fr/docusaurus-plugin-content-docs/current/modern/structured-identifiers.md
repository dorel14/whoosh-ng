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
| `uuid` | `UUIDAnalyzer` | Minuscules, avec tirets | version |
| `ip` | `IPAddressAnalyzer` | Forme la plus courte | version, scope |
| `postal_code` | `PostalCodeAnalyzer(country=...)` | Sans espace, majuscules, zéros gardés | country, area |

`phone` demande `pip install "whoosh-ng[phone]"`. Sans `region`, seuls les numéros qui commencent par `+` sont compris.

## Ce que trouve une recherche

- **L'identifiant, quelle que soit son écriture.** `06 12 34 56 78` et `+33612345678` se trouvent l'un l'autre, tout comme un UPC de 12 chiffres et le même EAN de 13. Avec un `QueryParser` seul, mettez entre guillemets une valeur qui contient des espaces.
- **Une de ses parties.** `example.com` trouve les adresses de ce domaine. Une adresse complète ne trouve que cette adresse. `components=["domain"]` choisit ce qui est indexé, `components=[]` n'indexe que la forme canonique.
- **Une valeur fausse, telle qu'elle est écrite.** La validation n'arrête jamais une indexation et ne corrige jamais : un EAN dont la clé est fausse se trouve par ses propres chiffres.

La casse ne compte pas dans une recherche. Les paramètres d'une URL ne sont pas indexés, car ils contiennent souvent des clés ou des données personnelles.

## Validation

`result.validation` contient un `status` (`valid`, `invalid`, `partial`, `unknown`, `not_applicable`) et des codes : `check_digit`, `length`, `no_scheme`, `no_region`... Elle juge la forme, pas l'existence de l'adresse ou du produit. Aucun appel réseau n'est fait. La valeur n'apparaît jamais dans une erreur, un journal ou le `repr` d'un résultat.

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

## Vos propres identifiants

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
