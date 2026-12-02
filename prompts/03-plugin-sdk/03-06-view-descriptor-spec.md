# PROMPT 03-06 — Spécification du descriptif déclaratif des vues de plugins

| | |
|---|---|
| **Identifiant** | 03-06 |
| **Phase** | 03 — Plugin SDK (conception de contrat, peu de code) |
| **Ordre** | 19 / 53 — intercalé après 03-02, **avant la phase 04** |
| **Prérequis** | 03-02 VALIDATED · décisions DEC-T10 (mécanisme de rendu) et DEC-J02 (isolation Shadow DOM) enregistrées dans `prompts/reports/decisions-journal.md` |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique (ARCH-001). Le rendu des pages de plugins dans l'UI Host est tranché (**DEC-T10**, VALIDATED) : le plugin décrit ses vues par un **descriptif déclaratif JSON servi via l'API**, rendu par l'application Vue Host avec les composants du catalogue du design system, en isolation CSS (**Shadow DOM** — DEC-J02) ; aucun HTML/CSS/JS arbitraire du plugin n'est exécuté dans le Host. Le descriptif est le prolongement côté rendu du contrat `orbit.ui` (SDK, 03-02) et de la navigation déclarative (`ui/15-plugin-ui-integration.md`, CUI-1501..1508). Le design system est framework-agnostique : le descriptif référence des composants **par leur nom de catalogue** et des tokens **par leur nom sémantique**, jamais des valeurs.

## 2. Objectif

