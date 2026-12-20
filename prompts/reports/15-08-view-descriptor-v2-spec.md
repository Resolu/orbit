# `orbit.view/2` — Spécification du descriptif déclaratif enrichi

| | |
|---|---|
| **Prompt** | 15-08 (phase 15 — Extensibilité de l'UI des plugins) |
| **Statut proposé** | VALIDATED (revue orchestrateur du schéma et des tests v1/v2 requise) |
| **Prérequis vérifiés** | 15-07 VALIDATED (publication SDK, payloads bornés) · 03-06 VALIDATED (`orbit.view/1`) · 04-07 VALIDATED (registre + rendu v1) · 15-01 VALIDATED (§10.2, DEC-J08) |
| **Documents de référence** | `prompts/reports/15-01-plugin-web-ui-spec.md` §10.2 (fait foi), `prompts/reports/view-descriptor-spec.md` §1–3 |
| **Implémentation** | `core/src/orbit/core/ui/schemas/orbit.view-2.json`, `core/src/orbit/core/ui/descriptors.py` |
| **Documentations** | Aucune modification : `documentation/` reste source de vérité (DEC-J05) |

## 1. Principe et versionnage

`orbit.view/2` est une **sur-ensemble fermé** d'`orbit.view/1` : mêmes champs racine,
mêmes `$defs` de base, mêmes règles de fermeture (`additionalProperties: false` à
chaque niveau), mêmes sources de données (`state`, `payloads`), mêmes `binding` et
`valueSource`. Il ajoute un ensemble borné de nœuds et étend deux définitions
(`stateEnum`, `nodeFormLayout`).

- `format` porte la version majeure (`orbit.view/1`, `orbit.view/2`). Le registre
  sélectionne le validateur JSON Schema selon `format` ; un format inconnu est
  refusé avec un message listant les formats servis.
- **La v1 est gelée** : `orbit.view-1.json` n'est pas modifié et un document v1
  reste validé par le schéma v1. La rétrocompatibilité est prouvée par la suite
  v1 existante (`tests/unit/test_view_descriptors.py`, `test_view_actions.py`).
- Les deux fichiers de schéma sont **autonomes** (chacun embarque ses `$defs`) :
  c'est le prix d'un format versionné servi indépendamment par le Host. Toute
  correction commune doit être appliquée deux fois et couverte par les tests v1
  et v2 ; c'est une limite de maintenance assumée, jamais une génération à
  l'exécution.
- `SUPPORTED_VIEW_FORMATS = {"orbit.view/1", "orbit.view/2"}` documente
  l'ensemble côté Core ; `VIEW_DESCRIPTOR_FORMAT = "orbit.view/1"` reste exporté
  pour ne casser aucun import existant. `VIEW_DESCRIPTOR_FORMATS` du SDK porte
  les deux formats.

Aucun HTML, CSS, JS, expression ou champ libre n'est ajouté : tous les nouveaux
nœuds sont fermés et leurs apparences restent des variantes et des tokens
sémantiques interprétés par le Host.

## 2. Nouveaux nœuds

Tous les nœuds acceptent, comme en v1, `id` (unique dans l'arbre), `when`
(`boolSource`, optionnel) et `a11y` (optionnel sauf mention contraire).

| Nœud (`type`) | Champs requis | Champs optionnels | Bornes |
|---|---|---|---|
| `Chart` | `id`, `type`, `variant`, `series`, `a11y` | `x_labels`, `threshold`, `when` | `variant` ∈ `line`/`bar`/`sparkline` ; `series` 1–6 ; `x_labels` 1–200 ; 200 points/série ; 2 000 points au total |
| `Metric Card` | `id`, `type`, `label`, `value`, `a11y` | `unit`, `delta`, `sparkline`, `status`, `when` | `sparkline` 1–60 ; `unit` ≤ 16 car. |
| `Tabs` | `id`, `type`, `items` | `active`, `when`, `a11y` | `items` 2–8 ; `children` 1–16 par onglet |
| `Columns` | `id`, `type`, `columns`, `children` | `when`, `a11y` | `columns` 1–4 ; `children` 1–8 et ≥ `columns` |
| `Markdown` | `id`, `type`, `text` | `when`, `a11y` | `text` = `textSource` ; rendu ≤ 8 192 caractères résolus |
| `Form Layout` (étendu) | `id`, `type`, `variant`, `fields` | `editable`, `submit`, `when`, `a11y` | `fields` 1–24 ; `options` 1–50 ; `rows` 2–12 |

### 2.1 `Chart`

```json
{
  "id": "sleep-chart",
  "type": "Chart",
  "variant": "line",
  "series": [
    {
      "label": {"key": "chart.sleep"},
      "unit": "h",
      "points": [
        {"kind": "literal", "value": 7.2},
        {"kind": "binding", "binding": {"source": "state", "path": "trend"}}
      ],
      "state": "partial"
    }
  ],
  "x_labels": [{"key": "chart.mon"}, {"key": "chart.tue"}],
  "threshold": 8,
  "a11y": {"name_key": "chart.sleep.name", "table_fallback": true}
}
```

- `series[].points` est soit un tableau de 1 à 200 `valueSource`, soit un `binding`
  vers un tableau de nombres de la source de vérité. Le rendu doit refuser une
  valeur non numérique (15-09) : le schéma ne peut pas typer le contenu d'un
  binding.
- `a11y.name_key` est requis et `a11y.table_fallback` doit valoir `true`
  (A11Y-003 : jamais la couleur seule ; l'alternative tabulaire textuelle est
  obligatoire). `description_key` est optionnel.
- Aucun axe n'est calculé par le plugin, aucune couleur n'est déclarée,
  `threshold` est un simple nombre comparé par le Host.

### 2.2 `Metric Card`

```json
{
  "id": "hrv-metric",
  "type": "Metric Card",
  "label": {"key": "metric.hrv"},
  "value": {"kind": "binding", "binding": {"source": "state", "path": "trend[0]"}},
  "unit": "ms",
  "delta": {"value": {"kind": "literal", "value": 2}, "direction": "up"},
  "sparkline": [{"kind": "literal", "value": 1}, {"kind": "literal", "value": 2}],
  "status": "partial",
  "a11y": {"name_key": "metric.hrv.name"}
}
```

`delta.direction` ∈ `up`/`down`/`flat` ; `sparkline` est un tableau de
`valueSource` (le rendu vérifie que ce sont des nombres).

### 2.3 `Tabs`

```json
{
  "id": "sections",
  "type": "Tabs",
  "active": "history",
  "items": [
    {
      "id": "history",
      "label": {"key": "tabs.history"},
      "children": [{"id": "advice", "type": "Markdown", "text": {"key": "markdown.advice"}}]
    },
    {
      "id": "config",
      "label": {"key": "tabs.config"},
      "children": [{"id": "settings-form", "type": "Form Layout", "variant": "one-column", "fields": [{"label": {"key": "form.prompt"}, "control": "text", "value": {"kind": "literal", "value": "x"}}]}]
    }
  ]
}
```

- `active` est optionnel : à défaut le premier onglet est actif. Un seul onglet
  est actif ; `active` doit référencer un `items[].id` existant (contrôle
  sémantique).
- Les `items[].id` sont uniques au sein du nœud `Tabs`. Les rôles ARIA
  `tablist`/`tab`/`tabpanel` et la navigation clavier sont du ressort du rendu
  (15-09).

### 2.4 `Columns`

```json
{
  "id": "layout",
  "type": "Columns",
  "columns": 2,
  "children": [
    {"id": "sleep-chart", "type": "Chart", "variant": "bar", "series": [{"label": {"key": "chart.sleep"}, "points": [{"kind": "literal", "value": 1}]}], "a11y": {"name_key": "chart.sleep.name", "table_fallback": true}},
    {"id": "hrv-metric", "type": "Metric Card", "label": {"key": "metric.hrv"}, "value": {"kind": "literal", "value": 1}, "a11y": {"name_key": "metric.hrv.name"}}
  ]
}
```

`columns` est une grille responsive bornée 1–4 ; chaque colonne déclarée doit
recevoir au moins un nœud (`len(children) >= columns`, contrôle sémantique).

### 2.5 `Markdown`

```json
{"id": "advice", "type": "Markdown", "text": {"key": "markdown.advice"}}
```

`text` est un `textSource` (clé i18n ou binding), jamais une chaîne libre : le
HTML brut n'est **pas représentable** dans le schéma. Le sous-ensemble rendu
(titres, paragraphes, listes, emphase, code inline, liens internes seulement) et
la borne de 8 192 caractères résolus sont appliqués par le rendu (15-09), qui
échappe tout le reste en texte.

### 2.6 `Form Layout` étendu

```json
{
  "id": "settings-form",
  "type": "Form Layout",
  "variant": "one-column",
  "editable": true,
  "fields": [
    {"key": "prompt", "label": {"key": "form.prompt"}, "control": "textarea", "value": {"kind": "binding", "binding": {"source": "state", "path": "trend"}}, "required": true, "rows": 4, "help": {"key": "form.prompt.help"}},
    {"key": "model", "label": {"key": "form.model"}, "control": "select", "value": {"kind": "literal", "value": "m1"}, "options": [{"value": "m1", "label": {"key": "model.m1"}}]},
    {"key": "enabled", "label": {"key": "form.enabled"}, "control": "toggle", "value": {"kind": "literal", "value": true}},
    {"key": "effort", "label": {"key": "form.effort"}, "control": "number", "value": {"kind": "literal", "value": 3}}
  ],
  "submit": {
    "action": "save-config",
    "confirm": {"title_key": "confirm.title", "message_key": "confirm.message", "confirm_key": "confirm.ok"}
  }
}
```

- `editable` absent ou `false` : comportement v1 inchangé (lecture seule),
  `submit` interdit.
- `editable: true` : `submit` requis et chaque champ doit porter un `key`.
- `control` ∈ `text`/`textarea`/`select`/`checkbox`/`toggle`/`number` (v1 +
  `number`). `select` exige `options` ; `options` est interdit ailleurs. `rows`
  n'est permis que pour `textarea`.
- Les `key` sont uniques par formulaire (contrôle sémantique) et `submit.action`
  doit exister dans `actions` du descriptif.
- La soumission envoie les valeurs au handler d'action de la vue (15-06) ; le
  descriptif n'écrit jamais directement la configuration (décision du handler,
  15-10).

## 3. État canonique `partial`

`stateEnum` de la v2 ajoute `partial` (entre `completed` et `failed`) en
conservant `unknown`. Motivation : `next_step.md` §4 relève qu'un résultat
partiel est aujourd'hui présenté comme `failed`. `partial` est un état terminal
distinct, `unknown` reste l'état « indeterminé ». La v1 n'est pas modifiée : un
descriptif v1 ne peut pas utiliser `partial`. Décision **retenue** (ajouté).

## 4. Règles sémantiques (Core, au-delà du schéma)

Appliquées à **tous les formats**, après validation du schéma :

1. `id` de nœud unique dans tout l'arbre (parcours récursif `children` et
   `items[].children`).
