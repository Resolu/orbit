# Orbit — Architecture Technique

Documentation de référence de l'architecture technique d'Orbit, écrite **avant tout développement**. Elle complète la documentation d'identité visuelle (`documentation/design-system/`), qui reste la source de vérité pour les interfaces graphiques mais ne constitue pas une spécification technique.

## 1. Orbit en une phrase

Orbit est un **Core Python générique de gestion de plugins** : il fournit les mécanismes techniques (cycle de vie, permissions, stockage, événements, API HTTP, MCP, outils, supervision) et n'implémente **aucune logique métier**. Tout concept métier (agents IA, workflows, intégrations GitHub/Jira…) est porté par un plugin. Les fonctionnalités — techniques comme métier — sont demandées et fournies au travers de **contrats d'interface standardisés** : les plugins s'adressent à des contrats, jamais directement à un fournisseur, et le Core assure l'intermédiation (DEC-P13, [11-capability-system.md](11-capability-system.md)).

## 2. Conventions de cette documentation

### Statuts des décisions

Chaque décision technique porte un identifiant (`DEC-xxx`) et l'un des trois statuts suivants :

| Statut | Signification |
|---|---|
| **VALIDATED** | Décision déjà validée par le commanditaire. Constitue une contrainte architecturale. Ne peut être remise en question que par une décision explicite du commanditaire. |
| **PROPOSED** | Recommandation argumentée de ce document. Nécessite une validation avant implémentation. |
| **OPEN** | Question sans réponse. Une décision est requise avant l'implémentation de la partie concernée. |

Le journal complet des décisions est en §4 de ce fichier. Les questions ouvertes sont détaillées dans [`19-open-questions.md`](19-open-questions.md).

### Conventions rédactionnelles

- MUST / SHOULD / MAY au sens RFC 2119.
- Les exemples de code sont du **pseudo-code de contrat** (signatures, structures), jamais une implémentation. Aucun code applicatif n'a été écrit dans le cadre de cette mission.
- Les diagrammes Mermaid sont embarqués dans les documents concernés ; les diagrammes réutilisables sont stockés dans [`diagrams/`](diagrams/).

## 3. Arborescence documentaire

```text
documentation/
├── design-system/               # Existant : identité visuelle (NON MODIFIÉ)
└── architecture/
    ├── README.md                <- ce fichier : entrée unique, journal des décisions
    ├── 01-vision-and-principles.md      Principes, contraintes, règle architecturale fondamentale
    ├── 02-global-architecture.md        Vue d'ensemble, modèle d'exécution, arborescence disque
    ├── 03-core-components.md            Composants du Core, responsabilités, interfaces
    ├── 04-plugin-architecture.md        Structure d'un plugin, contrat, ressources
    ├── 05-plugin-manifest.md            Format du manifeste, schéma complet, exemples
    ├── 06-plugin-lifecycle.md           États, transitions, séquences, cas d'échec
    ├── 07-plugin-sdk.md                 Orbit SDK, PluginContext, contrats d'API
    ├── 08-plugin-installation.md        Répertoire des plugins, détection, installation
    ├── 09-runtime-and-dependencies.md   Processus partagé, virtualenvs, IPC, isolation
    ├── 10-api-gateway.md                Serveur HTTP central, routage, choix du framework
    ├── 11-capability-system.md          Plugin / Capability / Authorization Registry
    ├── 12-permissions-and-authorization.md  Modèle de permissions, révocation, audit
    ├── 13-mcp-gateway.md                Passerelle MCP : exposition, consommation, routage
    ├── 14-tool-system.md                Catalogue d'outils, activation par plugin
    ├── 15-configuration-and-storage.md  Configuration, stockage, persistance
    ├── 16-monitoring-and-errors.md      Supervision, health checks, erreurs
    ├── 17-security.md                   Modèle de confiance, limites, mitigations
    ├── 18-versioning-and-compatibility.md  Sémantique de versions, politiques de compatibilité
    ├── 19-open-questions.md             Questions ouvertes, options, recommandations
    └── diagrams/                        Diagrammes réutilisables (.mmd)
```

**Écart par rapport à la proposition initiale :** la documentation existante vit sous `documentation/design-system/` et non `docs/visual-identity/`. Pour conserver une racine unique, l'architecture est placée sous `documentation/architecture/`. La documentation d'identité visuelle n'a pas été modifiée.

### Ordre de lecture recommandé

| Profil | Parcours |
|---|---|
| Découvrir l'architecture | 01 → 02 → 03 |
| Développer un plugin | 04 → 05 → 07 → 08 → 14 → 12 |
| Trancher les choix techniques | 10 (framework web) → 09 (runtime) → 19 (ouvertes) |
| Audit sécurité | 17 → 12 → 09 |
| Intégration UI (lien avec le design system) | 05 (§ UI) → 07 (§ orbit.ui) → 10 |

