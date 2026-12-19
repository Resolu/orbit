# 15-08 — `orbit.view/2` : schéma et validation Core — Rapport

| | |
|---|---|
| **Prompt** | 15-08 |
| **Statut proposé** | **VALIDATED** |
| **Date** | 2026-12-18 |
| **Branche** | `plugin-ui` (aucun commit effectué) |

## 1. Résumé

`orbit.view/2` est implémenté côté Core comme **sur-ensemble fermé** d'`orbit.view/1` :

- schéma embarqué `core/src/orbit/core/ui/schemas/orbit.view-2.json` (`$id`
  versionné `https://orbit.dev/schemas/orbit.view/2.json`) repartant du schéma v1
  et ajoutant `Chart`, `Metric Card`, `Tabs`, `Columns`, `Markdown`, ainsi que
  l'extension du `Form Layout` (éditable) et l'état canonique `partial` ;
- `ViewDescriptorRegistry` multi-format : un validateur par `format`
  (`orbit.view/1`, `orbit.view/2`), même validation sémantique et mêmes révisions
  pour les deux ; format inconnu refusé avec la liste des formats servis ;
- validation sémantique étendue au parcours récursif `children` /
  `items[].children` (ids uniques, actions de formulaire, onglets, champs,
  colonnes, référence vers un nœud dans un onglet) ;
- limites anti-DoS vérifiées par le Core en plus du schéma : profondeur 12,
  500 nœuds, points de graphique ;
- spécification `prompts/reports/15-08-view-descriptor-v2-spec.md` avec exemples
  JSON valides ;
- tests réels v2 + non-régression v1.

La v1 reste totalement supportée : `orbit.view-1.json` n'est pas modifié et les
tests v1 existants passent.

## 2. Fichiers

| Fichier | Nature |
|---|---|
| `core/src/orbit/core/ui/schemas/orbit.view-2.json` | **Créé** — schéma v2 embarqué |
| `core/src/orbit/core/ui/descriptors.py` | **Modifié** — registre multi-format, limites, sémantique étendue |
| `sdk/src/orbit/sdk/ui.py` | **Modifié** — `VIEW_DESCRIPTOR_FORMATS` inclut `orbit.view/2` |
| `tests/unit/test_view_descriptor_v2.py` | **Créé** — 29 tests v2 (schéma, sémantique, anti-DoS, registre) |
| `tests/unit/test_view_descriptors.py` | **Modifié** — le test « format inconnu » utilise `orbit.view/99` (v2 est désormais valide) |
| `tests/unit/test_view_actions.py` | **Modifié** — idem côté SDK |
| `prompts/reports/15-08-view-descriptor-v2-spec.md` | **Créé** — spécification v2 |
| `documentation/` | **Intacte** (aucune modification) |
| `next_step.md` | Non touché (non suivi, préexistant) |

## 3. Décisions

| # | Décision | Justification |
|---|---|---|
| D1 | `partial` ajouté à `stateEnum` de la v2 (v1 inchangée) | Lève l'ambiguïté de `next_step.md` §4 (partiel présenté comme échec) ; `unknown` conservé |
| D2 | `chart.a11y.table_fallback` est `const: true` | A11Y-003 : l'alternative tabulaire est obligatoire ; un booléen libre aurait permis `false` |
| D3 | `Tabs.active` optionnel (défaut : premier onglet) | Le contrat 15-01 ne précisait pas l'onglet actif ; « un seul actif » est ainsi exprimable et contrôlé |
| D4 | Champ de formulaire nommé `key` (et non `name`) | Contrat 15-01 §10.2 ; le prompt §5.3 parlait de `name` — divergence consignée |
| D5 | Borne de 2 000 points de graphique conservée | Inatteignable aujourd'hui (6 × 200 = 1 200) mais utile si le nombre de séries augmente ; documentée |
| D6 | Limites de profondeur/nombre de nœuds appliquées aux deux formats | Durcissement anti-DoS ; aucun descriptif v1 réel de la suite n'est rejeté |
| D7 | `VIEW_DESCRIPTOR_FORMAT` conservé, `SUPPORTED_VIEW_FORMATS` ajouté | Aucun import existant cassé |
| D8 | Les deux schémas restent autonomes (duplication des `$defs` de base) | Un format est servi indépendamment par le Host ; la limite de maintenance est documentée dans la spec |

