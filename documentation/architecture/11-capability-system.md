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

### 1.1 La couche des contrats d'interface (VALIDATED — DEC-P13, ARCH-009)

Le modèle ci-dessus décrit **qui expose quoi et qui peut l'utiliser**. Le principe des contrats d'interface ajoute une couche conceptuelle au-dessus, qui décrit **comment une fonctionnalité est demandée et fournie** :

| Notion | Définition |
|---|---|
| **Contrat d'interface** | Convention standardisée décrivant une fonctionnalité, indépendamment de toute implémentation. Une convention commune qui n'appartient à aucun plugin, ni au Core au titre du métier. |
| **Capability** | Fonctionnalité concrète exposée dans Orbit par un fournisseur, qui **réalise** un contrat. |
| **Provider** | Plugin — ou composant du Core — qui fournit une capability. |
| **Consumer** | Plugin qui demande à utiliser une fonctionnalité. Il s'adresse au **contrat**, jamais à l'identité d'un fournisseur. |

**Un contrat n'est pas une capability.** Le contrat définit la convention commune ; la capability est une fonctionnalité effectivement proposée par un fournisseur. Ne pas les confondre est la condition de la substitution de fournisseurs.

Relations et règles :

- **CAP-007 (MUST)** — Toute consommation de fonctionnalité — service du Core, capacité inter-plugins, outil, MCP — s'adresse à un contrat d'interface, jamais directement à l'identité d'un fournisseur.
- **CAP-008 (MUST)** — Plusieurs fournisseurs peuvent réaliser un même contrat ; le remplacement d'un fournisseur ne nécessite aucune modification du consommateur tant que le contrat reste compatible.
- **CAP-009 (MUST)** — L'intermédiation (découverte, mise en relation, acheminement) et l'application des permissions sont du ressort exclusif du Core ; la vérification d'autorisation reste effectuée, à chaque invocation, sur la capacité concrète invoquée (ARCH-004, 12).

Deux catégories de contrats, **complémentaires** (exemples purement illustratifs — aucun contrat n'est défini à ce stade, OQ-11/OQ-12) :

| Catégorie | Nature | Exemples illustratifs |
|---|---|---|
| **Contrats techniques génériques** | Interfaces transverses, indépendantes d'un domaine métier | stockage, journalisation, communication HTTP, gestion des événements, accès au système de fichiers |
| **Contrats fonctionnels** | Fonctionnalités plus spécifiques, potentiellement liées à un domaine métier | notifications, authentification, inférence IA, gestion de dépôts Git, messagerie |

Le Core est le **fournisseur par défaut des contrats techniques génériques** : stockage, événements, journalisation ou outils natifs sont des mécanismes, pas du métier (ARCH-001, 01§2.2). Un plugin peut fournir un fournisseur alternatif réalisant le même contrat ; la sélection et la substitution sont à la charge de l'utilisateur par consommation, avec des politiques optionnelles pour l'automatisation (OQ-13, DEC-V30) ; le mécanisme technique de résolution reste à définir en conception. La granularité des grants est **tranchée** (DEC-V31, tranche OQ-14) : **grant par contrat**, avec notification/confirmation utilisateur à la substitution de fournisseur ; la vérification d'autorisation reste effectuée, à chaque invocation, sur la capacité concrète invoquée (CAP-009). Les contrats fonctionnels sont réalisés par des plugins ; les mécanismes Core qui portent déjà certaines de ces fonctionnalités (ex. notifications) pourront être relus comme fournisseurs par défaut de leurs contrats. Les types de capacité existants (`api`, `tool`, `mcp`, `event`, `generic`) sont des **familles de contrats standardisés** déjà présentes dans l'architecture : cette couche ne remet pas en cause le modèle à trois registres, elle le généralise.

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

**Évolution conceptuelle (VALIDATED — DEC-P13)** : la référence ci-dessus identifie une **capacité concrète**, fournisseur inclus — c'est l'identité interne utilisée par le Core pour router, autoriser et auditer. Dans le modèle par contrats (§1.1), le **consommateur s'adresse au contrat**, pas à cette référence : le Core résout ensuite la capacité effectivement invoquée. La forme exacte de l'adressage par contrat et sa coexistence avec la référence actuelle restent à définir (gouvernance tranchée : OQ-11/DEC-V29 ; format : OQ-12, différée à une conception dédiée). La vérification d'autorisation reste effectuée, à chaque invocation, sur la capacité concrète (CAP-009).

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

Dans le modèle par contrats (VALIDATED — DEC-P13), la découverte s'adressera à un contrat (« quelles capacités réalisent ce contrat ? ») en complément de la découverte par type ; l'évolution de la forme de découverte est une décision ultérieure (OQ-12).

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
- S'adresser directement à un fournisseur (ARCH-009, CAP-007) : un consommateur référence un contrat ; la résolution du fournisseur appartient au Core.
- « Wall-of-glass » assumé : un consommateur **voit** toutes les capacités (nécessaire pour demander l'accès) mais ne peut **exécuter** que les siennes.

## 8. Scénario de bout en bout

« Un plugin *ci-monitor* veut lister les PR via *github-connector* » :

1. `ci-monitor` découvre `generic:github-connector:pr-feed@2` (non autorisé).
2. Il affiche dans son UI : « Accès aux PR requis — [Demander l'accès] ».
3. L'utilisateur accorde la grant (par capacité, révocable à tout moment).
4. `ci-monitor` invoque, le Core autorise, journalise, route.
5. L'utilisateur révoque : la prochaine invocation échoue ; `ci-monitor` retombe en mode dégradé propre.
6. *github-connector* est mis à jour (v1.5) : capacité inchangée (`@2`), aucune action requise côté `ci-monitor`.

Dans le modèle par contrats (VALIDATED — DEC-P13), l'étape 1 s'adresse au contrat (« quelles capacités réalisent le contrat de flux de PR ? ») plutôt qu'à la capacité nominative ; si un autre plugin réalise le même contrat, `ci-monitor` peut basculer vers lui sans modification (CAP-008), sous réserve des autorisations (CAP-009). La suite — demande d'accès, invocation, audit, révocation — est inchangée.

## 9. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| CAP-001 | Découverte liste tout ; invocation filtrée par autorisation | MUST | VALIDATED |
| CAP-002 | La découverte ne divulgue que les contrats déclarés | MUST | PROPOSED |
| CAP-003 | Demande d'accès asynchrone, non bloquante | MUST | PROPOSED |
| CAP-004 | L'accord est une décision utilisateur explicite | MUST | PROPOSED |
| CAP-005 | Aucune décision d'autorisation mise en cache au-delà de l'invocation | MUST | VALIDATED |
| CAP-006 | Une capacité a un fournisseur unique, un type, une version majeure | MUST | PROPOSED |
| CAP-007 | Toute consommation s'adresse à un contrat, jamais à l'identité d'un fournisseur | MUST | PROPOSED (ARCH-009) |
| CAP-008 | Plusieurs fournisseurs peuvent réaliser un même contrat ; substitution sans modification du consommateur si le contrat reste compatible | MUST | PROPOSED |
| CAP-009 | L'autorisation est vérifiée à chaque invocation sur la capacité concrète invoquée | MUST | PROPOSED |
