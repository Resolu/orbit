# 14 — Système d'outils communs

## 1. Rôle

Le système d'outils fournit un **catalogue de fonctions réutilisables** invocables par les plugins (et, via MCP, par les clients extérieurs). Il répond au mandat §12 (VALIDATED — DEC-V16) : outils natifs fournis par le Core, outils fournis par les plugins, activation par plugin, vérification à chaque usage.

Décision structurante (VALIDATED — DEC-P12) : **un outil natif est un outil comme les autres**, fourni par le fournisseur virtuel `core` et enregistré dans le même ToolRegistry. Aucun chemin de code privilégié : les plugins d'Orbit — et le Core lui-même pour l'UI — passent par le même contrat. Conséquence : extraire plus tard un outil natif en plugin ne change rien au mécanisme.

**Lecture par contrats (VALIDATED — DEC-P13)** : chaque outil réalise un contrat technique standardisé ; le fournisseur virtuel `core` n'est pas une exception mais le **cas général** du Core fournisseur par défaut des contrats techniques ([11§1.1](11-capability-system.md)). Un plugin peut fournir un outil réalisant le même contrat qu'un outil natif ; la sélection et la substitution relèvent du choix utilisateur par consommation (OQ-13, DEC-V30).

## 2. Interface commune d'un outil

```python
# Contrat conceptuel — orbit.sdk.tools
class ToolDefinition:
    name: str                    # unique dans l'espace du fournisseur : "github.list-prs"
    provider: str                # "core" ou plugin-id (attribué par le Core)
    version: str                 # SemVer
    description: str             # montrée à l'utilisateur (autorisations, MCP)
    input_schema: Schema         # pydantic / JSON Schema — obligatoire
    output_schema: Schema        # recommandé
    idempotent: bool             # safety hint pour les retries
    risk: Literal["safe", "effectful", "dangerous"]
                                 # safe: lecture ; effectful: écrit ;
                                 # dangerous: système (shell, écriture hors sandbox)
    audited: bool                # forcé à True si risk == "dangerous"
    timeout_default: float

class ToolHandler(Protocol):
    async def __call__(self, args: dict, call: ToolCallContext) -> ToolResult: ...
```

- **TOOL-001 (MUST)** — Un outil a un schéma d'entrée ; l'invocation est rejetée avant d'atteindre le handler si le schéma n'est pas respecté (défense en profondeur, 17§4).
- **TOOL-002 (MUST)** — Un outil déclarant `risk: "dangerous"` est automatiquement `audited` (12§7) et toujours soumis à autorisation explicite par consommateur.

## 3. ToolRegistry et ToolManager

```mermaid
flowchart LR
    subgraph Fournisseurs
        C["core\n(outils natifs)"]
        P1["Plugin A"]
        P2["Plugin B"]
    end
    TR["ToolRegistry\ninventaire : nom, schéma, version,\nfournisseur, statut (actif/retiré)"]
    TM["ToolManager\nactivation par plugin,\nautorisation, invocation, quotas"]
    AR["AuthorizationRegistry"]
    AUD["AuditLog"]
    Fournisseurs -->|"register (Initialize)"| TR
    TR --> TM
    TM -->|"check() à chaque invocation"| AR
    TM --> AUD
    CONSO["Plugins consommateurs\n+ clients MCP"] --> TM
```

| Composant | Responsabilité |
|---|---|
| **ToolRegistry** (inventaire) | Liste des outils disponibles, leurs contrats et versions ; retrait des outils d'un fournisseur à son arrêt (LC-006) |
| **ToolManager** (accès) | Activation/désactivation par plugin, vérification d'autorisation à chaque invocation, quotas, audit, exécution encadrée (timeout, schéma) |

## 4. Cycle de vie d'un outil

| Étape | Détail |
|---|---|
| Enregistrement | Pendant l'Initialize du fournisseur ; rapproché du manifeste (MANIFEST-001) ; la disponibilité suit celle du fournisseur |
| Découverte | `ctx.tools.discover()` → tous les outils actifs + statut d'autorisation pour l'appelant (découverte ≠ droit, ARCH-004) |
| Activation pour un plugin | Décision utilisateur (ou politique) : le plugin **déclare ses outils recommandés** dans le manifeste (`recommends.tools`), l'UI propose l'activation en un écran à l'installation |
| Invocation | check → validation schéma → timeout → exécution → audit |
| Désactivation | La prochaine invocation échoue `PermissionDenied` ; aucune session résiduelle |
| Retrait | Fournisseur arrêté/désinstallé → outil retiré du registre → `CapabilityNotFound` pour les appelants |