## 4. Tests exécutés (résultats exacts)

| Commande | Résultat |
|---|---|
| `uv run pytest tests/unit/test_view_descriptor_v2.py tests/unit/test_view_descriptors.py tests/unit/test_view_actions.py -q` | **82 passed** in 9.49s |
| `scripts/run-tests.sh lint` | **All checks passed!** (ruff check + format, mypy : aucun problème sur 175 fichiers source) |
| `scripts/run-tests.sh` (suite complète) | **1876 passed, 4 warnings** in **583.37s** (0:09:43) |

Aucun test instable connu n'a échoué dans cette exécution : aucune relance isolée
n'était nécessaire. Les blocs JSON de la spécification ont été validés
automatiquement contre le schéma v2 : **7/7 valides**.

## 5. Critères d'acceptation

| AC | Verdict | Preuve |
|---|---|---|
| 1. `orbit.view/2` défini par un schéma embarqué/versionné avec les nouveaux nœuds et bornes | **PASS** | `orbit.view-2.json` (`$id` v2, union `node` = 13 nœuds v1 + `Chart`/`Metric Card`/`Tabs`/`Columns`/`Markdown`, `Form Layout` étendu) ; `test_v2_schema_id_is_versioned`, `test_v2_descriptor_with_every_new_node_is_valid` |
| 2. Registre accepte v1 et v2, refuse les formats inconnus | **PASS** | `SUPPORTED_VIEW_FORMATS` ; `test_unknown_format_lists_supported_formats` (message contient les deux formats) ; tests v1 verts |
| 3. Contrôles sémantiques des nouveaux nœuds | **PASS** | `test_form_submit_action_must_exist`, `test_duplicated_tab_ids_are_rejected`, `test_active_tab_must_exist`, `test_duplicated_form_field_keys_are_rejected`, `test_columns_need_at_least_one_child_per_column`, `test_refresh_target_inside_a_tab_resolves`, `test_subscription_to_a_control_node_resolves` |
| 4. Limites anti-DoS appliquées et testées | **PASS** | `test_depth_over_12_is_rejected`, `test_node_count_over_500_is_rejected`, `test_chart_series_over_200_points_is_rejected` ; parcours itératif ; borne 2 000 documentée comme inatteignable (D5) |
| 5. Rétrocompatibilité v1 prouvée par les tests existants | **PASS** | `tests/unit/test_view_descriptors.py` et `test_view_actions.py` verts ; `test_v1_descriptor_remains_valid` ; `orbit.view-1.json` inchangé |
| 6. Spécification v2 écrite avec des exemples valides | **PASS** | `15-08-view-descriptor-v2-spec.md` ; 7/7 blocs JSON validés contre le schéma v2 |
| 7. `documentation/` intacte, aucun commit | **PASS** | `git status` ne liste aucune modification sous `documentation/` ; aucun commit/push/stash/checkout/reset |
| 8. Tous les tests passent, résultats exacts dans le rapport | **PASS** | 82 ciblés, lint vert, suite complète **1876 passed** |

## 6. Limites

- Le total de 2 000 points de graphique n'est pas atteignable avec 6 séries ×
  200 points : la borne est défensive et documentée.
- Le schéma ne peut pas typer le contenu d'un `binding` : `series[].points` lié
  doit être un tableau de nombres vérifié au rendu (15-09).
- La borne de 8 192 caractères du Markdown porte sur le texte résolu (catalogue
  i18n ou binding) : elle est appliquée au rendu (15-09), le schéma bornant déjà
  la clé et le chemin.
- Les deux schémas dupliquent leurs `$defs` de base ; toute correction commune
  doit être répétée et testée sur v1 et v2.
- `documentation/` n'est pas modifiée : les propositions H13/H14 de 15-01
  restent à trancher par le commanditaire.
- Le rendu UI et les types TypeScript ne sont pas touchés (périmètre 15-09).

## 7. Points à décider

1. Valider `Tabs.active` optionnel (D3) comme extension du contrat 15-01.
2. Valider `table_fallback` forcé à `true` (D2) plutôt que booléen libre.
3. Confirmer l'ajout de `partial` à l'état canonique v2 (D1) pour la reprise en 15-09.
4. Valider l'élargissement de `VIEW_DESCRIPTOR_FORMATS` du SDK (préparatoire au rendu 15-09).