## 4. Journal des décisions

### 4.1 Décisions VALIDATED (contraintes du commanditaire)

| ID | Décision | Document |
|---|---|---|
| DEC-V01 | Langage : Python pour le Core et les plugins | 01 |
| DEC-V02 | Exécution par défaut dans le processus Python d'Orbit, sans isolation imposée par plugin | 09 |
| DEC-V03 | Un plugin peut s'exécuter dans un processus distinct avec un virtualenv propre ; la communication passe alors par une interface interprocessus documentée | 09 |
| DEC-V04 | Gestion des dépendances hybride : environnement partagé par défaut, virtualenv optionnel par plugin | 09 |
| DEC-V05 | Pas de Dependency Manager dans le Core ; la gestion technique des dépendances relève du système d'installation et d'exécution | 08, 09 |
| DEC-V06 | Le Core n'implémente aucun concept métier ; toute fonctionnalité métier est un plugin | 01 |
| DEC-V07 | Un seul serveur web centralisé dans le Core ; les plugins déclarent des routes, ils n'hébergent pas de serveur HTTP | 10 |
| DEC-V08 | Un plugin = un dossier dans le répertoire des plugins d'Orbit ; installation = copie/import du dossier | 08 |
| DEC-V09 | Détection automatique des changements du répertoire des plugins (apparition, disparition, modification, remplacement) | 08 |
| DEC-V10 | Installation et activation sont deux notions distinctes | 06, 08 |
| DEC-V11 | Les permissions déclarées dans le manifeste sont facultatives et non restrictives ; l'utilisateur peut accorder de nouveaux accès à tout moment | 12 |
| DEC-V12 | Découverte ≠ autorisation ; vérification à chaque invocation ; révocation immédiate ; journalisation des accès et refus | 11, 12 |
| DEC-V13 | Les plugins ne communiquent jamais directement entre eux ; tout passe par les registres contrôlés d'Orbit | 11 |
| DEC-V14 | MCP est une interface standardisée, distincte du système interne de capacités | 13 |
| DEC-V15 | Orbit héberge une passerelle MCP centralisée (exposition et consommation) | 13 |
| DEC-V16 | Catalogue d'outils commun, activation par plugin, vérification à chaque usage | 14 |
| DEC-V17 | Les données persistantes d'un plugin sont gérées séparément de son dossier | 15 |
| DEC-V18 | Les plugins peuvent créer leurs propres threads, processus et services internes | 09 |
| DEC-V19 | Les interfaces graphiques suivent la documentation du design system (`orbit.ui`) ; le manifeste déclare routes et entrées de navigation | 05, 07 |
| [DEC-T01](../technology/10-technology-decisions.md) | Frontend : **Vue 3 + TypeScript + Vite** pour l'UI d'Orbit — tranchage de l'OQ-02 par le commanditaire ; remplace la recommandation React d'OQ-02 (19) | technology/04, technology/10 |

### 4.2 Décisions PROPOSED (recommandations à valider)

| ID | Décision | Alternative principale | Document |
|---|---|---|---|
| DEC-P01 | Framework web : **FastAPI** (ASGI, sur Starlette/Uvicorn) | Litestar, Starlette seul, Flask | 10 |
| DEC-P02 | Modèle d'exécution interne : **asyncio** (une boucle d'événements pour le Core), handlers de plugins sync ou async, sync exécuté via executor avec timeout | Multiprocess, thread-pool généralisé | 09 |
| DEC-P03 | Format de manifeste : **YAML** (`orbit.plugin.yaml`) validé par JSON Schema | JSON, TOML/pyproject | 05 |
| DEC-P04 | Bus d'événements interne : pub/sub **en mémoire**, typé, hiérarchique, sans broker externe en v1 | Redis, NATS, persistance d'événements | 03 |
| DEC-P05 | Stockage : **SQLite** managé par le Core, un fichier par plugin, API document/KV dans le SDK | JSON files, PostgreSQL | 15 |
| DEC-P06 | Configuration : fichiers **TOML** (`config/orbit.toml` global, `data/plugins/<id>/config.toml` par plugin), schémas déclarés au manifeste, validation pydantic | YAML, JSON | 15 |
| DEC-P07 | IPC des plugins en subprocess : **JSON-RPC 2.0 sur stdio**, agent d'hôte fourni par le SDK | Sockets Unix, HTTP local, gRPC | 09 |
| DEC-P08 | Identité des plugins : identifiant immuable + **jeton d'identité émis par le Core** à l'activation, injecté par les proxys du SDK (pas de self-attestation) | Signature cryptographique des paquets (v2) | 12, 17 |
| DEC-P09 | Persistance des permissions/registres : une **base SQLite interne du Core** (`data/core/orbit.db`), source de vérité unique des états | Fichiers JSON | 11, 15 |
| DEC-P10 | Versionnage : **SemVer 2.0.0** pour Core, SDK, plugins et contrats de capacités ; plages de compatibilité déclarées dans le manifeste | CalVer | 18 |
| DEC-P11 | Surveillance des blocages : heartbeat du plugin + mesure de lag de la boucle asyncio (détection best-effort dans le processus partagé) | Watchdog natif (limité), fork par plugin | 16 |
| DEC-P12 | Outils natifs fournis par le Core via le même contrat que les outils de plugins (`core` comme fournisseur virtuel) | API séparée pour les outils natifs | 14 |
| DEC-P13 | **Contrats d'interface** : toute consommation de fonctionnalité — services du Core, capacités inter-plugins, outils, MCP — s'adresse à un contrat d'interface standardisé, jamais directement à l'identité d'un fournisseur ; le Core assure l'intermédiation (découverte, mise en relation, permissions) et est fournisseur par défaut des contrats techniques génériques | Consommation nominative des services et des capacités d'autres plugins | 01, 11 |

