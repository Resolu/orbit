# PROMPT 01-02 — Bootstrap du Core et serveur HTTP minimal

| | |
|---|---|
| **Identifiant** | 01-02 |
| **Phase** | 01 — Fondations |
| **Ordre** | 5 / 51 |
| **Prérequis** | 00-03 VALIDATED · 01-01 VALIDATED · décisions de `prompts/reports/decisions-journal.md` disponibles (DEC-P01, DEC-P02) |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001), exécuté comme un **processus Python unique** dont le serveur HTTP est le seul point d'entrée réseau (GLOB-001, DEC-V07). Le modèle d'exécution interne repose sur **une boucle asyncio unique** pour le Core, les handlers de plugins étant sync ou async (DEC-P02). Un principe clé : **Orbit est répondant avant que tous ses composants/plugins soient actifs** — un composant lent ou en échec ne retarde pas le démarrage (GLOB-004). À ce stade, seuls le bootstrap, le câblage des composants et le serveur HTTP minimal existent ; les composants eux-mêmes (bus, configuration, logs, stockage) arrivent dans les prompts suivants.

## 2. Objectif

Implémenter le cycle de vie de l'application Core (démarrage et arrêt gracieux avec timeout), le point d'entrée CLI, un registre interne de services pour le câblage des composants, et un serveur HTTP unique répondant à `GET /api/core/health`.

## 3. Prérequis à vérifier

- Les prompts **00-03** et **01-01** sont VALIDATED ; l'arborescence, le `pyproject.toml` et l'outillage qualité (pytest, ruff, mypy, commande unique) sont en place.
- `prompts/reports/decisions-journal.md` : **DEC-P01** (framework web — recommandation FastAPI/Uvicorn) et **DEC-P02** (asyncio) portent un statut explicite. Si DEC-P01 reste RESTE-OPEN, **trancher en préambule avec le commanditaire** (options : FastAPI/Litestar/Starlette/aiohttp, cf. arch. 10 §2.2) et l'enregistrer dans le compte rendu — ne jamais choisir silencieusement.
- Le dépôt git est dans l'état laissé par 01-01 (état vérifié avant toute modification).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/02-global-architecture.md` — §1–2 (processus unique, boucle asyncio, DEC-P02), §3 (arborescence, résolution `ORBIT_HOME`), §4.1 (séquence de démarrage, Orbit répondant avant les plugins), §6 (principes d'organisation : facade, dépendances unidirectionnelles).
- `documentation/architecture/03-core-components.md` — §1 (cartographie des composants et de leurs responsabilités uniques).
- `documentation/architecture/10-api-gateway.md` — §2 (choix du framework, DEC-P01), §4 (routes internes du Core sous `/api/core/…`), §9 (format commun d'erreur).
- `documentation/architecture/16-monitoring-and-errors.md` — §7 (`GET /api/core/health`).
- `prompts/reports/development-conventions.md` — outillage, conventions de tests.

## 5. Tâches à réaliser

1. **Point d'entrée `orbit`** : commande CLI minimale (au minimum `orbit start` et `orbit stop`, plus tout ce que `development-conventions.md` exige) déclarée dans le `pyproject.toml`. Le CLI ne contient aucune logique : il délègue au bootstrap.
2. **Résolution de `ORBIT_HOME`** : lecture de la variable, défaut `~/.orbit`, résolution du chemin des plugins (`ORBIT_PLUGINS_DIR`, défaut `<orbit-home>/plugins/`), création des répertoires manquants au démarrage, comportement documenté si le chemin n'est pas inscriptible (erreur explicite, arrêt).
3. **Registre de services interne** : conteneur de câblage des composants du Core — enregistrement ordonné (dépendances entre composants déclarées), accès par type, cycle de vie par composant (`start`/`stop` asynchrones). Les composants futurs (EventBus, ConfigurationManager, StorageManager…) s'y enregistreront dans les prompts suivants ; prévoir des emplacements vides sans les implémenter.
4. **État de l'application** : machine à états simple `starting → running → stopping → stopped` (+ `failed` en cas d'échec de démarrage), exposée via le registre et journalisée à chaque changement.
5. **Séquence de démarrage** (arch. 02 §4.1) : chargement des chemins → registre de services → démarrage du serveur HTTP → (emplacements d'initialisation des composants suivants, dans l'ordre documenté : configuration, logs, stockage, puis plugins). Orbit passe `running` dès que le serveur HTTP répond, **sans attendre** les composants non encore existants ni, plus tard, les plugins (GLOB-004).
6. **Serveur HTTP unique** : framework selon DEC-P01 validée (défaut : FastAPI sur Uvicorn), serveur unique possédé par le Core (GLOB-001), port selon la configuration par défaut documentée (ex. `127.0.0.1:8420`, arch. 15 §2.1 — la lecture du fichier de configuration arrive en 01-04, utiliser ici des constantes de défaut).
7. **Endpoint de santé** : `GET /api/core/health` sous `/api/core/` (arch. 10 §4) renvoyant l'état de l'application et la liste des composants enregistrés avec leur état (`starting/running/stopping/stopped/failed`), au format d'erreur commun de arch. 10 §9 en cas d'appel inattendu en `stopped`.
8. **Arrêt gracieux** : signal d'arrêt (SIGINT/SIGTERM ou commande CLI) → passage `stopping` → arrêt ordonné inverse des dépendances, chaque composant disposant d'un **timeout** (défaut configurable, ex. 20 s) → au-delà, arrêt forcé journalisé → passage `stopped` → sortie de processus avec code propre. Une tâche en cours dans un composant est annulée ou attendue selon la politique documentée, sans jamais bloquer l'arrêt indéfiniment.
9. **Garde-fou global** : toute exception non gérée lors d'un démarrage de composant est convertie en incident journalisé et en état `failed`/dégradé pour ce composant, sans interrompre le démarrage des autres (GLOB-004) ; l'échec du serveur HTTP lui-même est, lui, bloquant et explicite.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** (architecture, ui, design-system) ; toute correction nécessaire est signalée, jamais appliquée.
- **Modifications imprévues** : si une modification d'un composant de la phase 00/01 s'avère nécessaire (ex. ajustement de la structure de 01-01), expliquer pourquoi, identifier les conséquences, proposer la correction, et demander une validation humaine si une décision VALIDATED est remise en cause.
- **Git** : vérifier l'état du dépôt avant toute modification ; **aucun commit ni push automatique**.
- GLOB-001 (serveur HTTP unique du Core), GLOB-004 (répondant malgré des composants dégradés), CORE-001 (un composant = une responsabilité), DEC-P02 (une boucle asyncio pour tout le Core).
- Le CLI ne doit jamais exposer de fonctionnalité d'administration des plugins (le PluginManager arrive en 02-06).
- Ne pas implémenter les composants à venir (bus, config, logs, stockage) : seulement leurs points d'ancrage dans le registre de services.

