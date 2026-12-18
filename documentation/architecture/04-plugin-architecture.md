# 04 — Architecture d'un plugin

## 1. Définition

Un plugin Orbit est une **unité fonctionnelle autonome** qui apporte des capacités à l'écosystème : API, outils, interfaces MCP, vues d'interface, événements. Il est livré sous forme d'un dossier conforme au contrat standard (DEC-V08), décrit par un manifeste ([05](05-plugin-manifest.md)), et n'interagit avec le Core qu'au travers de l'Orbit SDK ([07](07-plugin-sdk.md)).

## 2. Structure d'un plugin

```text
plugins/github-connector/
├── orbit.plugin.yaml             # Manifeste (obligatoire, DEC-P03)
├── plugin.py                     # Point d'entrée : fabrique du plugin (obligatoire)
├── orbit_plugin/                 # Code du plugin (paquet Python interne)
│   ├── __init__.py
│   ├── plugin.py                 # Classe de plugin
│   ├── api.py                    # Handlers API (déclarés au manifeste)
│   ├── tools.py                  # Outils exposés
│   └── mcp.py                    # Outils/ressources/prompts MCP
├── assets/                       # Ressources : icônes, schémas, templates (lecture seule)
│   └── icons/
├── schemas/
│   ├── config.schema.json        # Schéma de configuration du plugin
│   └── capabilities/             # Schémas des payloads de capacités (11)
├── tests/                        # Tests du plugin (non exécutés par le Core)
├── requirements.txt              # Dépendances pip (utilisées par l'installation, 08§5)
└── .orbit/                       # Géré par le Core (NE PAS éditer)
    ├── install-state.json        # État d'installation, empreinte du dossier
    └── venv/                     # Virtualenv optionnel (DEC-V04)
```

Règles de structure :

- **STRUCT-001 (MUST)** — Un plugin est autoportant : tout ce qui le concerne est dans son dossier, à l'exception de ses données persistantes (`data/plugins/<id>/`, DEC-V17).
- **STRUCT-002 (MUST)** — Le répertoire `.orbit/` est réservé au Core ; son contenu est régénérable et ne doit pas être traité comme des données du plugin.
- **STRUCT-003 (SHOULD)** — Les ressources du plugin sont sous `assets/` et lues via le SDK (`ctx.resources`), jamais par chemin absolu : cela garantit la portabilité du dossier et la compatibilité avec un futur mode d'empaquetage (OQ-03).

## 3. Le point d'entrée

Le manifeste déclare un module et une fabrique. Le Core importe le module et appelle la fabrique une fois, en phase Initialize.

```python
# Contrat conceptuel — plugin.py
from orbit.sdk import PluginContext, OrbitPlugin

class GithubConnectorPlugin(OrbitPlugin):
    """Classe de plugin : un objet, une instance, un cycle de vie."""

    async def on_initialize(self, ctx: PluginContext) -> None:
        # Enregistrer capacités, routes API, outils, vues UI.
        # Ne PAS : démarrer des tâches longues (c'est le rôle de on_start),
        # accéder au réseau, faire des opérations coûteuses.
        ...

    async def on_start(self, ctx: PluginContext) -> None:
        # Démarrer les tâches de fond : threads, connexions, timers.
        # Tout ce qui est démarré ici DOIT pouvoir être arrêté dans on_stop.
        ...

    async def on_pause(self, ctx: PluginContext) -> None:
        # Suspendre le travail utile sans fermer les ressources.
        ...

    async def on_resume(self, ctx: PluginContext) -> None: ...

    async def on_stop(self, ctx: PluginContext) -> None:
        # Arrêter proprement : annuler les tâches, fermer connexions.
        # Onus sur le plugin : idempotent et borné dans le temps (06).
        ...

def create_plugin() -> OrbitPlugin:
    return GithubConnectorPlugin()
```

Contraintes de la classe de plugin :

| Règle | Détail |
|---|---|
| PLUGIN-CLS-001 (MUST) | Une seule instance par plugin ; le Core interdit l'instanciation multiple |
| PLUGIN-CLS-002 (MUST) | Les callbacks de cycle de vie sont idempotents et bornés dans le temps (timeout Core, 06) |
| PLUGIN-CLS-003 (MUST) | Aucune action de cycle de vie ne doit dépendre d'un autre plugin (ARCH-003) |
| PLUGIN-CLS-004 (MUST) | Les threads/processus créés par le plugin sont démarrés dans `on_start` et arrêtés dans `on_stop` ; ils sont traçables via le SDK (08, registre des tâches) |
| PLUGIN-CLS-005 (SHOULD) | La classe ne fait aucun travail au moment de l'import du module (import = chargement, exécution = Initialize) |

## 4. Les ressources d'un plugin

| Ressource | Où | Accès | Persistance |
|---|---|---|---|
| Code | `plugins/<id>/` | Importé par le Loader | Vie avec le dossier |
| Manifeste | `orbit.plugin.yaml` | Lu par le Loader | Vie avec le dossier |
| Assets | `assets/` | `ctx.resources` | Vie avec le dossier |
| Configuration | `data/plugins/<id>/config.toml` | `ctx.config` | Survit à la désinstallation |
| Données persistantes | `data/plugins/<id>/storage.db` | `ctx.storage` | Survit à la désinstallation |
| Secrets | `data/plugins/<id>/secrets.enc` | `ctx.secrets` (DEC-V25) | Survit à la désinstallation |
| Données temporaires | `data/plugins/<id>/tmp/` | `ctx.storage.tmp` | Purgeables à tout moment |
| Logs | `logs/plugins/<id>/` | Écrits via `ctx.logger` | Rotation |

