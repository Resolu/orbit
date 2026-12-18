# 07 — Orbit Plugin SDK

## 1. Rôle et position

L'Orbit SDK est le **paquet `orbit.sdk`**, unique interface publique entre les plugins et le Core (ARCH-002). Il est distribué avec le Core (même environnement, DEC-V04) et versionné indépendamment du Core (DEC-P10). Le même SDK est embarqué dans le Host Agent des plugins subprocess — les plugins voient **la même API quel que soit leur mode d'exécution** (DEC-V03).

```mermaid
flowchart LR
    P["Code plugin"] --> C["PluginContext (fourni par le Core)"]
    C --> SX["orbit.sdk — contrats publics, versionnés"]
    SX --> PX["Proxys : identité, autorisation, timeout, audit"]
    PX --> IMPL["Implémentation interne du Core (opaque)"]
```

## 2. PluginContext

Un `PluginContext` est créé par le LifecycleManager à l'Initialize et **invalidé au Destroy** (06). Il porte l'identité vérifiée du plugin et regroupe tous les services.

```python
# Contrat conceptuel — orbit.sdk
class PluginContext:
    # --- Identité (lecture seule, émise par le Core, infalsifiable par le plugin) ---
    plugin_id: str
    plugin_version: str
    instance_id: str          # unique par activation
    sdk_version: str

    # --- Services ---
    logger: Logger                     # logs corrélés au plugin (03§6)
    config: PluginConfig               # configuration validée par schéma (15)
    storage: PluginStorage             # données persistantes isolées (15)
    secrets: SecretStore               # lecture/écriture chiffrée (OQ-07)
    resources: ResourceReader          # assets du dossier du plugin (04§4)
    events: EventBusAccess             # publication + abonnement (03§5)
    api: ApiRegistrar                  # enregistrement de routes (10§3)
    tools: ToolAccess                  # découverte + invocation + enregistrement (14)
    mcp: McpAccess                     # exposition MCP + consommation MCP (13)
    capabilities: CapabilityAccess     # découverte + invocation inter-plugins (11)
    permissions: PermissionAccess      # consultation de ses propres autorisations (12§6)
    ui: UiBridge                       # contrat orbit.ui du design system (PLUGIN-API-001)
    lifecycle: LifecycleAccess         # hooks, health checks, états (§6)
```

Garanties du contexte :

- **SDK-001 (MUST)** — Toute opération SDK porte l'identité du plugin ; le plugin ne peut pas se faire passer pour un autre (DEC-P08, 12§4).
- **SDK-002 (MUST)** — Après Destroy, tout appel SDK lève `PluginUnloadedError` (aucun effet fantôme).
- **SDK-003 (MUST)** — Les méthodes bloquantes existent en versions sync et async ; les versions async sont recommandées dans la boucle (DEC-P02).
- **SDK-006 (MUST, VALIDATED — DEC-P13)** — Conceptuellement, les services regroupés dans le `PluginContext` (stockage, événements, journalisation, outils, API, MCP…) sont les **fournisseurs par défaut de contrats techniques génériques** : un plugin les consomme en s'adressant à des contrats, jamais à des composants nominatifs du Core ([11§1.1](11-capability-system.md)). La forme exacte de cet adressage — et son effet sur les signatures ci-dessus — reste à définir (OQ-12) ; les signatures ne préjugent pas de cette évolution.

## 3. Contrats de services (pseudo-code)

### 3.1 Logger

```python
class Logger:
    def debug/info/warning/error(self, msg: str, **fields) -> None
    # fields : champs structurés libres ; plugin_id et invocation_id
    # sont injectés automatiquement par le proxy (03§6)
```

### 3.2 Configuration

```python
class PluginConfig:
    value: Mapping[str, Any]          # validée contre config.schema du manifeste
    def get(self, key: str, default: Any = None) -> Any
    def on_change(self, callback: Callable[[ConfigChange], Awaitable[None]]) -> Unsubscribe
```

### 3.3 Stockage (détail en 15)

```python
class PluginStorage:
    # Document/KV persistant, isolé dans data/plugins/<id>/storage.db
    def get/set/delete(self, collection: str, key: str) -> ...
    def query(self, collection: str, filter: Mapping) -> list[Document]
    def blobs(self) -> BlobStore            # fichiers binaires (tmp + persistant)
    def transaction(self) -> Transaction    # atomicité locale
```

