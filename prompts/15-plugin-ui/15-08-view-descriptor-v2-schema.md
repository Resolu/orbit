# PROMPT 15-08 — `orbit.view/2` : schéma et validation Core

| | |
|---|---|
| **Identifiant** | 15-08 |
| **Phase** | 15 — Extensibilité de l'UI des plugins |
| **Ordre** | 65 / 68 |
| **Prérequis** | 15-07 VALIDATED · 03-06 VALIDATED · 04-07 VALIDATED |
| **Statut** | VALIDATED (2026-12-18, revue orchestrateur : 82 tests ciblés rejoués, lint vert, schéma v2 vérifié fermé et sur-ensemble de v1) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001). Le contenu déclaratif des vues de plugins est spécifié par `orbit.view/1` (prompt 03-06, `prompts/reports/view-descriptor-spec.md`) : treize types de nœuds fermés, validés côté Core contre un JSON Schema embarqué (`core/src/orbit/core/ui/schemas/orbit.view-1.json`) puis revalidés côté Host. La v1 est volontairement minimale ; elle ne couvre ni les graphiques, ni les formulaires éditables, ni la mise en page avancée nécessaires aux vues réelles (`next_step.md` §3.3–3.4).

La phase 15 a ajouté le mode web (iframe), mais le mode déclaratif doit aussi progresser : c'est le chemin recommandé pour les vues simples, conforme au design system, sans exécution de code plugin dans le Host. Ce prompt spécifie et implémente **`orbit.view/2`** côté Core (schéma et validation). Le rendu UI est fait en 15-09.

## 2. Objectif

Étendre le format déclaratif en `orbit.view/2` avec un ensemble borné de nouveaux nœuds utiles (graphiques, indicateur, onglets, colonnes, markdown sûr, formulaire éditable), en conservant les principes de la v1 : format fermé, aucune expression, aucun HTML/CSS/JS brut, données bornées, double validation. La v1 reste supportée.

## 3. Prérequis à vérifier

- 15-07 VALIDATED : publication Core des descriptifs (révisions) et SDK.
- 03-06 VALIDATED : `view-descriptor-spec.md`.
- 04-07 VALIDATED : registre de descriptifs et rendu v1.
- `prompts/reports/15-01-plugin-web-ui-spec.md` VALIDATED : décisions sur les nœuds v2 (section 5.6).
- Dépôt propre (hors `next_step.md`).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `prompts/reports/view-descriptor-spec.md` §1–3, §5 (principes v1).
- `prompts/reports/15-01-plugin-web-ui-spec.md` § nœuds déclaratifs v2.
- `documentation/ui/15-plugin-ui-integration.md` §6–7.
- `documentation/design-system/components/` : `cards.md` (Metric Card), `tables.md`, `forms.md`, `navigation.md`, `feedback.md` ; `tokens/` pour les couleurs sémantiques.
- `documentation/design-system/accessibility/` (V-01..V-37).
- `next_step.md` §3.3–3.4 (lecture seule).
- Code : `core/src/orbit/core/ui/descriptors.py`, `core/src/orbit/core/ui/schemas/orbit.view-1.json`, `ui/src/types/view-descriptor.ts`, `ui/src/services/view-descriptor-validation.ts`.

## 5. Tâches à réaliser

### 5.1 Format et version

1. Créer `orbit.view/2` : nouveau schéma `core/src/orbit/core/ui/schemas/orbit.view-2.json`, `$id` versionné, en repartant du schéma v1 (mêmes règles de fermeture, mêmes `$defs` de base) et en ajoutant les nœuds ci-dessous.
2. `ViewDescriptorRegistry` accepte **v1 et v2** : sélection du validateur selon `format`, même validation sémantique (ids uniques, actions/nœuds référencés, vue enregistrée), mêmes révisions. Un format inconnu reste refusé avec un message listant les formats supportés.
3. `VIEW_DESCRIPTOR_FORMAT` devient un ensemble/`Final` documenté (`SUPPORTED_VIEW_FORMATS`) sans casser les imports existants.

