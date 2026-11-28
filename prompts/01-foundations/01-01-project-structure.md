# PROMPT 01-01 — Structure du projet et environnement de développement

| | |
|---|---|
| **Identifiant** | 01-01 |
| **Phase** | 01 — Fondations |
| **Ordre** | 4 / 51 |
| **Prérequis** | 00-03 VALIDATED · décisions de `prompts/reports/decisions-journal.md` disponibles |
| **Statut** | À faire |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins : il fournit les mécanismes (cycle de vie, permissions, stockage, événements, API HTTP, MCP, outils, supervision, UI) et n'implémente aucune logique métier (ARCH-001, DEC-V06). Le dépôt ne contient aujourd'hui que la documentation (`documentation/`) et la feuille de route (`prompts/`) ; aucun code n'existe. Les décisions techniques ont été tranchées dans `prompts/reports/decisions-journal.md` (prompt 00-02) et le cadre transverse (structure de dépôt, outillage, conventions de tests, définition de « terminé ») est figé dans `prompts/reports/development-conventions.md` (prompt 00-03) : ce prompt les applique, il ne les réinvente pas.

## 2. Objectif

Initialiser le dépôt git et mettre en place l'arborescence applicative cible, le packaging Python et l'outillage qualité (tests, lint, typage, couverture), sans écrire de composant applicatif. À l'issue de cette étape, un contributeur peut cloner le dépôt et lancer la commande unique de vérification avec succès.

## 3. Prérequis à vérifier

- `prompts/reports/decisions-journal.md` existe et le prompt 00-02 est VALIDATED ; la décision **OQ-01** (version minimale de Python — recommandation 3.12) porte un statut explicite. Si elle reste RESTE-OPEN, la trancher en préambule avec le commanditaire avant de commencer.
- `prompts/reports/development-conventions.md` existe et le prompt 00-03 est VALIDATED ; il fixe le gestionnaire de paquets, l'outillage qualité, la structure des tests et la commande unique.
- Le dépôt ne contient aucun code applicatif (le vérifier et le noter dans le compte rendu).

Si un prérequis manque : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

