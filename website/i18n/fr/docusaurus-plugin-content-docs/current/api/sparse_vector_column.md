---
title: "SparseVectorColumn"
sidebar_position: 205
---

# SparseVectorColumn

`whoosh_modern.columns.SparseVectorColumn` stocke un vecteur creux de longueur
variable par document (par exemple des embeddings SPLADE sur un vocabulaire de
30 522 termes). C'est du **stockage uniquement** : il n'y a ni recherche creuse
ni index inversé creux. Numpy n'est pas importé.

Un vecteur dense `float32` sur 30 522 dimensions coûte 122 088 octets par
document ; un vecteur creux typique de 50 dimensions actives coûte 412 octets
plus 8 octets d'offset.

## Utilisation

```python
from whoosh import fields
from whoosh_modern.columns import SparseVectorColumn


class SparseField(fields.STORED):
    def __init__(self):
        super().__init__()
        self.column_type = SparseVectorColumn(dimension=30522, dtype="float16")

    def to_column_value(self, value):
        return value  # dict, tuple (indices, weights), None ou bytes
```

Valeurs acceptées : un dictionnaire `{index: poids}`, un tuple
`(indices, poids)`, `None` (manquant) ou un enregistrement déjà encodé
(`bytes`, validé). `default_value()` vaut `None`. Les indices sont des entiers
strictement croissants (sans doublon) dans `[0, dimension)` ; les poids sont
finis et représentables dans le dtype. Les dtypes supportés sont `float32` et
`float16`. Toute violation lève `SparseVectorError` (une `ValueError`).

## Lecture

Le lecteur d'index renvoie un `SparseVectorReader` :

- `reader[docnum]` : octets bruts de l'enregistrement (ce que la fusion de
  segments renvoie au writer).
- `decode(docnum, validate=True)` : `(indices, poids)`, `((), ())` pour un
  vecteur vide, `None` pour une valeur manquante.
- `has_value(docnum)`, `nnz(docnum)`, `verify()`.

Une colonne tronquée ou corrompue lève `CorruptSparseColumnError` (sous-classe
de `SparseVectorError`) ; le lecteur ne renvoie jamais de données invalides en
silence.

## Format binaire (version 1)

Tous les entiers sont en little-endian.

```text
[enregistrements][table d'offsets][pied de page : 32 octets]
```

- Enregistrement : `nnz:u32`, `indices:u32[nnz]`, `poids:(f32|f16)[nnz]`. Pas
  d'alignement.
- Table d'offsets : `doccount + 1` entrées `u64` relatives à la région des
  enregistrements ; la dernière est une sentinelle égale à `data_len`.
- Pied de page : magic `WSPVCOL1`, `version:u16` (1), `dtype_code:u8`
  (1 = float32, 2 = float16), `flags:u8` (0), `dimension:u32`, `doccount:u64`,
  `data_len:u64`.

Exemple (float32, indices `[184, 921]`, poids `[0.83, 1.27]`) :

```text
02000000  b8000000 99030000  e17a543f 5c8fa23f
```

### Vide ou manquant

`nnz = 0` est un vecteur vide explicite. `nnz = 0xFFFFFFFF` (enregistrement de
quatre octets) marque une valeur manquante : document sans valeur, trou ou
`None`.

### Cycle de vie du writer

Le codec appelle `finish(doccount)` une fois à la fermeture du segment.
`finish` complète les documents manquants, écrit la table d'offsets et le pied
de page, et est idempotent pour un même `doccount`.