2. Toute `action` référencée existe dans `actions` : nœud, item de liste, onglet,
   et `submit.action` d'un formulaire.
3. Tout `refresh` d'un résultat d'action cible un nœud existant (y compris dans
   un onglet).
4. Toute `subscriptions[].nodes` cible un nœud existant (y compris un contrôle).
5. `items[].id` uniques par nœud `Tabs` ; `active` référence un onglet existant.
6. `fields[].key` uniques par formulaire.
7. `len(Columns.children) >= Columns.columns`.
8. Somme des points de toutes les séries de tous les `Chart` ≤ 2 000.
9. Un `view_id` appartient au namespace du plugin, la vue est enregistrée dans
   le `UiBridge`, et une vue web n'a pas de descriptif (règles 15-07).

## 5. Limites anti-DoS

En plus des `maxItems`/`maxProperties` du schéma :

| Limite | Valeur | Où |
|---|---|---|
| Taille sérialisée du descriptif | 1 MiB | SDK + Core (15-07) |
| Profondeur de l'arbre de nœuds | 12 (racine = 1) | Core, parcours itératif |
| Nombre total de nœuds | 500 | Core, parcours itératif |
| Points par série | 200 | Schéma |
| Séries par graphique | 6 | Schéma |
| Points de graphique au total | 2 000 | Core |

