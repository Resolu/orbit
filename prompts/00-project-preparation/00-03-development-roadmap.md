# PROMPT 00-03 — Feuille de route consolidée et revue de la chaîne de prompts

| | |
|---|---|
| **Identifiant** | 00-03 |
| **Phase** | 00 — Préparation du projet |
| **Ordre** | 3 / 51 |
| **Prérequis** | 00-01 VALIDATED · 00-02 VALIDATED |
| **Statut** | En cours |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins. La chaîne de développement est organisée en phases documentées dans `prompts/README.md`, chaque phase étant découpée en prompts autonomes (`prompts/NN-…/NN-MM-….md`) exécutés un par un avec validation humaine. Les décisions techniques ont été tranchées dans `prompts/reports/decisions-journal.md` (prompt 00-02) et l'audit croisé est dans `prompts/reports/00-01-audit-report.md` (prompt 00-01).

## 2. Objectif

Consolider la feuille de route : vérifier que la chaîne de prompts est **cohérente avec l'audit et les décisions tranchées**, corriger les prompts concernés, et figer le cadre technique transverse (cadrage de dépôt, stratégie de tests, définition de « terminé ») que les prompts d'implémentation appliqueront.

## 3. Prérequis à vérifier

- `prompts/reports/00-01-audit-report.md` et `prompts/reports/decisions-journal.md` existent, leurs prompts sont VALIDATED.
- Le répertoire `prompts/` contient les prompts des phases 00 à 12 conformes au gabarit de `prompts/README.md` §3.

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `prompts/README.md` (feuille de route, dépendances, vertical slice, suivi).
- `prompts/reports/00-01-audit-report.md` et `prompts/reports/decisions-journal.md`.
- `documentation/architecture/README.md` §4 (journal des décisions) — pour vérifier qu'aucun prompt ne contredit une décision VALIDATED.
- Les fichiers de prompts des phases 01 à 12 (revue rapide de cohérence, pas une relecture exhaustive ligne à ligne).

## 5. Tâches à réaliser

1. **Répercuter les décisions tranchées** : parcourir `decisions-journal.md` et mettre à jour les prompts concernés — par exemple : la version de Python choisie (OQ-01) doit apparaître dans 01-01 ; le framework frontend (OQ-02 — déjà tranchée : Vue 3 + TypeScript + Vite, `DEC-T01` de `documentation/technology/`) dans 04-01 ; le mécanisme de rendu des pages plugins dans 04-07 ; le périmètre des outils natifs (OQ-09) dans 06-02 ; la politique d'authentification (OQ-05) dans 07-02 et 08-01. Ne jamais contredire une décision VALIDATED.
2. **Intégrer les constats de l'audit** : pour chaque incohérence bloquante ou décision manquante de l'audit, vérifier qu'un prompt de la chaîne la traite (le plus souvent via 00-02 ou le prompt de la phase concernée). Si un constat n'est traité nulle part : ajouter les tâches correspondantes au prompt de la phase pertinente, ou proposer un prompt supplémentaire (création autorisée dans `prompts/`, avec mise à jour du README : tableau de suivi, graphe de dépendances).
3. **Vérifier les prérequis croisés** : pour chaque prompt de la chaîne, s'assurer que sa liste de prérequis est complète et sans cycle ; corriger le graphe de dépendances du README si nécessaire.
4. **Figer le cadre technique transverse** : rédiger dans `prompts/reports/development-conventions.md` les conventions que tous les prompts d'implémentation appliqueront : structure de dépôt cible (monorepo : `core/`, `sdk/`, `plugins/`, `ui/` — à ajuster selon les décisions), gestionnaire de paquets et versions, outillage qualité (lint, typage, formatage), structure des tests (unitaires / intégration / E2E) et commande unique de tests, conventions de nommage et de commits, définition de « terminé » (code + tests + doc des interfaces publiques + compte rendu).
5. **Référencer le cadre** : ajouter au README (section « Règles transverses ») un pointeur vers `prompts/reports/development-conventions.md`, et vérifier que chaque prompt d'implémentation y renvoie ou reste compatible.
6. **Mettre à jour le tableau de suivi** de `prompts/README.md` §7 : 00-01 et 00-02 VALIDATED, 00-03 passe à En cours puis VALIDATED après revue.

## 6. Contraintes techniques

- Seuls les fichiers de `prompts/` peuvent être créés ou modifiés (prompts, README, `prompts/reports/*`).
- Ne pas modifier les documentations de référence, même pour « harmoniser » un prompt avec une règle : si un prompt contredit la documentation, c'est le prompt qui change.
- Ne pas réécrire les prompts inutilement : modifications minimales et ciblées, avec un résumé des changements dans le compte rendu.
- Ne pas préciser d'implémentation dans les conventions au-delà de ce qui est décidé : les choix non tranchés restent des points de vigilance.

## 7. Fichiers et composants concernés

- Créé : `prompts/reports/development-conventions.md`.
- Modifiés : les fichiers de prompts concernés par les décisions/constats, `prompts/README.md`.

## 8. Tests attendus

Sans objet. Vérification de cohérence à la place : pour chaque décision VALIDATED du journal, au moins un prompt la référence ; pour chaque constat bloquant de l'audit, au moins un prompt traite sa résolution ; le graphe de dépendances du README est cohérent avec les prérequis réels des prompts.

## 9. Critères d'acceptation

1. Toutes les décisions du journal sont répercutées dans les prompts concernés (ou explicitement marquées à trancher en amont d'un prompt identifié).
2. Aucun constat bloquant de l'audit n'est orphelin (traité par aucun prompt).
3. `prompts/reports/development-conventions.md` existe et couvre : structure de dépôt, outillage, tests, conventions, définition de « terminé ».
4. Le README est à jour (prérequis, graphe, tableau de suivi).
5. Aucune documentation de référence n'a été modifiée ; aucun code n'a été écrit.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, liste des prompts modifiés avec motif, liste des décisions répercutées, liste des constats traités, chemin du cadre technique, chemins de tous les fichiers créés/modifiés.

- **VALIDATED** : feuille de route cohérente avec l'audit et les décisions ; cadre technique figé.
- **PARTIAL** : ajustements restants listés.
- **BLOCKED** : une décision manquante bloque la définition d'une phase entière.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.** La phase 00 est terminée lorsque 00-01, 00-02 et 00-03 sont VALIDATED : la phase 01 peut alors commencer.

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- Tout fichier hors `prompts/`.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas glisser vers de la pré-implémentation : le cadre technique décrit des conventions, pas du code.
- Si les décisions tranchées en 00-02 remettent en cause la structure des phases (ex. choix frontend incompatible avec le découpage UI), adapter les prompts de la phase concernée dans ce prompt — c'est son rôle — plutôt que de laisser une incohérence pour plus tard.
- Vérifier aussi que la vertical slice (README §6) reste cohérente avec les décisions (ex. mécanisme de rendu des pages plugins).