### 4.3 Questions OPEN (synthèse — détail dans 19)

| ID | Question | Impact |
|---|---|---|
| OQ-01 | Version minimale de Python (3.11 vs 3.12) | SDK, typage, gestionnaire de dépendances |
| OQ-03 | Format de distribution des plugins (dossier brut, archive, dépôt Git) | Installation, signatures |
| OQ-04 | Signature cryptographique des plugins et provenance | Sécurité, installation |
| OQ-05 | Authentification et modèle d'utilisateurs de l'API HTTP | API Gateway, sécurité |
| OQ-06 | Persistance d'un broker d'événements / audit long terme | Event System |
| OQ-07 | Secrets : coffre-fort dédié ou stockage chiffré du Core | Sécurité, SDK |
| OQ-08 | Politique de hot-reload exacte (arrêt/rechargement vs rechargement à chaud du code) | Lifecycle, UX |
| OQ-09 | Périmètre v1 des outils natifs | Tool System |
| OQ-10 | Multi-instance et multi-utilisateur (un Orbit par machine ?) | Architecture globale |
| OQ-11 | Identification, nommage et gouvernance du catalogue de contrats d'interface | Capability System, SDK |
| OQ-12 | Format des contrats d'interface (expression, compatibilité, versionnage) | Capability System, manifeste |
| OQ-13 | Résolution multi-fournisseurs d'un même contrat | Capability System, permissions, UX |
| OQ-14 | Granularité des autorisations : grant par contrat ou par capacité concrète | Permissions |
| OQ-15 | Périmètre et rythme d'universalisation (clients externes inclus ?) | Architecture globale |

## 5. Règles d'or transverses

Ces règles sont référencées par identifiant dans toute la documentation :

| ID | Règle |
|---|---|
| ARCH-001 (MUST) | Orbit Core ne contient aucun concept métier. Toute fonctionnalité métier vit dans un plugin. |
| ARCH-002 (MUST) | Un plugin accède au Core uniquement via l'Orbit SDK (contrats publics). Aucun import des modules internes du Core. |
| ARCH-003 (MUST) | Aucun import direct entre plugins. L'interopérabilité passe par le Capability System. |
| ARCH-004 (MUST) | Découverte ≠ autorisation. Toute invocation d'une capacité est autorisée au moment de l'invocation. |
| ARCH-005 (MUST) | Un ajout de fonctionnalité métier ne nécessite jamais de modification du Core. |
| ARCH-006 (MUST) | Les données persistantes d'un plugin sont isolées et survivent à la désinstallation (jusqu'à purge explicite). |
| ARCH-007 (MUST) | Le système de permissions n'est pas une sandbox. Les garanties et limites de chaque mode d'exécution sont documentées (17). |
| ARCH-008 (MUST) | Toute décision VALIDATED de ce journal est une contrainte ; toute contradiction dans un nouveau document doit être résolue en faveur du journal. |
| ARCH-009 (MUST) | Toute consommation de fonctionnalité (services du Core, capacités inter-plugins, outils, MCP) passe par un contrat d'interface standardisé ; un consommateur ne dépend pas de l'identité d'un fournisseur (11). |

## 6. Limites de cette documentation

- Conçue avant tout code : les interfaces sont des **contrats conceptuels** (pseudo-code), susceptibles d'ajustements lors de l'implémentation, sans changer les responsabilités ni les flux.
- Le framework frontend est tranché : **Vue 3 + TypeScript + Vite** (DEC-T01, [`documentation/technology/`](../technology/README.md)) ; le contrat `orbit.ui` est aligné sur `design-system/plugins/component-api.md` et reste indépendant de l'implémentation.
- Les performances chiffrées (latences, tailles de buffers) sont des ordres de grandeur de conception, à valider par des tests.
