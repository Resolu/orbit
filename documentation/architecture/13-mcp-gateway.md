# 13 — MCP Gateway

## 1. Position de MCP dans l'architecture (VALIDATED — DEC-V14, DEC-V15)

MCP est une **interface standardisée** vers l'extérieur ; le système de capacités ([11](11-capability-system.md)) est le **mécanisme général** d'exposition interne. Le McpGateway est un **adaptateur** entre les deux mondes :

```mermaid
flowchart TB
    subgraph Externe
        MC["Clients MCP\n(Claude, IDE, agents)"]
        EXT["Serveurs MCP externes\n(GitHub MCP, Drive…)"]
    end
    subgraph Orbit
        MG["McpGateway"]
        CR["CapabilityRegistry"]
        AR["AuthorizationRegistry"]
        subgraph Plugins
            P1["Plugin A\n(outils MCP exposés)"]
            P2["Plugin B\n(consomme MCP externe)"]
        end
    end
    MC <--> MG
    EXT <--> P2
    MG <--> P1
    MG --> AR
    MG --> CR
```

Règle de non-duplication : le McpGateway **n'invente pas** un second modèle d'autorisation. Une capacité exposée via MCP est d'abord une capacité Orbit (11) ; le gateway mappe MCP dessus et applique les mêmes grants.

**Alignement avec les contrats d'interface (VALIDATED — DEC-P13)** : MCP illustre déjà le principe à l'échelle externe — une interface standardisée, consommée sans connaître l'implémentation. Dans le modèle par contrats ([11§1.1](11-capability-system.md)), l'exposition et la consommation MCP sont relues conceptuellement comme la réalisation et la consommation de contrats ; le McpGateway reste un adaptateur et les autorisations restent celles du Capability System. Le détail de cet alignement — notamment la question de savoir si les clients MCP externes s'adressent eux-mêmes à des contrats — est une évolution ultérieure (OQ-15, DEC-V32).

## 2. Responsabilités du McpGateway (VALIDATED)

| Responsabilité | Mécanisme |
|---|---|
| Enregistrement | Outils/ressources/prompts déclarés par les plugins en Initialize (via `ctx.mcp`), rapprochés du manifeste (MANIFEST-001) |
| Découverte | Agrégation `tools/list`, `resources/list`, `prompts/list` de tous les plugins actifs, filtrée par autorisation du client |
| Routage | Résolution `server-name` → plugin fournisseur → invocation proxy → réponse |
| Authentification | §6 (clients MCP externes) |
| Autorisations | AuthorizationRegistry : principal `mcp-client:<nom>` ou `plugin:<id>` × capacité `mcp:…` ou `tool:…` |
| Gestion des connexions | Transport stdio (serveur local) et HTTP/SSE (serveur distant) ; sessions, reconnexion, arrêt propre |
| Erreurs | Mapping des erreurs MCP ↔ codes canoniques Orbit (10§9) |
| Logs | Chaque requête MCP journalisée ; invocations auditées (12§7) |

## 3. Orbit comme serveur MCP (exposition)

### 3.1 Transports (PROPOSED)

| Transport | Usage | Statut |
|---|---|---|
| **stdio** | Lancement d'Orbit comme serveur MCP local par un client (Claude Desktop…) | PROPOSED v1 |
| **Streamable HTTP / SSE** | Serveur MCP distant (Orbit déployé), avec authentification | PROPOSED, post-v1 (dépend OQ-05) |

Implémentation : SDK MCP officiel Python (`mcp`) sur l'ASGI du serveur central (DEC-P01) — un seul serveur HTTP, GLOB-001.

### 3.2 Surface exposée

Chaque plugin peut déclarer (manifeste `capabilities: [{kind: mcp, name: …}]` + enregistrement en Initialize) :

- **Tools** — mappés sur des outils du ToolRegistry (14) : une fonction typée, un schéma d'entrée.
- **Resources** — données lisibles (URI `orbit://plugins/<id>/…`), schéma de contenu déclaré.
- **Prompts** — gabarits de prompts paramétrés.

Un plugin **n'ouvre jamais** sa propre session serveur MCP : tout est agrégé derrière l'identité MCP unique d'Orbit (`orbit-mcp`).

### 3.3 Flux : un client MCP invoque un outil de plugin

