# 03 — Composants du Core

Chaque composant a une responsabilité unique, une interface interne nommée (`I…`, réservée au Core) et n'est accessible aux plugins qu'à travers le SDK ([07](07-plugin-sdk.md)).

## 1. Cartographie des responsabilités

Le mandat liste 14 responsabilités. Toutes sont couvertes ; quatre compléments sont proposés (marqués +) car ils sont nécessaires au mandat mais absents de la liste (les trois premiers ont été validés ; NotificationCenter l'est via UI-EVOL-01, commanditaire 2026-11-28) :

```text
PluginManager ──── facade d'administration
InstallationWatcher + détection du répertoire des plugins
PluginLoader ───── découverte, validation, chargement
LifecycleManager ─ machine à états
PluginRegistry ─── inventaire des plugins
PermissionManager ─┐
AuthorizationRegistry + autorisations inter-acteurs
ConfigurationManager
StorageManager
EventBus
ApiGateway ──────── HTTP des plugins
McpGateway ──────── MCP entrant/sortant
ToolManager + ToolRegistry ─ catalogue d'outils
LoggingSystem
HealthMonitor
UiBridge + application du contrat orbit.ui
```

| Composant | Interface interne | Responsabilité (une seule) | Ne fait PAS |
|---|---|---|---|
| PluginManager | `IPluginManager` | Facade d'administration : API de contrôle (activer, désactiver, statut, diagnostic) pour l'UI/CLI | Décider lui-même des transitions (délègue au LifecycleManager) |
| InstallationWatcher | `IInstallationWatcher` | Surveiller `plugins/` et émettre des événements de changement de dossier | Valider ou charger (délègue au PluginLoader) |
| PluginLoader | `IPluginLoader` | Détecter, valider (manifeste + structure), importer et instancier les plugins | Démarrer leur logique (délègue au LifecycleManager) |
| LifecycleManager | `ILifecycle` | Machine à états des plugins : transitions, timeouts, compensation, échecs | Connaître le contenu métier des plugins |
| PluginRegistry | `IPluginRegistry` | Inventaire persistant des plugins installés et de leur état | Charger du code |
| PermissionManager | `IPermissionManager` | Moteur d'évaluation des autorisations (règles, défauts, révocation) | Stocker les grants (délègue au Storage interne) |
| AuthorizationRegistry | `IAuthorizationRegistry` | Inventaire persistant des grants (consommateur × fournisseur × capacité) | Évaluer lui-même |
| ConfigurationManager | `IConfigurationManager` | Charger, valider, fournir et réagir aux changements de configuration (globale et par plugin) | Stocker des données applicatives |
| StorageManager | `IStorageManager` | Provisionner et isoler l'espace de données de chaque plugin ; sauvegardes | Interpréter le contenu des données |
| EventBus | `IEventBus` | Pub/sub interne typé, hiérarchique, sous contrôle du Core | Garantir la livraison (v1 : best-effort, 03§7) |
| ApiGateway | `IApiGateway` | Serveur HTTP unique : enregistrement, routage, versioning, auth, formats | Contenir de la logique de route |
| McpGateway | `IMcpGateway` | Exposer Orbit comme serveur MCP, consommer des serveurs MCP externes, router MCP | Doubler le Capability System (13§2) |
| ToolManager | `IToolManager` | Accès au catalogue d'outils : activation par plugin, vérification, invocation | Définir les outils eux-mêmes |
| ToolRegistry | `IToolRegistry` | Inventaire des outils disponibles (natifs + plugins), leurs contrats et versions | Autoriser (délègue au PermissionManager) |
| LoggingSystem | `ILoggingSystem` | Configuration centralisée des logs, logs structurés par plugin, corrélation | Être un journal d'audit (rôle distinct, 12§7) |
| HealthMonitor | `IHealthMonitor` | Health checks, heartbeat, compteurs d'échec, redémarrage/désactivation automatiques | Réparer un plugin |
| **+ UiBridge** | `IUiBridge` | Appliquer le contrat `orbit.ui` du design system : navigation déclarée, tokens, notifications, dialogs (PLUGIN-API-*) | Rendre les vues (c'est le rôle de l'UI Host, OQ-02) |
| **+ NotificationCenter** | `INotificationCenter` | Réception des notifications et demandes d'action des plugins (proxy SDK `orbit.ui.notify`, identité vérifiée), persistance dans `data/core/orbit.db` (DEC-P09), diffusion vers l'UI (événements `core.notification.created`, `core.notification.request.resolved`), application des politiques d'affichage/expiration | Répondre lui-même aux demandes (relais au plugin émetteur via EventBus, CUI-1308) ; porter du métier |
| **+ RuntimeManager** | `IRuntimeManager` | Gérer les processus satellites : spawn, supervision des Host Agents, proxy IPC, arrêt | Résoudre des dépendances (08§5) |
| **+ AuditLog** | `IAuditLog` | Journal append-only des accès aux capacités et des refus | Filtrer/modifier l'historique |

Justification des ajouts : sans UiBridge, la règle VALIDATED du design system (manifeste déclarant routes/navigation, V-36) n'a pas de réceptacle Core ; sans RuntimeManager, les plugins subprocess (DEC-V03) n'ont pas de propriétaire ; sans AuditLog, l'exigence de journalisation des accès et refus (mandat §10) n'a pas d'emplacement dédié et polluerait LoggingSystem ; sans NotificationCenter, les exigences du mandat UI §7.5 (persistance des notifications et demandes d'action, unicité de réponse, survie aux redémarrages — UI-EVOL-01, UI-DEC-P07) n'ont pas de réceptacle Core.

