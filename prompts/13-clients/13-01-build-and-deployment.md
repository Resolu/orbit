# PROMPT 13-01 — Infrastructure de build et déploiement

| | |
|---|---|
| **Identifiant** | 13-01 |
| **Phase** | 13 — Clients optionnels et déploiement |
| **Ordre** | 56 / 57 |
| **Prérequis** | 01-01 VALIDATED · 04-01 VALIDATED · 04-08 VALIDATED · 12-01 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python **headless par défaut** (principe P4, technology/01 §1) : il s'installe et tourne sans aucune dépendance d'interface graphique. Le déploiement du Core et de ses artefacts (UI web, client desktop) doit respecter les invariants définis dans `documentation/technology/09-build-and-deployment.md`. Ce prompt implémente l'infrastructure de build et de déploiement pour le Core, l'UI web et prépare le terrain pour le client desktop (13-02).

## 2. Objectif

Établir une infrastructure de build reproductible et des processus de déploiement pour :
- Le Core Python (wheel pip)
- L'UI web (build Vite statique)
- La préparation du client desktop (assets embarqués)

Toutes les décisions de build doivent être **non invasives** (ne pas modifier `documentation/`) et **réversibles** (TOOL-001).

## 3. Prérequis à vérifier

- **01-01 VALIDATED** : structure du projet en place (`core/`, `ui/`, `plugins/`).
- **04-01 VALIDATED** : UI Host scaffoldé avec Vue 3 + TypeScript + Vite.
- **04-08 VALIDATED** : vertical slice fonctionnelle (Core + UI + plugins).
- **12-01 VALIDATED** : plugin complet d'exemple validant l'ensemble.
- `prompts/reports/decisions-journal.md` : **DEC-T04** (Core sert les fichiers statiques) doit être VALIDATED.
- L'outillage Rust doit être disponible pour la phase 13-02 (à vérifier, non bloquant pour ce prompt).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/technology/09-build-and-deployment.md` — **document principal** : principes headless, artefacts, invariants de build, déploiement frontend.
- `documentation/technology/10-technology-decisions.md` — DEC-T02 (API commune), DEC-T04 (Core sert les fichiers statiques).
- `documentation/technology/04-frontend.md` — configuration Vite, framework frontend.
- `documentation/architecture/15-configuration-and-storage.md` — §2.1 (fichier `config/orbit.toml`, host/port).
- `documentation/architecture/18-versioning-and-compatibility.md` — SemVer pour les artefacts.

## 5. Tâches à réaliser

### 5.1 Artefact Core Python (wheel)

1. **Structure du paquet** :
   - Vérifier que `core/` est structuré comme un paquet Python installable (setup.cfg/pyproject.toml).
   - Définir les dépendances minimalistes dans `pyproject.toml` (FastAPI, Uvicorn, pydantic, etc.).
   - Inclure les fichiers de données (`schemas/`, `migrations/`, `config/orbit.toml.default`) dans le wheel via `MANIFEST.in` ou `package-data`.

2. **Versionnage** :
   - Lire la version depuis `pyproject.toml` et l'exposer dans `orbit/__version__.py`.
   - Vérifier que la version suit SemVer 2.0.0 (DEC-P10).

3. **Build et publication** :
   - Script `build.py` ou commande `pip wheel` pour construire le wheel.
   - Documenter le processus de publication sur un registre PyPI (public ou privé).
   - Ne pas inclure de dépendances de development dans le wheel de production.

### 5.2 Artefact UI web (build statique)

1. **Configuration Vite** :
   - Vérifier que `ui/` est configuré avec Vite pour produire un build statique.
   - Configurer le `base` de Vite pour permettre le déploiement sous un chemin arbitraire.
   - Configurer les variables d'environnement pour pointer vers l'API du Core (`VITE_API_BASE_URL`).

2. **Build** :
   - Commande `npm run build` ou `vite build` produit un répertoire `dist/` statique.
   - Le répertoire `dist/` contient `index.html` + assets versionnés (hash dans les noms de fichiers).

3. **Intégration avec le Core** (DEC-T04) :
   - Le Core doit servir les fichiers statiques de `ui/dist/` via un endpoint dédié (ex: `/`).
   - Configurer les headers de cache pour les assets (long cache pour les fichiers hashés, pas de cache pour `index.html`).
   - Prévoir un mécanisme d'invalidation de cache (via version ou hash).
   - Le chemin de `ui/dist/` doit être configurable (défaut : `<orbit-home>/web/`).

4. **Lecture des tokens du design system** :
   - Le build lit `design-system/tokens/tokens.json` mais **ne le modifie jamais** (TOKEN-003, technology/09 §3).
   - Les tokens sont injectés dans le build CSS/JS via un plugin Vite.

### 5.3 Préparation pour le client desktop

1. **Assets embarqués** :
   - Préparer un script pour copier le build web (`ui/dist/`) dans un répertoire dédié pour le client desktop.
   - Le client desktop (13-02) embarquera ces assets dans son binaire.

2. **Versionnage indépendant** :
   - Le client desktop et le Core peuvent avoir des versions distinctes (SemVer, DEC-P10).
   - Le client doit être compatible tant que les API consommées respectent les plages de compatibilité (18).