Le parcours de contrôle est **itératif** : un document hostile ne peut pas
provoquer un dépassement de pile avant d'être refusé. Les limites de profondeur
et de nombre de nœuds s'appliquent aussi à la v1 (durcissement) ; elles ne
rejettent aucun document v1 réel existant de la suite.

La borne de 2 000 points au total est structurellement inatteignable tant que
6 séries × 200 points = 1 200 est le maximum : elle est conservée pour
l'avancement d'un futur format (séries plus nombreuses) et documentée comme
telle plutôt que supprimée.

## 6. Exemple complet valide

```json
{
  "format": "orbit.view/2",
  "view_id": "hello-world.main",
  "revision": 1,
  "locale": "en",
  "state": {"trend": [1, 2, 3], "status": "partial"},
  "root": {
    "id": "root-panel",
    "type": "Panel",
    "variant": "standard",
    "children": [
      {
        "id": "layout",
        "type": "Columns",
        "columns": 2,
        "children": [
          {
            "id": "sleep-chart",
            "type": "Chart",
            "variant": "line",
            "series": [{"label": {"key": "chart.sleep"}, "unit": "h", "points": [{"kind": "literal", "value": 7.2}, {"kind": "binding", "binding": {"source": "state", "path": "trend"}}], "state": "partial"}],
            "x_labels": [{"key": "chart.mon"}, {"key": "chart.tue"}],
            "threshold": 8,
            "a11y": {"name_key": "chart.sleep.name", "table_fallback": true}
          },
          {
            "id": "hrv-metric",
            "type": "Metric Card",
            "label": {"key": "metric.hrv"},
            "value": {"kind": "binding", "binding": {"source": "state", "path": "trend[0]"}},
            "unit": "ms",
            "delta": {"value": {"kind": "literal", "value": 2}, "direction": "up"},
            "sparkline": [{"kind": "literal", "value": 1}, {"kind": "literal", "value": 2}],
            "status": "partial",
            "a11y": {"name_key": "metric.hrv.name"}
          }
        ]
      },
      {
        "id": "sections",
        "type": "Tabs",
        "active": "history",
        "items": [
          {"id": "history", "label": {"key": "tabs.history"}, "children": [{"id": "advice", "type": "Markdown", "text": {"key": "markdown.advice"}}]},
          {"id": "config", "label": {"key": "tabs.config"}, "children": [{"id": "settings-form", "type": "Form Layout", "variant": "one-column", "editable": true, "fields": [{"key": "prompt", "label": {"key": "form.prompt"}, "control": "textarea", "value": {"kind": "binding", "binding": {"source": "state", "path": "trend"}}, "required": true, "rows": 4}, {"key": "model", "label": {"key": "form.model"}, "control": "select", "value": {"kind": "literal", "value": "m1"}, "options": [{"value": "m1", "label": {"key": "model.m1"}}]}], "submit": {"action": "save-config", "confirm": {"title_key": "confirm.title", "message_key": "confirm.message", "confirm_key": "confirm.ok"}}}]}
        ]
      }
    ]
  },
  "actions": {"save-config": {"kind": "invoke", "invocation_id": "9c3f1b2a-4d6e-4a2f-9b41-8f0c2f1e7a55", "handler": "save_config", "on": {"success": {"refresh": ["advice"]}}}},
  "subscriptions": {"chart-updated": {"event": "core.chart.updated", "nodes": ["sleep-chart"]}}
}
```