### 3.4 Enregistrement des API

```python
class ApiRegistrar:
    def register(self, method: str, path: str, handler: ApiHandler, *,
                 summary: str = "", request_schema: Schema | None = None) -> RouteId
    # path relatif : "/pulls" → exposé sous /api/plugins/<id>/v<version>/pulls
    def register_websocket(self, path: str, handler: WsHandler) -> RouteId
```

### 3.5 Outils (détail en 14)

```python
class ToolAccess:
    def register(self, definition: ToolDefinition, handler: ToolHandler) -> ToolId
    def discover(self, *, pattern: str = "*") -> list[ToolDescription]   # découverte ≠ droit
    def invoke(self, tool: ToolRef, args: Mapping, *, timeout: float | None = None) -> ToolResult
    def is_authorized(self, tool: ToolRef) -> bool   # consultation de ses droits
```

### 3.6 Événements

```python
class EventBusAccess:
    def publish(self, type_: str, data: Mapping) -> None      # type autorisé par permission
    def subscribe(self, pattern: str, handler: EventHandler, *, buffered: bool = True) -> Unsubscribe
    # handler exécuté avec un garde-fou Core ; un handler en échec
    # n'affecte ni le producteur ni les autres abonnés (CORE-005)
```

### 3.7 Capacités (détail en 11)

```python
class CapabilityAccess:
    def expose(self, definition: CapabilityDefinition, handler: CapabilityHandler) -> CapabilityId
    def discover(self, *, kind: str | None = None) -> list[CapabilityDescription]
    def request_access(self, capability: CapabilityRef, reason: str) -> AccessRequest
    # → notification à l'utilisateur ; le plugin n'est PAS bloqué :
    # il appelle is_authorized() pour savoir si la demande a été accordée
    def invoke(self, capability: CapabilityRef, payload: Mapping) -> Any
    def is_authorized(self, capability: CapabilityRef) -> bool
```

Dans le modèle par contrats (VALIDATED — DEC-P13), la découverte et l'invocation s'adresseront à un **contrat** (quelles capacités le réalisent ?) plutôt qu'à une référence de fournisseur ; le Core résout la capacité effectivement invoquée ([11§2](11-capability-system.md)). Les signatures ci-dessus restent inchangées jusqu'à la définition du format des contrats (OQ-12).

### 3.8 MCP (détail en 13)

```python
class McpAccess:
    # Exposition
    def register_tool(self, tool: McpTool) -> None
    def register_resource(self, resource: McpResource) -> None
    def register_prompt(self, prompt: McpPrompt) -> None
    # Consommation
    def connect_external(self, server: McpServerSpec) -> McpClientSession
    def discover_plugins(self, *, capability: str | None = None) -> list[McpPluginOffer]
```

### 3.9 Permissions (consultation, jamais mutation)

```python
class PermissionAccess:
    def my_grants(self) -> list[GrantView]       # ce qui m'est accordé
    def is_authorized(self, capability: CapabilityRef) -> bool
    def request(self, capability: CapabilityRef, reason: str) -> AccessRequest
    # Un plugin ne peut JAMAIS s'octroyer une permission (DEC-V11, ARCH-004).
```

### 3.10 UI (contrat design system — VALIDATED — DEC-V19)

Le sous-contexte `ctx.ui` est aligné sur `documentation/design-system/plugins/component-api.md` : `tokens`, `components`, `icons`, `notify`, `dialogs`, `navigation`, `search`, `status`, `theme`. Le SDK expose le même contrat ; l'implémentation concrète est celle de l'UI Host (DEC-T10 : descriptif déclaratif rendu par le Host). Extensions validées (UI-EVOL-02, commanditaire 2026-11-28) :

- `ctx.ui.notify.request({ title, body, actions[], priority, expires_at?, context? }) → request_id` — **demandes d'action** persistées par le NotificationCenter (arch. 03, UI-EVOL-01), réponse utilisateur relayée au plugin émetteur via l'EventBus (CUI-1308) ; la modale critique est rendue par le Core, jamais par le plugin (PLUGIN-ISO-005) ;
- `ctx.ui.search.register({ id, label, icon, target, keywords? })` — **enregistrement de recherche** (CUI-310), résolu par le Core, filtré par permissions (CUI-309) ; cibles limitées aux pages déclarées du manifeste.