```mermaid
sequenceDiagram
    participant M as Client MCP
    participant MG as McpGateway
    participant AR as AuthorizationRegistry
    participant PX as Proxy SDK
    participant P as Plugin

    M->>MG: tools/list
    MG->>AR: capacités autorisées pour mcp-client:X
    MG-->>M: liste filtrée (outils des plugins actifs autorisés)
    M->>MG: tools/call "github-connector.list-prs"
    MG->>MG: auth + résolution → plugin github-connector
    MG->>AR: check(mcp-client:X, tool:github-connector:github.list-prs@1)
    AR-->>MG: allow + audit
    MG->>PX: invoke(args, timeout)
    PX->>P: handler
    P-->>M: résultat (via MG), format MCP
```

## 4. Orbit comme client MCP (consommation)

Un plugin peut **consommer des serveurs MCP externes** :

```python
# 07§3.8
session = await ctx.mcp.connect_external(McpServerSpec(
    name="github-mcp",
    transport="stdio",              # ou "http"
    command=["npx", "-y", "@modelcontextprotocol/server-github"],
    env={"GITHUB_TOKEN": ctx.secrets.get("github_token")},   # DEC-V25
))
tools = await session.list_tools()
result = await session.call_tool("create_issue", {...})
```

Points de conception :

- **MCP-CONS-001 (MUST)** — La connexion à un serveur externe nécessite l'autorisation `mcp:consume:external` (ou `mcp:consume:<serveur>`), vérifiée à chaque connexion **et** à chaque appel si la politique l'exige.
- **MCP-CONS-002 (MUST)** — Le processus du serveur MCP externe appartient à la **session du plugin consommateur** : arrêté au Stop du plugin, jamais partagé entre plugins (chaque plugin a ses propres connexions et secrets).
- **MCP-CONS-003 (SHOULD)** — Les secrets ne transitent pas par le manifeste ni la configuration : `ctx.secrets` (DEC-V25).
- **MCP-CONS-004 (MUST)** — Un serveur MCP externe est du **code tiers non approuvé** : lancé dans un processus séparé, avec rlimits (16§6) ; son comportement est considéré comme non fiable (17§5).

## 5. Plugins ↔ plugins via MCP

Un plugin peut découvrir les capacités MCP d'autres plugins (`ctx.mcp.discover_plugins()`). Deux chemins d'invocation sont possibles et équivalents en autorisation :

1. **Direct (recommandé)** : invoquer la capacité sous-jacente via `ctx.capabilities.invoke` (chemin court, 11§5).
2. **Via MCP** : passer par le McpGateway en tant que client MCP — utile pour tester la surface exacte vue de l'extérieur.

Dans les deux cas, la grant est sur la même capacité et l'audit est identique : MCP n'est qu'une interface, pas un canal privilégié.

## 6. Authentification des clients MCP

| Client | Méthode (PROPOSED — OQ-05) |
|---|---|
| Local (stdio) | Confiance loopback : le client est le processus lancé par l'utilisateur ; l'autorisation reste par outil (refus par défaut) |
| Distant (HTTP/SSE) | Jeton par client, révocable ; TLS si exposition réseau |

Chaque client MCP est un principal (`mcp-client:<nom>`) avec ses propres grants : deux clients voient des listes d'outils différentes.

## 7. Erreurs MCP ↔ codes Orbit

| Erreur MCP | Code Orbit | Note |
|---|---|---|
| `MethodNotFound` | `NOT_FOUND` | outil/ressource inconnu |
| `InvalidParams` | `VALIDATION_FAILED` | schéma non respecté |
| Timeout interne | `TIMEOUT` (codé `INTERNAL` côté MCP) | le timeout Orbit est masqué |
| Plugin arrêté/paused | `INTERNAL` + message `CAPABILITY_UNAVAILABLE` | état explicité dans le message |
| Permission refusée | `INTERNAL` + `PERMISSION_DENIED` | le refus est **journalisé**, jamais silencieux |

## 8. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| MCP-001 | Le McpGateway est un adaptateur, pas un second modèle d'autorisation | MUST | PROPOSED |
| MCP-002 | Un plugin n'héberge jamais son propre serveur MCP | MUST | VALIDATED |
| MCP-CONS-001 | Autorisation pour consommer MCP externe, vérifiée à chaque usage | MUST | PROPOSED |
| MCP-CONS-002 | Processus MCP externe lié à la session du plugin consommateur | MUST | PROPOSED |
| MCP-CONS-004 | Serveur MCP externe = code non fiable, processus séparé | MUST | PROPOSED |
| MCP-AUTH-001 | Chaque client MCP est un principal avec refus par défaut | MUST | PROPOSED |
