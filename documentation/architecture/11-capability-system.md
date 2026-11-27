# 11 — Système de capacités et interopérabilité entre plugins

## 1. Le modèle à trois registres

Trois registres distincts, trois questions différentes (VALIDATED — DEC-V13) :

```mermaid
flowchart LR
    subgraph Registres
        PR["PluginRegistry\nQui existe ?\n(installation, état)"]
        CR["CapabilityRegistry\nQu'est-ce qui est exposé ?\n(par qui, quelle version)"]
        AR["AuthorizationRegistry\nQui a le droit d'utiliser quoi ?\n(grants persistantes)"]
    end
    C["Plugin consommateur"] -->|"découvre"| CR
    C -->|"demande l'accès"| U["Utilisateur"]
    U -->|"accorde / révoque"| AR
    C -->|"invoque (check à chaque fois)"| AR
    AR -->|"décision + audit"| AUD["AuditLog"]
    F["Plugin fournisseur"] -->|"enregistre (à l'activation)"| CR
```

| Registre | Question | Contenu | Persistance |
|---|---|---|---|
| **PluginRegistry** | Qui existe ? | Plugins installés : identité, version, état, mode d'exécution | SQLite interne (DEC-P09) |
| **CapabilityRegistry** | Qu'est-ce qui est exposé ? | Capacités actives : fournisseur, type, version, contrat (schéma), disponibilité | SQLite interne (et reconstruite à chaque activation) |
| **AuthorizationRegistry** | Qui peut utiliser quoi ? | Grants : consommateur × fournisseur × capacité × portée, avec état actif/révoqué | SQLite interne, révocable immédiatement |

Propriété clé : **les registres de capacités et d'autorisations sont découplés**. Une capacité peut exister sans être autorisée à personne ; une grant peut survivre (suspendue) à une désinstallation (08§6).

## 2. Définition d'une capacité

Une **capacité** est toute fonctionnalité explicitement exposée par un fournisseur et invocable par un consommateur autorisé, via le Core :

| Type (`kind`) | Contrat | Exemple |
|---|---|---|
| `api` | Route HTTP + schémas requête/réponse (10) | `api:github-connector:pulls@1` |
| `tool` | Définition d'outil + schéma d'entrée/sortie (14) | `tool:github-connector:github.list-prs` |
| `mcp` | Interface MCP (tools/resources/prompts, 13) | `mcp:github-connector:github-mcp` |
| `event` | Type(s) d'événements publiés/souscrits (03§5) | `event:publish:github-connector.*` |
| `generic` | Schéma de payload + handler, tout le reste (extension) | `generic:workflow-registry:register-flow@2` |

Référence canonique d'une capacité (`CapabilityRef`) :

```text
<kind>:<provider-id>:<name>@<major-version>
```

- La **version majeure** fait partie de l'identité : v1 et v2 sont deux capacités distinctes (18§4).
- Le type `generic` est la soupape d'extensibilité : un nouveau besoin d'interopérabilité (ex. « registre de workflows ») est une capacité générique avec schéma, **pas** une modification du Core (ARCH-005).

Contrat d'une capacité générique (pseudo-code) :

```python
CapabilityDefinition(
    kind="generic",
    name="pr-feed",
    version="2.0.0",
    input_schema=PrFeedQuery,      # pydantic / JSON Schema
    output_schema=PrFeedPage,
    idempotent=True,               # indication de sécurité pour les retries
    description="...",             # montrée à l'utilisateur pour la demande d'accès
)
```

## 3. Découverte (≠ autorisation, ARCH-004)

```python
# Côté consommateur (SDK, 07§3.7)
offers = ctx.capabilities.discover(kind="generic")
# → liste TOUTES les capacités actives, y compris celles dont je n'ai pas le droit.
# Chaque entrée expose : ref, fournisseur, description, schémas, état d'autorisation
# (authorized / not_authorized / pending_request) — la découverte est un droit de lecture
# volontairement large : elle sert à construire la demande d'accès.
```

Règles :

- **CAP-001 (MUST)** — La découverte liste les capacités actives **et** leur statut d'autorisation pour l'appelant ; invoquer une capacité non autorisée échoue avec `PermissionDenied`.
- **CAP-002 (MUST)** — La découverte ne divulgue pas les schémas de données internes des fournisseurs au-delà du contrat déclaré.

## 4. Demande d'accès et autorisation