### 5.2 Nouveaux nœuds (ensemble fermé, borné)

Pour chaque nœud : `additionalProperties: false`, `id` unique, `when` optionnel, `a11y` optionnel quand pertinent, variantes en enum.

4. `Chart` (contrat §10.2 de la spec) : `variant` ∈ `line` | `bar` | `sparkline` ; `series` (1–6) `{ label: localizedText, unit?: string, points: valueSource[] | binding, state?: stateEnum }` (200 points max par série, 2 000 au total) ; `x_labels?: textSource[]` ; `threshold?: number` ; `a11y: { name_key, description_key?, table_fallback: boolean }` (alternative tabulaire obligatoire, A11Y-003 : jamais la couleur seule). Pas d'expression, pas d'axe calculé côté plugin.
5. `Metric Card` (contrat §10.2) : `label`, `value: valueSource`, `unit?: string`, `delta?: { value: valueSource, direction: enum ("up","down","flat") }`, `sparkline?: valueSource[]` (tableau de nombres), `status?: stateEnum`, `a11y.name_key` requis.
6. `Tabs` : `items` (2–8) `{ id, label: localizedText, children: [node] (1–16) }` ; un seul onglet actif ; rôles ARIA `tablist`/`tab`/`tabpanel`.
7. `Columns` : `columns` entier 1–4 ; `children` (1–8 nœuds, cohérent avec le nombre de colonnes).
8. `Markdown` : `text: textSource` borné (≤ 8192 caractères), sous-ensemble documenté (titres, paragraphes, listes, emphase, code inline, liens internes seulement validés type CUI-1317), rendu en texte structuré ; **aucun HTML brut**.
9. `Form Layout` éditable (extension du nœud v1) : `editable: true` (défaut faux = lecture seule inchangée) ; `fields` (1–24) `{ key, label, control: enum ("text","textarea","select","checkbox","toggle","number"), value: valueSource, required?: boolean, help?: localizedText, error_key?: i18nKey, options? (1–50 { value: string, label: localizedText }), rows? (2–12) }` ; `submit: { action: identifier, confirm?: confirm }`. La soumission envoie les valeurs au handler de vue (15-06) ; aucune écriture directe à la configuration depuis le descriptif.
10. Évaluer l'ajout d'un état canonique `partial` (ou `unknown`) à `stateEnum` pour lever l'ambiguïté relevée par `next_step.md` §4 ; le documenter dans la spec v2 (ajouté ou refusé avec raison).
11. Mettre à jour `node` (`oneOf`) et vérifier que la profondeur et les tailles globales restent bornées (limites v1 ; plafond de nœuds total, ex. 500, profondeur 12, vérifiés par le Core en plus du schéma).

### 5.3 Validation sémantique

12. Étendre `_check_references` : actions de formulaire, ids de tabs uniques, `name` de champs uniques par formulaire, `refresh`/`subscriptions` couvrant les nouveaux nœuds (parcours récursif de `children`, `tabs[].children`).
13. Vérifier que les `valueSource`/`binding` restent inchangés (mêmes sources `state`/`payload`, mêmes chemins bornés).
14. Limites anti-DoS : taille sérialisée du descriptif (déjà 15-07), profondeur d'arbre (ex. 12), nombre de nœuds (ex. 500), taille des tableaux de séries (ex. 200 points × 8 séries).

### 5.4 Documentation interne

15. Mettre à jour `prompts/reports/view-descriptor-spec.md` ? **Non** : c'est un livrable historique validé de la chaîne précédente, le modifier réécrirait un rapport. À la place, produire `prompts/reports/15-08-view-descriptor-v2-spec.md` : tableau des nouveaux nœuds, champs, limites, exemples JSON valides, règles sémantiques, versionnage. Les propositions de correction documentaire sont déjà en section H (15-01) ; en ajouter si une divergence nouvelle apparaît.

## 6. Contraintes techniques