Le contrat détaillé est documenté dans `component-api.md` §2 (`notify`, `search`). Règles applicables : PLUGIN-API-001 à 006, PLUGIN-NAV-001/002, PLUGIN-ISO-001 à 008.

## 4. Cycle de vie côté plugin

```python
class OrbitPlugin(Protocol):
    async def on_initialize(self, ctx: PluginContext) -> None: ...
    async def on_start(self, ctx: PluginContext) -> None: ...
    async def on_pause(self, ctx: PluginContext) -> None: ...
    async def on_resume(self, ctx: PluginContext) -> None: ...
    async def on_stop(self, ctx: PluginContext) -> None: ...
    # Hooks optionnels de santé :
    def health_check(self) -> HealthReport | None: ...   # appelé périodiquement (16)
```

Le SDK fournit aussi des utilitaires de cycle de vie :

```python
class LifecycleAccess:
    def create_task(self, coro, *, name: str, cancel_on_stop: bool = True) -> Task   # traçable
    def spawn_thread(self, target, *, name: str) -> Thread        # enregistré, arrêté au Stop
    def on_state_change(self, callback: Callable[[StateChange], Awaitable[None]]) -> Unsubscribe
    def set_health(self, report: HealthReport) -> None            # dégradation volontaire
```

Tout ce qui est créé via `lifecycle` est **inventorié** : le HealthMonitor et le Stop forcé savent ce que le plugin a démarré (PLUGIN-CLS-004).

## 5. Versionnage du SDK et compatibilité

- Le SDK suit SemVer (DEC-P10) : `X.Y.Z`. `X` = ruptures, `Y` = ajouts rétrocompatibles, `Z` = corrections.
- Politique (détail 18) :
  - les symboles préfixés `experimental_` peuvent changer en mineure ;
  - une API marquée `@deprecated` reste fonctionnelle **au moins 2 versions mineures** puis est retirée en majeure ;
  - `sdk.min` du manifeste : le Core refuse de charger un plugin dont les besoins dépassent le SDK fourni (MANIFEST-003).
- **Un seul SDK partagé** (DEC-V04) : un plugin nécessitant une version incompatible du SDK bascule en subprocess avec son propre runtime — jamais de deux SDK dans un même interpréteur.

## 6. Règles d'usage pour les auteurs de plugins

| Règle | Justification |
|---|---|
| Ne jamais importer `orbit.core.*` ni `orbit._*` (ARCH-002) | Implémentation interne, non couverte par le versionnage |
| Préférer async pour tout I/O (DEC-P02) | Un I/O sync dans la boucle dégrade tout Orbit |
| Enregistrer dans Initialize, travailler dans Start (06) | Inscriptions rapides et transactionnelles |
| Traiter `PermissionDenied` comme un état normal (12) | La découverte ≠ l'autorisation ; l'utilisateur décide |
| Ne jamais sérialiser d'objet vivant du SDK | Les proxys ne survivent pas au Destroy (SDK-002) |

## 7. Erreurs SDK canoniques

| Erreur | Quand |
|---|---|
| `PermissionDenied` | Autorisation absente ou révoquée au moment de l'invocation |
| `CapabilityNotFound` | Fournisseur arrêté ou capacité retirée |
| `CapabilityUnavailable` | Fournisseur `Paused`/`Degraded`/en cours de Stop |
| `OperationTimeout` | Timeout de l'opération encadrée |
| `PluginUnloadedError` | Appel SDK après Destroy |
| `QuotaExceeded` | Limite de fréquence dépassée (12§6) |

## 8. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| SDK-001 | Identité vérifiée injectée par le proxy, infalsifiable | MUST | PROPOSED |
| SDK-002 | Contexte invalidé après Destroy | MUST | PROPOSED |
| SDK-003 | API sync + async, async recommandé | MUST | PROPOSED |
| SDK-004 | Le plugin ne peut jamais muter ses propres permissions | MUST | VALIDATED |
| SDK-005 | SDK versionné SemVer, politique de dépréciation explicite | MUST | PROPOSED |
| SDK-006 | Les services du contexte sont des fournisseurs par défaut de contrats techniques ; la consommation s'adresse à des contrats | MUST | PROPOSED (ARCH-009) |
