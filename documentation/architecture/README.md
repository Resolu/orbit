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
| [DEC-T08](../technology/10-technology-decisions.md) | Modèle de session : **session serveur par accès** (principal), expiration glissante, révocation individuelle/par principal avec fermeture immédiate des WebSocket ; origines Core + Tauri (tranche TQ-01, complète DEC-T07) | technology/07, technology/08, technology/10 |
| [DEC-T09](../technology/10-technology-decisions.md) | Exposition réseau v1 : **loopback par défaut + LAN possible sans TLS** (activation explicite `[server]`) ; TLS reporté post-v1 (tranche TQ-02) | technology/08, technology/09, technology/10 |
| [DEC-T10](../technology/10-technology-decisions.md) | Rendu des pages de plugins dans l'UI Host : **descriptif déclaratif JSON rendu par le Host** avec les composants du design system, isolation CSS (tranche TQ-09) | technology/04, technology/10 |
| [DEC-T11](../technology/10-technology-decisions.md) | Démarrage/arrêt du Core par le desktop : **sidecar Tauri** (tranche TQ-03) | technology/05, technology/10 |
| [DEC-T12](../technology/10-technology-decisions.md) | UX sous 1024 px : **invite d'agrandissement en v1**, layout mobile reporté post-v1 (tranche TQ-05 et UI-OQ-03) | technology/04, ui/19, technology/10 |
| [DEC-T13](../technology/10-technology-decisions.md) | Synchronisation après reconnexion : **curseur + rejeu borné** (journal DEC-V24), rattrapage par GET sinon (tranche TQ-06) | technology/07, technology/10 |
| [DEC-T14](../technology/10-technology-decisions.md) | Notifications hors session en v1 : **aucune** ; push/webhooks post-v1 (tranche TQ-07) | technology/06, technology/10 |
| [DEC-T15](../technology/10-technology-decisions.md) | Canal d'événements v1 : **spécification minimale** (enveloppe `{seq, type, ts, payload}`, heartbeat, tampon borné, CSP) sur le WebSocket DEC-T05 ; MQTT réexaminé post-v1 (tranche TQ-08) | technology/07, technology/10 |
| [DEC-T16](../technology/10-technology-decisions.md) | Mise à jour du desktop en v1 : **manuelle** ; auto-update et signature post-v1 (tranche TQ-10) | technology/05, technology/09, technology/10 |
| [UI-DEC-V09](../ui/README.md) | UI v1 : **aucun contrôle de thème** (Dark Hybrid seul) ; contrôle à Paramètres > Interface post-v1 (tranche UI-OQ-01) | ui/16, ui/19 |
| [UI-DEC-V10](../ui/README.md) | UI v1 : **pas d'écran de connexion** (jeton local, principal `user`) ; pages de gestion des clés d'API nommées (DEC-V23) dans Paramètres > Accès (tranche UI-OQ-02) | ui/14, ui/17, ui/19 |
| [UI-DEC-V11](../ui/README.md) | Recherche : **5e groupe « Écosystème » en v1** (SEARCH-002 étendu dans le design system) ; révise UI-DEC-P08 (tranche UI-OQ-04) | ui/03, ui/19, design-system/patterns |
| UI-DEC-P01..P10 | Décisions UX/UI du Core UI **validées d'un bloc** par le commanditaire (P08 révisée par UI-DEC-V11) | ui/README §4.2 |
| UI-EVOL-01 | **NotificationCenter** : composant du Core (notifications/demandes d'action persistées dans `data/core/orbit.db`) — validé et reporté dans 03 | 03, ui/13, ui/19 |
| UI-EVOL-02 | Contrat `orbit.ui` étendu : **demandes d'action** (`notify.request`) + **enregistrement de recherche** (`search.register`) — validé, reporté dans 07 §3.10 et `design-system/plugins/component-api.md` | 07, design-system, ui/19 |
| UI-EVOL-03 | Manifeste : `ui.navigation[].permission` + `ui.notifications[].targets` (ajouts optionnels rétrocompatibles) — validé et reporté dans 05 | 05, ui/19 |
| UI-EVOL-04/05 | Design system : **Shared Components** au catalogue (`components/shared.md`) et **séquences `g`+touche figées** (KEYB-002) — validés et reportés | design-system, ui/16, ui/18 |
| DEC-P01 | Framework web : **FastAPI** (ASGI, sur Starlette/Uvicorn) | 10 |
| DEC-P02 | Modèle d'exécution interne : **asyncio** (une boucle d'événements pour le Core), handlers de plugins sync ou async, sync exécuté via executor avec timeout | 09 |
| DEC-P03 | Format de manifeste : **YAML** (`orbit.plugin.yaml`) validé par JSON Schema | 05 |
| DEC-P04 | Bus d'événements interne : pub/sub **en mémoire**, typé, hiérarchique, sans broker externe en v1 | 03 |
| DEC-P05 | Stockage : **SQLite** managé par le Core, un fichier par plugin, API document/KV dans le SDK | 15 |
| DEC-P06 | Configuration : fichiers **TOML** (`config/orbit.toml` global, `data/plugins/<id>/config.toml` par plugin), schémas déclarés au manifeste, validation pydantic | 15 |
| DEC-P07 | IPC des plugins en subprocess : **JSON-RPC 2.0 sur stdio**, agent d'hôte fourni par le SDK | 09 |
| DEC-P08 | Identité des plugins : identifiant immuable + **jeton d'identité émis par le Core** à l'activation, injecté par les proxys du SDK (pas de self-attestation) | 12, 17 |
| DEC-P09 | Persistance des permissions/registres : une **base SQLite interne du Core** (`data/core/orbit.db`), source de vérité unique des états | 11, 15 |
| DEC-P10 | Versionnage : **SemVer 2.0.0** pour Core, SDK, plugins et contrats de capacités ; plages de compatibilité déclarées dans le manifeste | 18 |
| DEC-P11 | Surveillance des blocages : heartbeat du plugin + mesure de lag de la boucle asyncio (détection best-effort dans le processus partagé) | 16 |
| DEC-P12 | Outils natifs fournis par le Core via le même contrat que les outils de plugins (`core` comme fournisseur virtuel) | 14 |
| DEC-P13 | **Contrats d'interface** : toute consommation de fonctionnalité — services du Core, capacités inter-plugins, outils, MCP — s'adresse à un contrat d'interface standardisé, jamais directement à l'identité d'un fournisseur ; le Core assure l'intermédiation (découverte, mise en relation, permissions) et est fournisseur par défaut des contrats techniques génériques | 01, 11 |
| DEC-V20 | Version minimale de Python : **3.12** pour le Core, le SDK et les plugins (tranche OQ-01) | 09, 19 |
| DEC-V21 | Distribution des plugins en v1 : dossier brut + **import d'archive zip** (manifeste vérifié avant extraction) ; registre de plugins reporté post-v1 (tranche OQ-03) | 08, 19 |
| DEC-V22 | Provenance des plugins en v1 : **empreinte SHA-256** journalisée dans l'AuditLog ; installation sans provenance vérifiable possible uniquement en **mode dev**, avec avertissement de source non vérifiée ; signatures par éditeur en v2 (tranche OQ-04) | 08, 17, 19 |
| DEC-V23 | Authentification API en v1 : **jeton local** (loopback, généré au premier lancement) + **clés d'API nommées** par consommateur, révocables dans l'UI ; OAuth2/OIDC post-v1 (tranche OQ-05) | 10, 17, 19 |
| DEC-V24 | Événements en v1 : bus mémoire + **journal borné** (rejeu, analyse) ; `IEventBus` conçu pour la persistance sélective ; broker externe reporté (tranche OQ-06) | 03, 19 |
| DEC-V25 | Secrets : **keyring OS** (Keychain, Credential Manager, secret-service) avec **repli fichiers chiffrés** par le Core ; API SDK `ctx.secrets` comme frontière ; Vault hors échelle v1 (tranche OQ-07) | 07, 17, 19 |
| DEC-V26 | Hot-reload : modification détectée ⇒ **stop gracieux → unload → rechargement complet du dossier** (08§7) ; mode développeur optionnel (cycle accéléré) ; pas d'importlib.reload (tranche OQ-08) | 06, 08, 19 |
| DEC-V27 | Outils natifs v1 : périmètre **moyen** (dates, données structurées, infos système, HTTP sortant, fichiers sandboxés, compression) ; pas d'exécution de commandes en v1 ; **trois niveaux d'autorisation par outil** : refusé / approbation à chaque accès / auto-accepté (tranche OQ-09) | 14, 12, 19 |
| DEC-V28 | **Un Orbit par utilisateur** en v1 ; un même utilisateur peut avoir **plusieurs accès simultanés** (local ou distant), chaque accès étant un principal avec sa session (DEC-T07) ; évolution multi-utilisateurs par champ `realm` des ids de principaux (tranche OQ-10) | 01, 12, 19 |
| DEC-V29 | Catalogue de contrats : modèle **hybride évolutif** — contrats techniques génériques détenus par le Core, contrats fonctionnels émergents d'abord en capacités `generic` puis standardisés à l'apparition de plusieurs fournisseurs (tranche OQ-11) | 01, 11, 19 |
| DEC-V30 | Multi-fournisseurs d'un contrat : **choix explicite de l'utilisateur par consommation**, politiques optionnelles pour l'automatisation ; mécanisme de résolution à définir en conception (tranche OQ-13) | 11, 12, 19 |
| DEC-V31 | Granularité des grants : **par contrat**, avec **notification/confirmation utilisateur à la substitution de fournisseur** ; vérification à chaque invocation sur la capacité invoquée (CAP-009) (tranche OQ-14) | 11, 12, 19 |
| DEC-V32 | Universalisation des contrats : principe **universel**, rythme d'application décidé **service par service** en conception (coût d'indirection vérifié, P6) ; extension aux clients externes postérieure à DEC-V23 (tranche OQ-15) | 01, 11, 19 |

### 4.2 Décisions PROPOSED

Aucune décision en attente de validation : les recommandations `DEC-P01` à `DEC-P13` ont été **validées par le commanditaire le 2026-11-28** (alternatives principales écartées) et sont reportées en §4.1 comme contraintes. Le détail des alternatives écartées reste consultable dans les documents sources cités en colonne « Document ».

### 4.3 Questions OPEN (synthèse — détail dans 19)

Aucune question OQ d'architecture n'est ouverte : OQ-02 et OQ-01, OQ-03 à OQ-15 sont tranchées (DEC-T01, DEC-V20 à DEC-V32) ; OQ-12 est **différée** à une conception technique dédiée. Les questions technologiques TQ-01 à TQ-10 sont également tranchées (DEC-T06 et DEC-T08 à DEC-T16, journal [`../technology/11-open-questions.md`](../technology/11-open-questions.md)), ainsi que les questions UI (UI-DEC-V09 à V11, UI-DEC-P01..P10, UI-EVOL-01..05 — journal [`../ui/README.md`](../ui/README.md) §4). Les détails et les points mineurs restent dans [`19-open-questions.md`](19-open-questions.md).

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