## 7. Fichiers et composants concernés

```text
core/…/app.py          (bootstrap, état de l'application, séquence de démarrage/arrêt)
core/…/services.py     (registre de services interne)
core/…/paths.py        (résolution ORBIT_HOME / ORBIT_PLUGINS_DIR)
core/…/http/           (serveur HTTP, endpoint /api/core/health)
core/…/cli.py          (point d'entrée orbit)
tests/unit/…           (tests du registre, de la machine d'état, des chemins)
tests/integration/…    (démarrage/arrêt complet, health endpoint)
```

## 8. Tests attendus

Tests d'intégration (démarrage/arrêt en boucle asyncio, port de test) et unitaires :

- **Nominal** : démarrage complet → état `running` ; `GET /api/core/health` renvoie 200 avec l'état et les composants.
- **Arrêt propre** : signal d'arrêt → `stopping` → `stopped`, sortie avec code 0, aucun thread/task résiduel (vérifier par inventaire asyncio).
- **Arrêt avec tâche en cours** : un composant factice avec une tâche longue est arrêté dans le délai du timeout ; si la tâche dépasse le timeout, l'arrêt forcé survient et est journalisé — le processus se termine toujours.
- **Composant dégradé** : un composant factice qui échoue au démarrage n'empêche pas le serveur HTTP de répondre (GLOB-004) ; le health endpoint reflète son état dégradé.
- **Échec du serveur HTTP** (port occupé) : démarrage échoue avec erreur explicite et code de sortie non nul.
- **Cas d'échec** : `ORBIT_HOME` non inscriptible → erreur explicite ; `health` appelé après arrêt → format d'erreur standard.

## 9. Critères d'acceptation

1. `orbit start` démarre le Core, le serveur HTTP répond sur `GET /api/core/health` et l'état passe `running`.
2. L'arrêt (signal ou CLI) est gracieux, avec timeout, et se termine toujours en état `stopped` (ou `failed` explicite).
3. Un composant en échec ou lent au démarrage n'empêche pas la disponibilité de l'application (GLOB-004 vérifié par test).
4. Le registre de services impose un ordre de démarrage/arrêt cohérent avec les dépendances déclarées.
5. `ORBIT_HOME` et `ORBIT_PLUGINS_DIR` sont résolues selon les règles documentées (env, défaut, création des répertoires).
6. La commande unique de vérification (lint, typage, tests, couverture) passe.
7. Aucun composant hors périmètre (bus, config, logs, stockage, plugins) n'a été implémenté.
8. Aucune documentation modifiée, aucun commit ni push.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés/supprimés, composants concernés (bootstrap, registre de services, serveur HTTP, CLI), tests exécutés et résultats (y compris les cas d'échec), critères d'acceptation avec preuve, risques identifiés, décisions nécessitant une intervention humaine (notamment le tranchage DEC-P01 si effectué en préambule).

- **VALIDATED** : Core démarre et s'arrête proprement, health endpoint conforme, tests verts.
- **PARTIAL** : travail partiel, restes listés.
- **BLOCKED** : décision de framework introuvable et commanditaire indisponible.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Les tests et fichiers de structure validés en 01-01, hors ajustements justifiés par la procédure « modifications imprévues » de la section 6.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas retarder la disponibilité d'Orbit sur un composant : la séquence de arch. 02 §4.1 fait répondre le serveur HTTP tôt ; ce comportement est un invariant testé, pas un détail d'implémentation.
- L'arrêt gracieux doit couvrir le cas « tâche qui ignore l'annulation asyncio » : timeout puis arrêt forcé, jamais de hang.
- Le health endpoint doit refléter l'état par composant, pas seulement l'état global : les phases suivantes s'y fient.
- Ne pas monter les routes de plugins dans la table du framework (préfigurer la table de dispatch du Core, arch. 10 §2.3/§4) : les routes Core vivent sous `/api/core/`, l'espace `/api/plugins/` reste réservé.
- Le port par défaut et les constantes de connexion seront remplacés par la configuration en 01-04 : les isoler en un seul endroit pour éviter une double source de vérité.