Spécifier le **descriptif déclaratif des vues de plugins** (schéma versionné, liste des composants/nœuds autorisés, props sérialisables, mécanisme de liaison de données et d'événements, validation, isolation Shadow DOM) de sorte que les prompts 04-07 (rendu dans le Host) et 03-02 (côté SDK) soient implémentables sans ambiguïté. Livrable : document de conception, ensuite proposé pour intégration aux documentations de référence (jamais appliqué directement).

## 3. Prérequis à vérifier

- 03-02 VALIDATED (UiBridge et `ctx.ui` côté Core existent).
- `prompts/reports/decisions-journal.md` contient DEC-T10 et DEC-J02.
- `design-system/plugins/component-api.md` et `documentation/architecture/07 §3.10` sont accessibles.

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/technology/10-technology-decisions.md` — DEC-T10 (mécanisme, alternatives écartées) et `11-open-questions.md` §TQ-09.
- `design-system/plugins/component-api.md` — contrat `orbit.ui` (§1), notify/search (§2), exemple §3 (à réconcilier avec le rendu déclaratif).
- `design-system/plugins/isolation.md` — PLUGIN-ISO-001..008 (Shadow DOM, variables, z-index via API).
- `design-system/components/` — catalogue (les composants référençables par le descriptif) et `components/README.md` (matrice d'états, COMP-USE-*).
- `documentation/ui/15-plugin-ui-integration.md` — enregistrement des vues, champs du contrat, Error Boundary, écrans de remplacement.
- `documentation/architecture/07-plugin-sdk.md` §3.10 — `ctx.ui` (côté SDK).
- `documentation/ui/19-open-questions.md` §3 (UI-EVOL-02 : notify.request, search.register — déjà reportés).
- `prompts/reports/decisions-journal.md` — DEC-T10, DEC-J02.

## 5. Tâches à réaliser

1. **Schéma versionné du descriptif** (`orbit.view/1`) : arbre de nœuds JSON — chaque nœud = composant du catalogue (nom de composant + variante), props sérialisables uniquement, enfants, états ; `additionalProperties: false` sur tous les niveaux ; versionnage du format dans l'esprit de arch. 18 (cassant = nouveau `@major`).
2. **Liste des composants autorisés** : mapping entre le catalogue du design system (04-02) et les nœuds du descriptif — commencer par un sous-ensemble fermé pour la v1 (typographie, texte, badges, status, table/liste simple, key-value, boutons + actions, formulaires lecture, timeline simple, états EMPTY/ERR/SKEL) ; tout composant hors liste = rejet à la validation.
3. **Liaison de données** : source de vérité = état servi par le plugin (via l'API, rechargé par événement) ; syntaxe de binding déclaratif (chemins vers les données du descriptif ou de la payload), mise à jour par événements (`ctx.ui` publie les changements — extension de 03-02), rafraîchissement ciblé (CUI-207 : jamais de re-render global).
4. **Événements et actions** : modèle d'invocation plugin (un bouton/action du descriptif → appel `ctx.ui` → handler plugin, corrélation `invocation_id`), intégration `dialogs.confirm` (PLUGIN-API-006), notifications et navigation via `orbit.ui` uniquement (PLUGIN-API-001/002 : API en lecture seule).
5. **Isolation et sécurité** : rendu dans un Shadow DOM (DEC-J02), variables `--orbit-*` en lecture seule (PLUGIN-ISO-002), superpositions via API (PLUGIN-ISO-005), contenu du descriptif traité comme donnée (échappement, pas d'URL non validée — SEC-006), Error Boundary (CUI-1508), validation du descriptif **côté Core** à l'enregistrement ET côté Host au rendu.
6. **Cycle de vie** : publication du descriptif (service via l'API `/api/plugins/<id>/ui/...`), invalidation au retrait du plugin (CUI-504/CUI-1505), écrans de remplacement, hot-reload (DEC-V26 : rechargement complet).
7. **Concilier avec l'exemple impératif** de `component-api.md` §3 : proposer la correction (le descriptif déclaratif remplace le builder JS) dans les propositions documentaires.
8. **Livrable** : `prompts/reports/view-descriptor-spec.md` (schéma + exemples complets dont la page hello-world de 03-03) + propositions de corrections documentaires ajoutées à `prompts/reports/documentation-corrections.md` (citations DEC-T10/03-06 dans `ui/15` et `architecture/07 §3.10` ; réconciliation component-api.md §3).

## 6. Contraintes techniques

- Aucune modification des documentations ; propositions uniquement.
- Aucun HTML/CSS/JS arbitraire du plugin dans le Host (DEC-T10) — le descriptif est **donnée**, jamais code.
- Framework-agnosticisme : aucun concept Vue dans le format (le Host l'interprète).
- A11y : le descriptif doit porter les attributs nécessaires (nom accessible, aria-live des zones dynamiques — A11Y-009/010) ; les composants du Host les implémentent, le descriptif les référence.
- I18N-001 : chaînes du descriptif = clés de ressources externalisées, pas de texte en dur (s'articule avec le catalogue de ressources du SDK, 03-01).

## 7. Fichiers et composants concernés

- Créé : `prompts/reports/view-descriptor-spec.md`.
- Modifié : `prompts/reports/documentation-corrections.md` (propositions ajoutées).
- En aval (non modifiés par ce prompt) : 03-02 (publication du descriptif), 04-07 (rendu Host), 03-03 (exemple hello-world utilise le descriptif).

## 8. Tests attendus

Sans objet (conception) — sauf si un validateur de descriptif est déjà écrit côté Core (03-02) : dans ce cas, tests de validation du schéma (descriptif valide, composant inconnu, props manquantes, binding invalide, contenu dangereux).

## 9. Critères d'acceptation

1. Le schéma `orbit.view/1` est spécifié avec exemples complets, dont la page hello-world.
2. La liste des composants v1 est fermée et alignée sur le catalogue 04-02.
3. Bindings, actions et rafraîchissement sont spécifiés (ciblés, jamais globaux — CUI-207).
4. L'isolation Shadow DOM et les règles de sécurité sont traitées (PLUGIN-ISO-*, SEC-006).
5. Les propositions documentaires sont enregistrées ; rien d'appliqué aux documentations.

## 10. Validation humaine

Le compte rendu présente : statut proposé, résumé du format, composants v1 retenus, alternatives écartées, impacts sur 03-02/04-07/03-03, propositions documentaires.

- **VALIDATED** : spécification complète, exploitable par 04-07 sans ambiguïté.
- **PARTIAL / BLOCKED** : restes ou blocages listés.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- Les composants du Core/SDK déjà validés (03-02) — extensions uniquement, rétrocompatibles (SemVer, DEC-P10).

## 12. Livrables et points de vigilance

- Livrables : `prompts/reports/view-descriptor-spec.md`, propositions ajoutées à `documentation-corrections.md`.
- Vigilance : ne pas réintroduire du code exécutable par la fenêtre des bindings (tout binding est un chemin de données, jamais une expression évaluée) ; garder le descriptif petit pour la v1 — l'extensibilité passe par de nouvelles versions de composants, pas par des échappatoires.