## 5. Activation et permissions (résumé — détail 12)

- **TOOL-003 (MUST)** — Un outil disponible dans Orbit n'est pas actif pour tous les plugins : activation par (plugin consommateur, outil), révocable immédiatement, vérifiée à chaque invocation.
- **TOOL-004 (MUST)** — Un outil de plugin A peut être mis à disposition du plugin B : le fournisseur est `plugin:A`, le consommateur `plugin:B`, la même chaîne d'autorisation que pour toute capacité (11).
- Les outils natifs suivent la même mécanique avec `provider = core` ; la politique par défaut (12§3) n'auto-autorise que les outils `risk: "safe"` les plus triviaux.

## 6. Outils natifs — périmètre v1 (VALIDATED — DEC-V27, ex-OQ-09)

Catégories suggérées par le mandat (non limitatif) :

| Catégorie | Exemples | Risque par défaut |
|---|---|---|
| Fichiers | lecture/écriture/renommage (rootés dans `data/` et répertoires autorisés) | effectful / dangerous |
| Données | JSON, XML, CSV : parse, sérialisation, requêtes | safe |
| HTTP | requêtes sortantes (fetch/download) | effectful |
| Compression | zip/tar | effectful |
| Système | infos système, dates/conversions | safe |
| Exécution | exécution de commandes | **dangerous** — interdite par défaut, autorisation explicite + audit systématique + rlimits |

Périmètre v1 (DEC-V27) : niveau moyen — dates, données structurées (JSON/CSV/XML), infos système, HTTP sortant, fichiers (sandboxés sur `data/` et répertoires autorisés), compression. L'exécution de commandes n'est pas incluse en v1 ; elle restera un outil `dangerous` (autorisation explicite + audit) le jour où elle est introduite. Chaque outil dispose de trois niveaux d'autorisation : refusé / approbation utilisateur à chaque accès / auto-accepté (DEC-V27).

Contrainte de neutralité : le Core fournit les outils natifs comme **fournisseur virtuel**, mais leur *implémentation* pourrait résider dans un plugin interne livré avec Orbit — la frontière Core/métier reste nette (ARCH-001, 01§2.2).

## 7. Flux d'invocation

```mermaid
sequenceDiagram
    participant C as Plugin consommateur
    participant TM as ToolManager
    participant AR as AuthorizationRegistry
    participant H as Handler de l'outil
    participant AUD as AuditLog

    C->>TM: invoke("core.http-request", args, timeout=10s)
    TM->>AR: check(plugin:C, tool:core.http-request@1)
    alt refusé
        AR-->>C: PermissionDenied (audit: refus)
    else autorisé
        TM->>TM: validation du schéma d'entrée
        TM->>H: handler(args, ctx) [timeout]
        H-->>TM: ToolResult
        TM->>AUD: accès journalisé (durée, taille)
        TM-->>C: ToolResult
    end
```

## 8. Erreurs

| Erreur | Cause | Code SDK |
|---|---|---|
| Outil inconnu ou retiré | Fournisseur arrêté | `CapabilityNotFound` |
| Outil désactivé pour l'appelant | Grant absente/révoquée | `PermissionDenied` |
| Schéma d'entrée invalide | Appelant en erreur | `ValidationFailed` |
| Timeout | Handler trop lent | `OperationTimeout` |
| Handler en exception | Bug fournisseur | `ToolError` (message contenu, détail en logs) |
| Quota | Débit excessif | `QuotaExceeded` |

## 9. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| TOOL-001 | Schéma d'entrée obligatoire, validé avant le handler | MUST | PROPOSED |
| TOOL-002 | Outil `dangerous` ⇒ audit forcé + autorisation explicite | MUST | PROPOSED |
| TOOL-003 | Activation par plugin, révocable, vérifiée à chaque invocation | MUST | VALIDATED |
| TOOL-004 | Outils de plugin partageables avec d'autres plugins via la même chaîne d'autorisation | MUST | VALIDATED |
| TOOL-005 | Outils natifs = fournisseur virtuel `core`, même contrat | MUST | PROPOSED |
| TOOL-006 | Disponibilité d'un outil alignée sur le cycle de vie de son fournisseur | MUST | PROPOSED |