- `prompts/README.md` — §2 (règles transverses), §3 (gabarit), §4 (phase 01).
- `prompts/reports/decisions-journal.md` — OQ-01 (version Python), gestionnaire de paquets, outillage.
- `prompts/reports/development-conventions.md` — structure de dépôt cible, outillage, conventions, définition de « terminé ».
- `documentation/architecture/README.md` — §5 (règles d'or ARCH-*).
- `documentation/architecture/02-global-architecture.md` — §3 (arborescence disque `<orbit-home>`, variables d'environnement), §5 (choix technologiques : DEC-P02, DEC-P05, DEC-P06).
- `documentation/architecture/19-open-questions.md` — OQ-01 (version Python : options 3.11/3.12/3.13, recommandation 3.12).

## 5. Tâches à réaliser

1. **Initialiser le dépôt git** : `git init` à la racine (le dépôt n'en est pas encore un), `.gitignore` adapté à Python (environnements virtuels, caches, `data/`, `logs/`, artifacts de build), premier état versionné localement — sans commit automatique (règle transverse §7 de la feuille de route).
2. **Créer l'arborescence applicative cible**, distincte de la documentation :
   - `core/` — paquet Python du Core (futur `orbit.core`) ;
   - `sdk/` — paquet Python du SDK public (futur `orbit.sdk`), paquet **distinct** du Core (ARCH-002 : le SDK est le seul contrat exposé aux plugins) ;
   - `ui/` — répertoire séparé de l'UI Host, vide à ce stade (framework tranché : Vue 3 + TypeScript + Vite, OQ-02 / `DEC-T01` ; hors périmètre de la phase 01) ;
   - `tests/` — structure unit / intégration / e2e conforme à `development-conventions.md` ;
   - `examples/` — exemples et plugins de démonstration futurs (vide).
   La correspondance exacte entre ces répertoires et les noms de paquets importables (ex. `orbit.core`) est fixée par `development-conventions.md` ; en cas de silence, la proposer dans le compte rendu et la faire valider.
3. **Créer le `pyproject.toml`** : métadonnées, version initiale (SemVer 2.0.0, DEC-P10), exigence de version Python selon la décision OQ-01 (défaut : `>=3.12`), gestionnaire de paquets selon `development-conventions.md` (défaut : uv, repli pip), dépendances déclarées mais minimales à ce stade (aucune dépendance applicative n'est encore nécessaire).
4. **Mettre en place l'outillage qualité** (valeurs par défaut ajustables par `development-conventions.md`) :
   - `pytest` + `pytest-asyncio` (le Core est asyncio, DEC-P02) ;
   - `ruff` (lint + format) ;
   - `mypy` en mode **strict sur les contrats publics** des paquets `core/` et `sdk/` (interfaces, modèles) ; tolérance progressive acceptable en interne mais jamais sur les contrats publics ;
   - couverture minimale mesurée via `pytest-cov` (seuil fixé par `development-conventions.md` ; défaut proposé : 85 %).
5. **Définir les conventions de tests et la commande unique** : séparation `tests/unit` / `tests/integration` / `tests/e2e`, nommage, marqueurs pytest (`unit`, `integration`, `e2e`), et une commande unique (ex. `make check` ou équivalent) exécutant lint, typage et tests.
6. **Écrire un README de développement minimal** à la racine : prérequis, installation de l'environnement, commande unique de vérification, pointeurs vers `prompts/README.md` et `prompts/reports/development-conventions.md`.
7. **Poser les variables d'environnement `ORBIT_HOME` et `ORBIT_PLUGINS_DIR`** : les documenter dans le README (rôles, valeurs par défaut `~/.orbit` et `<orbit-home>/plugins/`, cf. arch. 02 §3) et définir les constantes partagées correspondantes dans `core/` (aucune logique de résolution ici : la résolution effective — lecture de l'env, défauts, cas Windows — est réalisée par le prompt 01-02).
8. **Vérifier** : la commande unique passe sur le squelette (suites de tests vides ou smoke test), ruff et mypy sont verts.

Ne créer **aucun** composant applicatif au-delà de la structure et de la configuration d'outillage (pas de bootstrap, pas de bus, pas de configuration runtime : prompts 01-02 à 01-06).

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** (architecture, ui, design-system) : toute correction nécessaire est signalée dans le compte rendu, jamais appliquée.
- **Modifications imprévues** : si l'étape nécessitait de modifier un composant d'une phase précédente (ici, la feuille de route ou les documents de phase 00), expliquer pourquoi, identifier les conséquences, proposer la correction, et demander une validation humaine si une décision VALIDATED est remise en cause.
- **Git** : vérifier l'état du dépôt avant toute modification ; **aucun commit ni push automatique** ; les commits sont réalisés après validation humaine.
- Respecter `prompts/reports/development-conventions.md` (outillage, conventions de tests, définition de « terminé ») ; en cas de divergence avec ce prompt, le conventions font foi et la divergence est signalée.
- Aucune décision PROPOSED/OPEN des documentations n'est implémentée sans statut explicite dans `prompts/reports/decisions-journal.md` (ARCH-008).
- Le SDK (`sdk/`) et le Core (`core/`) sont des paquets distincts : aucune importation de modules internes du Core par le SDK (préfiguration d'ARCH-002).

## 7. Fichiers et composants concernés

```text
.gitignore
README.md                       (développement, minimal)
pyproject.toml
core/                           (squelette de paquet, sans logique)
sdk/                            (squelette de paquet, sans logique)
ui/                             (répertoire vide, réservé phase 04)
tests/unit/  tests/integration/  tests/e2e/
examples/
prompts/01-foundations/01-01-project-structure.md   (ce fichier, non modifié)
```

Aucun fichier hors de cette liste (hors fichiers générés par les outils : lockfile, caches exclus via `.gitignore`).

## 8. Tests attendus

Sans composant applicatif, les tests vérifient l'outillage lui-même :

- **Smoke test** (`tests/unit`) : une suite minimale verte prouvant que pytest, pytest-asyncio et la couverture fonctionnent.
- **Cas d'échec à vérifier** : une violation volontaire de règle ruff est bien détectée ; une erreur de typage dans un contrat public est bien détectée par mypy strict (test manuel, non conservé) ; le seuil de couverture fait échouer la commande unique si non atteint.
- La commande unique échoue proprement (exit ≠ 0, message clair) si l'un des outils échoue.

## 9. Critères d'acceptation

1. Le dépôt est un dépôt git initialisé, avec `.gitignore` couvrant artifacts Python et répertoires runtime (`data/`, `logs/`).
2. L'arborescence `core/`, `sdk/`, `ui/`, `tests/`, `examples/` existe, `core/` et `sdk/` étant des paquets Python distincts installables.
3. `pyproject.toml` fixe la version Python selon la décision OQ-01 du journal et le gestionnaire de paquets selon `development-conventions.md`.
4. `pytest`, `ruff`, `mypy` et la couverture sont configurés et la commande unique de vérification passe intégralement.
5. `ORBIT_HOME` et `ORBIT_PLUGINS_DIR` sont documentées (rôles, défauts) et leurs constantes définies dans `core/`.
6. Le README de développement permet d'installer l'environnement et de lancer la vérification sans autre source d'information.
7. Aucun composant applicatif (bootstrap, bus, config, logs, stockage) n'a été créé.
8. Aucune documentation de référence n'a été modifiée ; aucun commit ni push n'a été effectué.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés/supprimés, composants concernés, résultats de la commande unique (lint, typage, tests, couverture), critères d'acceptation validés avec preuve, risques identifiés, décisions nécessitant une intervention humaine (le cas échéant : choix de nommage des paquets si `development-conventions.md` est muet).

- **VALIDATED** : tous les critères ci-dessus sont remplis et vérifiables.
- **PARTIAL** : travail partiel avec restes identifiés et listés.
- **BLOCKED** : prérequis manquant (journal ou conventions indisponibles) empêchant de continuer.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- `prompts/README.md` et tout autre fichier de `prompts/` que le présent fichier.
- Tout composant applicatif hors structure et outillage (les prompts 01-02 à 01-06 en ont la charge).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas pré-installer des dépendances « pour plus tard » (FastAPI, pydantic, watchdog…) : chaque dépendance arrive avec le prompt qui l'utilise et la décision correspondante.
- La version Python retenue conditionne tout (typage, `tomllib`, asyncio) : si OQ-01 reste ouverte, ne pas démarrer — BLOCKED plutôt qu'un choix silencieux.
- `ui/` est séparé et vide : ne pas y mettre de squelette Python ni de configuration frontend (décision OQ-02 tranchée — `DEC-T01`, Vue 3 + TS + Vite — hors périmètre de la phase 01).
- mypy strict s'applique aux contrats publics seulement ; ne pas sacrifier la lisibilité à un strict absolu sur le code interne non encore écrit.