Aucun **Dependency Manager** dédié, conformément à la contrainte : la résolution des dépendances est une étape du pipeline d'installation (08§5) et un comportement du RuntimeManager au spawn (09§4).

**Lecture par contrats (VALIDATED — DEC-P13, ARCH-009).** Chaque service du Core exposé aux plugins (StorageManager, EventBus, LoggingSystem, ToolManager, ApiGateway, McpGateway…) est le **fournisseur par défaut** d'un contrat technique générique : un plugin le consomme comme une fonctionnalité conforme à un contrat, jamais comme un composant nominatif ([11§1.1](11-capability-system.md)). Ce principe n'ajoute aucun composant ; il signale des évolutions attendues de composants existants, à spécifier ultérieurement :

- le **CapabilityRegistry** tiendra le catalogue des contrats d'interface et des capacités qui les réalisent (y compris celles fournies par le Core lui-même) ;
- l'**AuthorizationRegistry** verra sa granularité réexaminée — grant par contrat ou par capacité concrète (OQ-14) — sans changer son rôle de source de vérité des autorisations ;
- les **proxys SDK** du domaine capacités porteront la découverte et l'invocation adressées par contrat (07), selon la séquence inchangée du §4.

## 2. Diagramme de collaboration

```mermaid
flowchart LR
    PW["InstallationWatcher"] -->|"plugin.dir.changed"| PL["PluginLoader"]
    PL -->|"validated"| PR["PluginRegistry"]
    PL -->|"instance"| LC["LifecycleManager"]
    LC -->|"state.changed"| PR
    LC -->|"plugin.started/stopped"| EB["EventBus"]
    PM["PluginManager"] --> LC
    PM --> PR
    LC --> RM["RuntimeManager"]
    HM["HealthMonitor"] -->|"health events"| EB
    HM -->|"restart/disable request"| LC
    AG["ApiGateway"] --> AR["AuthorizationRegistry"]
    MG["McpGateway"] --> AR
    TM["ToolManager"] --> AR
    TR["ToolRegistry"] --> TM
    AR --> AUD["AuditLog"]
    CM["ConfigurationManager"] --> EB
    SM["StorageManager"]
    UH["UiBridge"] --> PR
```

## 3. Contrats des composants (pseudo-code)

