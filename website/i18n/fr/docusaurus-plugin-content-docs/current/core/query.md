---
title: "Langage de requête"
sidebar_position: 35
---

# Langage de requête

Whoosh-NG fournit un langage de requête puissant similaire à Lucene, ainsi qu'une API de requêtes programmatique.

## Syntaxe de requête

### Termes de base

```
bonjour                    # Terme unique
bonjour monde              # Termes multiples (AND par défaut)
bonjour OU monde           # OR explicite
"bonjour monde"            # Phrase
```

### Spécification de champ

```
titre:python               # Recherche dans le champ titre
titre:"Tutoriel Python"    # Phrase dans un champ spécifique
```

### Opérateurs booléens

```
python AND whoosh
python OR whoosh
python AND NOT java
python AND (whoosh OR lucene)
```

`python AND NOT java` donne `And([Term("python"), Not(Term("java"))])`. La recherche ne parcourt que les documents qui contiennent `python` et saute ceux qui contiennent `java` : un `NOT` coûte à peu près autant que les clauses positives. Chaque clause `NOT` ajoute 1,0 au score de chaque résultat, ce qui ne change pas le classement.

### Préfixe et jokers

```
pyth*                     # Requête préfixe
pyth?n                    # Joker caractère unique
```

Les requêtes préfixe, joker, regex et floues se développent en termes de
l'index et classent les documents avec la pondération du searcher (BM25F par
défaut), comme un `OR` de ces termes. Passez `constantscore=True` quand la
clause sert de filtre : chaque document trouvé reçoit alors le `boost` de la
requête, et la clause ne fausse pas le classement des autres clauses.

```python
from whoosh.query import And, Prefix, Term

classee = Prefix("content", "pyth")                      # classée (défaut)
filtre = Prefix("tags", "lang-", constantscore=True)     # score 1.0 partout
q = And([Term("content", "recherche"), filtre])
```

:::note Changé en 7.0
Avant la 7.0, ces requêtes avaient `constantscore=True` par défaut, mais le
score constant ne s'appliquait que sur les petits index (jusqu'à 5000
documents) : les gros index les classaient quand même. Elles sont désormais
classées par défaut sur tous les index, et `constantscore=True` donne le même
score sur tous les index.
:::

### Requêtes de plage

```
date:[2020 TO 2025]
prix:[10 TO 50]
rating:[4.0 TO *]         # Plage ouverte
```

### Recherche floue

```
python~2                  # Distance d'édition <= 2
lucene~1                  # Correspondance approximative
```

### Recherche de proximité

```
"bonjour monde"~5         # Dans un rayon de 5 termes
```

### Boost

```
python^2.0 whoosh         # Booster python par 2x
(titre:python)^3 content:python  # Booster les matches dans titre
```

## Classes de requêtes

Construisez des requêtes programmatiquement :

```python
from whoosh.query import *

# Terme simple
q = Term("content", "python")

# AND
q = And([Term("content", "python"), Term("content", "whoosh")])

# OR
q = Or([Term("content", "python"), Term("content", "lucene")])

# Phrase
q = Phrase("content", ["bonjour", "monde"])

# Plage
q = NumericRange("prix", 10, 50)
q = DateRange("date", datetime(2020,1,1), datetime(2025,1,1))

# Préfixe
q = Prefix("content", "pyth")
```

## MultifieldParser

Recherchez plusieurs champs avec des boosts différents :

```python
from whoosh.qparser import MultifieldParser

qp = MultifieldParser(
    ["titre", "content", "tags"],
    schema,
    fieldboosts={"titre": 2.0, "tags": 1.5}
)
q = qp.parse("python recherche")
```

## Échappement des caractères spéciaux

```
titre\:python              # Deux-points littéral
chemin\:\/\/exemple        # Échapper les caractères spéciaux
```