```mermaid
sequenceDiagram
    participant C as Plugin consommateur
    participant CR as CapabilityRegistry
    participant U as Utilisateur (UI)
    participant AR as AuthorizationRegistry
    participant F as Plugin fournisseur

    C->>CR: discover(kind=generic)
    CR-->>C: pr-feed@2 (not_authorized)
    C->>AR: request_access(pr-feed@2, reason="Suivi des PR")
    AR->>U: demande d'accès (notification UI)
    alt accordé
        U->>AR: grant(consumer, provider, capability, scope)
        AR-->>C: accès accordé (événement)
        C->>AR: invoke(pr-feed@2, payload)
        AR->>AR: check (à chaque invocation) + audit
        AR->>F: handler(payload) via proxy
        F-->>C: résultat
    else refusé
        U->>AR: refus (journalisé)
        AR-->>C: not_authorized (état consultable)
    end
```

- **CAP-003 (MUST)** — La demande d'accès est **asynchrone et non bloquante** : le consommateur continue de fonctionner en mode dégradé tant que l'utilisateur n'a pas répondu.
- **CAP-004 (MUST)** — L'accord est une décision utilisateur (ou administrateur), jamais automatique par défaut ; la politique de pré-autorisation (ex. « outils natifs auto-autorisés ») est configurable (12§3).

## 5. Invocation

- Toute invocation traverse : identification → `check()` → encadrement (timeout, quota) → audit → proxy du fournisseur → handler ([03§4](03-core-components.md)).
- Le résultat d'erreur normalisé est celui du SDK (07§7) : `PermissionDenied`, `CapabilityNotFound`, `CapabilityUnavailable` (fournisseur paused/stopping), `OperationTimeout`, `QuotaExceeded`.
- Les payloads sont validés contre les schémas déclarés **des deux côtés** (entrée par le fournisseur, sortie par le consommateur s'il a déclaré un schéma).

## 6. Vivacité (liveness) et révocabilité

| Événement | Effet immédiat |
|---|---|
| Révocation d'une grant | La prochaine invocation échoue (`PermissionDenied`) — aucune vérification mise en cache au-delà de l'invocation (DEC-V12) |
| Fournisseur arrêté (Stop) | Capacités retirées du registre avant `on_stop` (LC-006) → `CapabilityUnavailable` pour les consommateurs |
| Fournisseur en Pause | `CapabilityUnavailable` avec cause `paused` |
| Mise à jour du fournisseur | Capacité retirée puis ré-enregistrée ; le consommateur voit brièvement `CapabilityUnavailable` (UPDATE-001) |
| Désinstallation du fournisseur | Capacités disparues ; les grants **suspendues** sont conservées et se réactivent à la réinstallation (après confirmation) |

**CAP-005 (MUST)** — Aucun consommateur ne met en cache une décision d'autorisation au-delà de la durée de son invocation. Le SDK n'offre d'ailleurs que `is_authorized()` (consultation), jamais de token long-lived.

## 7. Ce que ce modèle interdit

- Import direct entre plugins (ARCH-003) : impossible par construction — les modules des plugins sont isolés par espace de nommage et le SDK n'expose aucune référence croisée.
- Accès à l'état interne d'un autre plugin : une capacité est une fonction, pas un objet partagé.
- « Wall-of-glass » assumé : un consommateur **voit** toutes les capacités (nécessaire pour demander l'accès) mais ne peut **exécuter** que les siennes.

## 8. Scénario de bout en bout

« Un plugin *ci-monitor* veut lister les PR via *github-connector* » :

1. `ci-monitor` découvre `generic:github-connector:pr-feed@2` (non autorisé).
2. Il affiche dans son UI : « Accès aux PR requis — [Demander l'accès] ».
3. L'utilisateur accorde la grant (par capacité, révocable à tout moment).
4. `ci-monitor` invoque, le Core autorise, journalise, route.
5. L'utilisateur révoque : la prochaine invocation échoue ; `ci-monitor` retombe en mode dégradé propre.
6. *github-connector* est mis à jour (v1.5) : capacité inchangée (`@2`), aucune action requise côté `ci-monitor`.

## 9. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| CAP-001 | Découverte liste tout ; invocation filtrée par autorisation | MUST | VALIDATED |
| CAP-002 | La découverte ne divulgue que les contrats déclarés | MUST | PROPOSED |
| CAP-003 | Demande d'accès asynchrone, non bloquante | MUST | PROPOSED |
| CAP-004 | L'accord est une décision utilisateur explicite | MUST | PROPOSED |
| CAP-005 | Aucune décision d'autorisation mise en cache au-delà de l'invocation | MUST | VALIDATED |
| CAP-006 | Une capacité a un fournisseur unique, un type, une version majeure | MUST | PROPOSED |