Pseudo-code de contrat uniquement — les signatures finales seront ajustées à l'implémentation.

```python
# --- Administration (UI / CLI uniquement, jamais un plugin) ---
class IPluginManager:
    def list_plugins(self) -> list[PluginSummary]: ...
    def get_state(self, plugin_id: str) -> PluginState: ...
    def activate(self, plugin_id: str) -> Result: ...      # async, avec timeout
    def deactivate(self, plugin_id: str) -> Result: ...
    def uninstall(self, plugin_id: str, *, purge_data: bool) -> Result: ...
    def diagnostics(self, plugin_id: str) -> PluginDiagnostics: ...

# --- Chargement ---
class IPluginLoader:
    def scan_directory(self) -> list[PluginFolder]: ...
    def validate_manifest(self, folder: PluginFolder) -> ManifestValidation: ...
    def load(self, manifest: PluginManifest) -> LoadedPlugin: ...
    def unload(self, plugin_id: str) -> None: ...          # retire les modules importés

# --- Cycle de vie ---
class ILifecycle:
    def request_transition(self, plugin_id: str, target: State) -> TransitionHandle: ...
    # transitions exécutées avec timeout, hooks d'échec et compensation (06)

# --- Autorisation ---
class IAuthorizationRegistry:
    def grants(self, consumer: PrincipalId) -> list[Grant]: ...
    def grant(self, grant: GrantRequest) -> Grant: ...
    def revoke(self, grant_id: GrantId) -> None: ...       # effectif immédiatement

class IPermissionManager:
    def check(self, consumer: PrincipalId, capability: CapabilityRef) -> Decision: ...
    # re-évalué à CHAQUE invocation ; aucune décision mise en cache au-delà
    # de la durée de l'invocation (ARCH-004)

# --- Services ---
class IConfigurationManager:
    def get_global(self) -> OrbitConfig: ...
    def get_plugin_config(self, plugin_id: str, schema: ConfigSchema) -> Config: ...
    def subscribe(self, scope: ConfigScope, callback: Callable) -> Unsubscribe: ...

class IStorageManager:
    def provision(self, plugin_id: str) -> PluginDataSpace: ...
    def backup(self, plugin_id: str) -> BackupHandle: ...
    def purge(self, plugin_id: str) -> None: ...           # action utilisateur explicite

class IEventBus:
    def publish(self, event: OrbitEvent) -> None: ...
    def subscribe(self, pattern: EventPattern, handler: EventHandler,
                  *, consumer: PrincipalId) -> Unsubscribe: ...

class IToolRegistry:
    def register(self, tool: ToolDefinition, provider: PrincipalId) -> ToolId: ...
    def unregister_provider(self, provider: PrincipalId) -> None: ...
    def list(self, *, activated_for: PrincipalId | None = None) -> list[ToolDefinition]: ...

class IToolManager:
    def invoke(self, tool_id: ToolId, args: dict, *, caller: PrincipalId) -> ToolResult: ...

class IHealthMonitor:
    def register_target(self, plugin_id: str, policy: HealthPolicy) -> None: ...
    def status(self, plugin_id: str) -> HealthStatus: ...
    def history(self, plugin_id: str) -> list[HealthEvent]: ...

class INotificationCenter:                    # UI-EVOL-01 (VALIDATED) : notifications & demandes d'action
    def notify(self, source: PrincipalId, notification: Notification) -> NotificationId: ...
    def request(self, source: PrincipalId, req: ActionRequest) -> RequestId: ...
    def resolve(self, request_id: RequestId, decision: Decision,
                *, by: PrincipalId) -> None: ...   # relais au plugin émetteur via EventBus (CUI-1308)
    def list(self, *, for_ui: PrincipalId, filters: NotificationFilters) -> list[Notification]: ...
    def mark_read(self, ids: list[NotificationId], *, by: PrincipalId) -> None: ...
```

## 4. Politiques transverses des proxys SDK

Tout service exposé à un plugin traverse un proxy qui applique, dans cet ordre :