### 5.4 Déploiement du frontend par le Core

1. **Endpoint de service des fichiers statiques** :
   - Route `/` (ou `/ui/`) pour servir `index.html`.
   - Routes pour les assets (`/assets/*` ou selon la configuration Vite).
   - Fallback vers `index.html` pour permettre le routage frontend (SPA).

2. **Mise à jour de l'UI web** :
   - La mise à jour consiste à remplacer le répertoire des fichiers statiques.
   - Le Core détecte les changements et recharge les fichiers (ou nécessite un redémarrage, à documenter).
   - Versionnement par hash de contenu pour l'invalidation de cache (tranché : DEC-T15).

3. **Sécurité** :
   - Configurer le Content Security Policy (CSP) pour le service des fichiers statiques (tranché : DEC-T15 — CSP restrictive, self uniquement).
   - Ne jamais servir de fichiers en dehors du répertoire dédié.

### 5.5 Scripts d'automatisation

1. **Script `build-all`** :
   - Construit le wheel Core (`build:core`).
   - Construit l'UI web (`build:ui`).
   - Prépare les assets pour le desktop (`build:desktop-prep`).

2. **Script de déploiement local** :
   - Installe le wheel Core dans un virtualenv.
   - Copie le build UI dans le répertoire servi.
   - Démarre le Core avec la configuration par défaut.

### 5.6 Documentation

1. **Documentation de build** :
   - Fichier `BUILD.md` ou section dans `CONTRIBUTING.md` :
     - Prérequis (Python, Node.js, Rust pour 13-02).
     - Commandes de build.
     - Déploiement local.
     - Publication des artefacts.

2. **Variables de configuration** :
   - Documenter toutes les options de build dans `config/orbit.toml` ou fichiers dédiés.

## 6. Contraintes techniques

- **Headless par défaut** : le Core ne dépend jamais d'un client desktop (principe P4, technology/09 §1).
- **Ne pas modifier `documentation/`** : toute correction nécessaire est signalée, jamais appliquée.
- **Pas d'outillage imposé** : pip/uv, npm/yarn/pnpm sont des détails d'implémentation, pas des décisions architecturales.
- **Build reproductible** : aucun chemin absolu, toutes les dépendances versionnées.
- **Sécurité** : CSP configuré, pas de service de fichiers arbitraires.

## 7. Fichiers et composants concernés

```text
build.py                          (script de build principal)
pyproject.toml                    (dépendances Core, version)
MANIFEST.in                       (fichiers inclus dans le wheel)
core/orbit/__version__.py         (version du Core)
ui/package.json                    (dépendances UI, scripts)
ui/vite.config.ts                  (configuration Vite)
ui/src/main.ts                     (configuration API base URL)
scripts/build-core.py             (build du wheel)
scripts/build-ui.py               (build de l'UI web)
scripts/deploy-local.sh           (déploiement local)
docs/BUILD.md                      (documentation de build)
config/orbit.toml.default          (configuration par défaut)
```

## 8. Tests attendus

- **Build Core** : `pip wheel` produit un wheel valide et installable.
- **Build UI** : `vite build` produit un répertoire `dist/` statique fonctionnel.
- **Intégration Core + UI** : le Core sert les fichiers statiques et l'UI web fonctionne.
- **Versionnage** : les versions sont lisibles et suivent SemVer.
- **Mise à jour UI** : remplacer `ui/dist/` redémarre ou recharge le Core avec la nouvelle UI.
- **Sécurité** : CSP configuré, pas d'accès à des fichiers hors du répertoire dédié.

## 9. Critères d'acceptation

1. Le Core peut être built comme un wheel pip et installé.
2. L'UI web peut être built comme un ensemble de fichiers statiques.
3. Le Core sert les fichiers statiques de l'UI web (DEC-T04).
4. Les versions du Core et de l'UI suivent SemVer 2.0.0.
5. Les assets pour le client desktop sont préparés et versionnés.
6. La documentation de build est complète et précise.
7. Aucun fichier de documentation modifié.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, processus de build documentés, tests exécutés et résultats, critères d'acceptation avec preuve, risques identifiés.

- **VALIDATED** : infrastructure de build et déploiement fonctionnelle, critères 1–7 vérifiés.
- **PARTIAL** : certaines parties fonctionnelles, restes listés.
- **BLOCKED** : dépendances manquantes (ex: DEC-T04 non VALIDATED).

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/technology/`, `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Les tokens du design system (`tokens.json`).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ce prompt **ne construit pas le client desktop** (c'est l'objet de 13-02) — il prépare uniquement l'infrastructure et les assets nécessaires.
- Le build du client desktop (Tauri) nécessite Rust — cette dépendance est optionnelle et documentée comme telle.
- Le déploiement en production (systemd, supervisord, etc.) est hors périmètre — ce prompt se concentre sur le build et le déploiement local.
- Le CSP doit être configuré de manière sécurisée mais pas trop restrictive pour permettre le développement local.
- La question TQ-08 (détails CSP) est tranchée (DEC-T15) — implémenter la spécification minimale (CSP self uniquement, ETag/cache standard) ; les valeurs exactes sont fixées en conception technique.