## 7. Divergences et arbitrages consignés

| # | Source | Constat | Application |
|---|---|---|---|
| D1 | 15-01 §10.2 vs prompt §5.2 | Le contrat `Metric Card` de 15-01 n'impose pas `a11y` ; le prompt exige `a11y.name_key`. | Prompt appliqué (plus strict, A11Y). |
| D2 | 15-01 §10.2 vs prompt §5.2 | `table_fallback` est décrit comme un booléen ; le prompt impose l'alternative tabulaire. | `const: true` : la seule valeur valide garantit A11Y-003. |
| D3 | prompt §5.3 vs contrat | Le prompt parle de `name` de champs uniques ; le contrat 15-01 utilise `key`. | `key` retenu (cohérent avec le contrat) ; unicité contrôlée. |
| D4 | prompt §5.2 | `Tabs` ne définit pas l'onglet actif. | `active` optionnel ajouté (défaut : premier), contrôlé sémantiquement. |
| D5 | prompt §5.2 | 6 séries × 200 points = 1 200 < 2 000. | Borne totale conservée et documentée comme inatteignable aujourd'hui. |
| D6 | 15-01 §10.2 | `Chart` y est recommandé, `Markdown` « optionnel ». | Les deux sont implémentés, conformément au prompt 15-08. |

## 8. Impacts aval

- **15-09** implémente les types TypeScript, la revalidation Host et les composants
  `DsChart`, `DsTabs`, `DsMarkdown`, `DsMetricCard` (ou mapping existant), le rendu
  sûr du Markdown (échappement, liens internes), le refus des bindings non
  numériques de séries et la borne de 8 192 caractères du Markdown résolu.
- **15-10** branche le formulaire éditable sur `ctx.config.save` via l'action
  `submit` ; le descriptif n'écrit jamais la configuration lui-même.
- Aucun changement n'est requis dans `documentation/` ; les propositions H13/H14
  de 15-01 restent soumises au commanditaire.