1. **Identification** : le proxy attache l'identité émise par le Core du plugin appelant — le plugin ne peut pas la falsifier (DEC-P08) ;
2. **Autorisation** : `IPermissionManager.check()` ; refus → exception `PermissionDenied`, journalisée ;
3. **Encadrement** : timeout (par type d'opération), quota (fréquence d'appel), conversion des exceptions internes en erreurs SDK ;
4. **Audit** : écriture append-only dans l'AuditLog.

Cette séquence est identique pour les plugins in-process et subprocess — pour ces derniers, c'est le Host Agent côté Core qui l'applique ([09](09-runtime-and-dependencies.md)).

## 5. Event System (détail)

### 5.1 Besoins

- Notifier les plugins des événements du Core (cycle de vie, configuration, installation, santé).
- Transporter les événements émis par les plugins vers d'autres plugins **via le Core** (ARCH-003).
- Typage et filtrage par motif ; aucun couplage entre émetteur et abonné.

### 5.2 Choix : bus en mémoire (VALIDATED — DEC-P04)

| Critère | Bus mémoire asyncio | Broker externe (Redis/NATS) |
|---|---|---|
| Complexité d'exploitation | Aucune | Un service de plus à déployer |
| Fiabilité | Best-effort, perte si crash | Persistance, rejeu |
| Latence | Microsecondes | Millisecondes |
| Adéquation v1 (plugins locaux) | Suffisante | Surdimensionnée |

Recommandation : bus mémoire, sémantique **au-moins-une-fois pour les abonnés sains, best-effort en cas de crash**, avec un registre d'événements borné en taille pour le diagnostic. L'évolution vers un broker ou une persistance sélective est tranchée (DEC-V24 : bus mémoire + journal borné, broker externe reporté) ; l'interface `IEventBus` est conçue pour ne pas l'exclure.

### 5.3 Conception du bus