Règle d'or : **le dossier du plugin est jetable** (on peut le remplacer, le mettre à jour, le supprimer) ; **l'espace de données est durable**. Un plugin qui écrit de l'état dans son propre dossier crée un défaut d'architecture (données perdues à la mise à jour).

## 5. Ce qu'un plugin peut exposer

Chaque type d'exposition est la **réalisation d'un contrat standardisé** : le plugin fournit une capability qui met en œuvre un contrat reconnu d'Orbit ([11§1.1](11-capability-system.md)).

| Type de capacité | Enregistrement | Exposition |
|---|---|---|
| Endpoints API | `ctx.api.register(...)` | Route sous `/api/plugins/<id>/…` via l'ApiGateway (10) |
| Outils | `ctx.tools.register(...)` | ToolRegistry, invocables par les plugins autorisés et via MCP (14) |
| Outils MCP, ressources, prompts | `ctx.mcp.register_*` | McpGateway, visibles des clients MCP (13) |
| Événements | `ctx.events.publish(...)` | EventBus, consommables par les plugins autorisés (03§5) |
| Vues UI | `ctx.ui.register_view(...)` | Navigation d'Orbit, conformément au design system (PLUGIN-NAV-*) |
| Capacités génériques | `ctx.capabilities.expose(...)` | CapabilityRegistry, invocables par les plugins autorisés (11) |

Les quatre premiers types sont des **types de capacité standards** — des familles de contrats génériques du Core, pas des cas particuliers. Un nouveau type d'interface (ex. « hooks de ligne de commande », « webhooks sortants ») s'ajoute comme un nouveau contrat technique générique dans le SDK, sans modifier le mécanisme (ARCH-005). Un plugin peut aussi réaliser des **contrats fonctionnels** via des capacités génériques (11) ; plusieurs plugins peuvent réaliser le même contrat, le consommateur ne dépendant pas de leur identité (ARCH-009).

## 6. Ce qu'un plugin consomme

Un plugin ne consomme jamais un fournisseur directement : toute consommation — service du Core (configuration, stockage, journalisation, événements), outils du catalogue, capacités d'autres plugins, serveurs MCP externes — s'adresse à un **contrat d'interface standardisé** (ARCH-009, [11§1.1](11-capability-system.md)). Le Core met en relation la demande avec les capacités compatibles, applique les autorisations (ARCH-004) et achemine les échanges ; pour les contrats techniques, le Core est le fournisseur par défaut, que tout plugin réalisant le même contrat peut remplacer (OQ-13). Toujours après autorisation (ARCH-004) et toujours via le SDK (ARCH-002).

Diagramme des dépendances autorisées :

```mermaid
flowchart TD
    P["Plugin"] -->|"uniquement"| SDK["Orbit SDK (contrats publics)"]
    SDK --> Core["Core (implémentation interne, opaque)"]
    P -.->|"INTERDIT (ARCH-002)"| Core
    P -.->|"INTERDIT (ARCH-003, PLUGIN-ARCH-001)"| P2["Autre plugin"]
    P -->|"via Capability/Tool/MCP registries"| Core
```

## 7. Cycle de vie — vue d'ensemble

Le détail (états, transitions, erreurs, compensation) est dans [06-plugin-lifecycle.md](06-plugin-lifecycle.md). Ce que le plugin doit retenir :

1. `create_plugin()` est appelé une fois (Load).
2. `on_initialize` : enregistrements uniquement — rapide, pas de travail utile.
3. `on_start` : démarrage du travail — peut être long mais doit se terminer.
4. `on_pause` / `on_resume` : suspension sans destruction.
5. `on_stop` : arrêt propre, obligatoirement idempotent.
6. Après Destroy, l'instance est abandonnée ; le dossier peut disparaître (Unload/Uninstall).

## 8. Exemples de profils de plugins

| Profil | Expose | Consomme | Mode d'exécution |
|---|---|---|---|
| Connecteur (GitHub) | API, outils, événements | HTTP sortant, stockage | In-process |
| Automatisation (workflow) | Capacités métier, API | Outils, capacités d'autres plugins | In-process |
| Pont MCP | Outils/ressources/prompts MCP | Serveurs MCP externes | In-process ou subprocess |
| Traitement lourd (IA, données) | API, outils | Stockage, GPU/librairies lourdes | Subprocess + venv (DEC-V03/V04) |
| Outil natif (fourni par le Core) | Outils | — | In-process, fournisseur virtuel `core` (DEC-P12) |

## 9. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| STRUCT-001 | Plugin autoportant, hors données persistantes | MUST | PROPOSED |
| STRUCT-002 | `.orbit/` réservé au Core | MUST | PROPOSED |
| STRUCT-003 | Ressources lues via le SDK, pas par chemin absolu | SHOULD | PROPOSED |
| PLUGIN-CLS-001 | Une seule instance par plugin | MUST | PROPOSED |
| PLUGIN-CLS-002 | Callbacks de cycle de vie idempotents et bornés | MUST | PROPOSED |
| PLUGIN-CLS-003 | Aucune dépendance à un autre plugin | MUST | VALIDATED |
| PLUGIN-CLS-004 | Threads/processus démarrés dans on_start, arrêtés dans on_stop | MUST | PROPOSED |
| PLUGIN-CLS-005 | Pas d'effet de bord à l'import | SHOULD | PROPOSED |
| PLUGIN-CONSO-001 | Toute consommation s'adresse à un contrat d'interface, jamais à l'identité d'un fournisseur | MUST | PROPOSED (ARCH-009) |