- Le format reste fermé : aucun champ libre, aucune expression, aucun HTML/CSS/JS.
- Aucune donnée ne doit permettre de contourner la validation du Host (double validation).
- Rétrocompatibilité v1 totale (tests v1 verts).
- Les nœuds doivent mapper sur des composants du design system existants ou proposés en H (pas d'invention graphique hors DS).
- `documentation/` intouchable (DEC-J05).
- Code typé, testé, sans sur-ingénierie.

## 7. Fichiers et composants concernés

- Core : `ui/schemas/orbit.view-2.json`, `ui/descriptors.py`, éventuellement `ui/version.py`.
- Spécification : `prompts/reports/15-08-view-descriptor-v2-spec.md`.
- Tests : `tests/unit/test_view_descriptors.py` (ou fichier dédié `test_view_descriptor_v2.py`), fixtures de descriptifs v1/v2.
- Ne pas toucher au rendu UI (15-09).

## 8. Tests attendus

Tests réels, exécutés :
- **Schéma** : un descriptif v2 valide par nouveau nœud (au moins un exemple complet) ; refus pour champ inconnu, variante inconnue, tableau hors bornes, `name` dupliqué, `a11y` manquant quand requis, HTML brut dans Markdown (si le champ accepte une chaîne, le rendu est sûr mais la validation doit documenter le sous-ensemble).
- **Compatibilité** : tous les descriptifs v1 existants restent valides.
- **Sémantique** : action de formulaire inconnue, tab id dupliqué, `refresh` vers un nœud dans un tab, `subscriptions` vers un contrôle.
- **Anti-DoS** : profondeur, nombre de nœuds, séries trop longues → refus.
- **Registre** : publication v2 via `publish_from_plugin` et via `PUT` ; GET idempotent.
- `scripts/run-tests.sh lint` vert ; suite complète à la fin.

## 9. Critères d'acceptation

1. `orbit.view/2` est défini par un schéma embarqué et versionné, avec les 10 nouveaux nœuds (ou l'ensemble exact retenu en 15-01) et leurs bornes.
2. Le registre accepte v1 et v2 et refuse les formats inconnus.
3. Les contrôles sémantiques couvrent les nouveaux nœuds.
4. Les limites anti-DoS sont appliquées et testées.
5. La rétrocompatibilité v1 est prouvée par les tests existants.
6. La spécification v2 est écrite avec des exemples valides.
7. `documentation/` est intacte ; aucun commit.
8. Tous les tests passent (résultats exacts dans le rapport).

## 10. Validation humaine

L'agent produit `prompts/reports/15-08-view-descriptor-v2-schema-report.md` (statut proposé, résumé, fichiers, décisions, tests exacts, AC PASS/FAIL/PARTIAL avec preuve, risques). L'orchestrateur relit le schéma et rejoue les tests v1/v2 avant validation. L'agent s'arrête : aucun prompt ultérieur sans validation.

## 11. Ne pas modifier

- `documentation/` (divergences → section H).
- `next_step.md`.
- `prompts/README.md`, prompts validés, `prompts/reports/decisions-journal.md`, `prompts/reports/view-descriptor-spec.md`.
- Le rendu UI et les types TypeScript (15-09).
- Aucun commit, push, stash, checkout ou reset.

## 12. Livrables et points de vigilance

Livrables : schéma v2, registre multi-format, validation sémantique, limites, spécification v2, tests, rapport.

Pièges :
- Ne pas casser les imports existants de `VIEW_DESCRIPTOR_FORMAT` (garder une constante compatible et ajouter l'ensemble).
- Un nœud récursif mal borné peut faire exploser la validation : profondeur + nombre total.
- Les bindings de séries doivent rester des tableaux de nombres : valider au rendu aussi (15-09).
- Markdown : le rendu sûr appartient à 15-09, mais le schéma doit déjà interdire une structure qui rendrait l'échappement impossible.
- Ne pas dupliquer les définitions de base entre v1 et v2 sans stratégie de maintenance claire (les deux fichiers restent autonomes, mais documenter les limites).