- Événements **typés, versionnés**, hiérarchiques par motif : `plugin.<id>.state.changed`, `core.config.changed`, `tool.invoked`.
- Sections : `meta` (id, horodatage, producteur vérifié), `data` (payload validé par le schéma du type d'événement).
- Les événements émis par un plugin sont publiés **via le SDK** : le proxy vérifie que le plugin est autorisé à publier ce type (autorisations par type d'événement, [12](12-permissions-and-authorization.md) §5) et attache l'identité vérifiée.
- Aucune garantie d'ordre entre producteurs ; ordre total par producteur.
- File par abonné avec politique de saturation explicite : `drop-oldest` + contre-performance journalisée. Un abonné lent ne bloque jamais un producteur (GLOB-004).

## 6. Logging System

- Fondé sur la `logging` stdlib : un logger hiérarchique par plugin (`orbit.plugins.<id>`), un logger Core (`orbit.core.<composant>`).
- Format structuré JSON en fichier, lisible en console ; champs de corrélation : `request_id` (API), `invocation_id` (capacité), `plugin_id`, `event_id`.
- **Contexte automatique** : quand du code plugin logge via le SDK, `plugin_id` et `invocation_id` sont injectés par le proxy — le plugin ne peut pas usurper l'identité du producteur de log.
- Rétention et rotation configurables ; niveau par plugin configurable.
- Distinction nette avec l'AuditLog : les logs sont diagnostiques et rotatifs, l'audit est une preuve append-only (12§7).

## 7. Health Monitor

- Cible : chaque plugin (in-process et subprocess) a une politique de santé : heartbeat attendu, délais, seuils.
- Méthodes de détection (16) : exceptions remontées aux proxys, échecs de heartbeat, échecs de health check déclarés par le plugin, lag de boucle, (subprocess) sortie de processus, consommation mémoire/CPU.
- Actions automatiques configurables par plugin : alerter → redémarrer (Stop + Start) → désactiver après N échecs consécutifs. Jamais de redémarrage pendant une transition en cours (06§8).

## 7bis. NotificationCenter (détail)

Composant `+ NotificationCenter` du §1 (UI-EVOL-01, UI-DEC-P07) : réception des notifications et demandes d'action émises via le SDK (`ctx.ui.notify`, identité vérifiée), persistance dans `data/core/orbit.db` ([15 §6](15-configuration-and-storage.md)), diffusion vers l'UI (événements `core.notification.created`, `core.notification.request.resolved`). Il ne répond jamais lui-même aux demandes : la réponse est relayée au plugin émetteur via l'EventBus (CUI-1308).

**Routes d'administration HTTP** (réservées à l'UI/CLI, sous l'espace `/api/core/` de [10 §4](10-api-gateway.md)) :

| Route | Usage |
|---|---|
| `GET /api/core/notifications` | Liste paginée, filtres : état (non lues/toutes), source, catégorie, niveau, priorité, période, état de demande (CUI-1305) |
| `GET /api/core/notifications/{id}` | Détail d'une notification ou demande, y compris la décision (`answered_at`, `answered_by`, CUI-1311) |
| `POST /api/core/notifications/read` | Marquage lu / non lu par lot |
| `POST /api/core/notifications/{id}/respond` | Réponse à une demande d'action ; une seule réponse valide, rejet idempotent des réponses ultérieures (CUI-1309) ; relais au plugin émetteur |

**Permission d'abonnement aux événements** : l'abonnement aux événements `core.notification.*` est soumis à la politique par défaut de [12 §3](12-permissions-and-authorization.md) (refus par défaut, configurable) ; la diffusion vers les clients UI passe par le canal `/api/core/events` ([10 §10bis](10-api-gateway.md), DEC-T05), filtré par permissions côté Core.

**Politiques d'affichage et d'expiration (sommaire)** — la spécification détaillée côté UI est dans [`../ui/13-notifications.md`](../ui/13-notifications.md) :

- **Affichage** : piloté par la priorité `low` / `normal` / `critical` (CUI-1306 — centre + toast, modale pour les demandes critiques) ; anti-spam par agrégation (source, type) ; réglages utilisateur par plugin (CUI-1314) ; le contenu est rendu en texte pur, jamais exécutable (CUI-1302).
- **Expiration** : les demandes d'action portent un `expires_at` fixé par le plugin émetteur, appliqué par le Core (seuls le Core et le plugin émetteur quittent `Pending` sans réponse humaine — CUI-1310) ; à expiration, la demande passe `expired` et le plugin émetteur est notifié (CUI-1312).
- **Rétention** : configurable — défaut proposé 30 jours pour les informatives, décisions humaines conservées jusqu'à purge explicite (CUI-1315).

## 8. Dépendances entre composants (règles)

| Règle | Justification |
|---|---|
| Registres (Plugin, Capability, Authorization, Tool) n'importent aucun autre composant Core hors Storage | Ils sont la couche de vérité ; les couches supérieures les consomment |
| LifecycleManager est le seul à muter l'état des plugins | Une seule machine à états = états toujours cohérents (06) |
| ApiGateway, McpGateway, ToolManager ne se connaissent pas entre eux | Un nouveau type de gateway ne modifie pas les autres (ARCH-005) |
| Tout le Core dépend du LoggingSystem et de l'AuditLog | Journalisation uniforme |
| PluginManager (facade) est le seul point d'entrée d'administration | L'UI/CLI n'a qu'une surface à stabiliser |

## 9. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| CORE-001 | Un composant = une responsabilité | MUST | PROPOSED |
| CORE-002 | Seul LifecycleManager mute l'état des plugins | MUST | PROPOSED |
| CORE-003 | Les registres ne dépendent que du Storage interne | MUST | PROPOSED |
| CORE-004 | Pas de broker externe requis en v1 | SHOULD | PROPOSED |
| CORE-005 | Un abonné d'événements lent ne bloque pas les producteurs | MUST | PROPOSED |
| CORE-006 | Tout proxy applique : identification → autorisation → encadrement → audit | MUST | PROPOSED |
