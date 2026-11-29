# Conception des contrats d'interface et de la résolution multi-fournisseurs — Orbit

**Produit par** : prompt 00-04 · **Date** : 2026-11-29 · **Statut** : PROPOSED (validation humaine requise)
**Répond à** : OQ-12 (format des contrats, DIFFÉRÉE) et OQ-13/DEC-V30 (mécanisme de résolution multi-fournisseurs)
**Autorité décisionnelle** : [`decisions-journal.md`](decisions-journal.md) — ce document ne tranche aucune décision nouvelle : il conçoit dans le cadre des décisions DEC-P13/ARCH-009, DEC-V29, DEC-V30, DEC-V31, DEC-V32, DEC-P10/18 §2.2. Tout point non couvert par une décision figure en §11 (questions ouvertes).

---

## 1. Contexte et objectifs

Le principe des contrats d'interface (DEC-P13, ARCH-009, P10) impose que toute consommation de fonctionnalité — services du Core, capacités inter-plugins, outils, MCP — s'adresse à un **contrat standardisé**, jamais à l'identité d'un fournisseur ; le Core assure l'intermédiation (découverte, mise en relation, permissions). La documentation de référence ([arch. 11 §1.1](../../documentation/architecture/11-capability-system.md), [arch. 05 §1](../../documentation/architecture/05-plugin-manifest.md), [arch. 07 §3.7](../../documentation/architecture/07-plugin-sdk.md)) pose cette couche conceptuellement mais laisse au format des contrats (OQ-12) et au mécanisme de résolution (DEC-V30) le statut « à définir en conception ».

Ce document produit cette conception, en vue d'implémentation par :

- le Capability System et le registre de contrats (prompt **05-01**) ;
- le PermissionManager / AuthorizationRegistry avec grant par contrat (prompt **05-02**, DEC-V31) ;
- les signatures SDK `ctx.capabilities.*` (prompt **03-01**) ;
- l'articulation outils × contrats × trois niveaux d'autorisation (prompt **06-01**, DEC-V27).

**Prérequis vérifiés** : `decisions-journal.md` existe, enregistre **DEC-J04** (lancement de cette conception, VALIDATED) et est co-produit par les prompts 00-02/00-03 — 00-03 est donc acquis. Aucune documentation n'a été lue en vue d'une modification ; les propositions d'évolution (§10) sont **séparées** et soumises ultérieurement au commanditaire.

## 2. Synthèse de la conception

| Sujet | Conception proposée |
|---|---|
| **Format** | Contrat = objet déclaratif versionné identifié `contract:<domaine>:<nom>@<major>` : description, opérations, schémas JSON d'entrée/sortie, sémantique d'erreurs, hints de sécurité. Deux modes d'existence : **catalogués** (contrats techniques du Core, fichiers de schéma versionnés livrés avec le Core/SDK) et **émergents** (déclarés inline par les capacités `generic`, standardisés ensuite — DEC-V29). |
| **Relation aux capacités** | Un contrat est réalisé par une ou plusieurs capacités (`CapabilityRef`). Le manifeste déclare le lien via `capabilities[].contract`. Les familles existantes (`api`, `tool`, `mcp`, `event`) restent des familles de contrats standardisés implicites : **aucune rupture** de leurs références. |
| **Compatibilité** | Règles structurelles vérifiables mécaniquement à l'enregistrement (COMPAT-001) : rétrocompatible = MINOR ; cassant = nouveau `@major` = nouvelle autorisation (COMPAT-003). |
| **Résolution** (DEC-V30) | Résolution au moment de la consommation, côté Core, dans le pipeline proxy existant. Défaut : **choix explicite de l'utilisateur par consommation** ; politiques optionnelles de binding pour l'automatisation ; substitution → notification (ou confirmation) (DEC-V31) ; `core` fournisseur par défaut des contrats techniques (DEC-V29). |
| **Autorisation** (DEC-V31 × CAP-009) | Grant par contrat `@major` ; vérification à chaque invocation sur la capacité concrète résolue ; les niveaux d'autorisation des outils (DEC-V27) s'expriment comme politique par outil sur la famille `tool`. |
| **Mode d'exécution** | Aucune différence in-process / subprocess : la résolution est Core-side, le consommateur subprocess passe la référence de contrat par les messages `sdk/*` IPC existants (DEC-P07). |

## 3. Format du contrat d'interface

### 3.1 Identité et nommage

```text
contract:<domaine>:<nom>@<major>
```

| Élément | Règle | Justification |
|---|---|---|
| `domaine` | kebab-case. Deux valeurs en v1 : `core` (contrats techniques, détenus par le Core — DEC-V29) ; domaines fonctionnels (`git`, `messaging`…) pour les contrats émergents/standardisés | DEC-V29 : gouvernance hybride évolutive |
| `nom` | kebab-case, ≤ 63 car. | Cohérence avec `id` de plugin (MANIFEST-002) |
| `@major` | Entier, **partie de l'identité** : `@1` et `@2` sont deux contrats distincts | Aligné 18 §2.2 : `@1`/`@2` coexistent (COMPAT-001) |

La version complète (SemVer du contrat : MINOR/PATCH) vit dans la **définition**, pas dans l'identité — même politique que les capacités (11 §2) : les références persistent, la compatibilité s'évalue au contenu.

**Nommage des domaines fonctionnels** : l'attribution d'un domaine (éviter les collisions, arbitrer un nom) relève de la gouvernance DEC-V29 — le Core arbitre lors de la standardisation. Voir question ouverte QO-3 (§11).

### 3.2 Définition (ContractDefinition)

```jsonc
// Contrat conceptuel — objet persisté dans le registre / déclaré au manifeste
{
  "id": "contract:git:pr-feed@2",        // identité complète (avec major)
  "version": "2.1.0",                    // SemVer du contrat lui-même (DEC-P10)
  "owner": "core",                       // "core" (contrat catalogué) | plugin-id (émergent)
  "category": "functional",              // "technical" (contrats Core) | "functional" (DEC-V29)
  "description": "Flux paginé de pull requests d'un dépôt Git.",
  "operations": [
    {
      "name": "list-prs",
      "description": "Liste paginée des PR d'un dépôt.",
      "input_schema":  <JSON Schema>,    // schéma de la requête
      "output_schema": <JSON Schema>,    // schéma de la réponse
      "errors": [                        // sémantique d'erreurs de l'opération
        { "code": "REPO_NOT_FOUND", "description": "Dépôt inexistant ou inaccessible." }
      ],
      "idempotent": true                 // hint de sécurité (retries) — même usage que 11 §2
    }
  ],
  "error_semantics": {                   // sémantique commune à toutes les opérations
    "envelope": {                        // erreurs métier du contrat, distingues des erreurs SDK
      "code": "string (stable, catalogué dans le contrat)",
      "message": "string",
      "details": "object (schématisé, optionnel)"
    }
  },
  "examples": [ { "operation": "list-prs", "input": {…}, "output": {…} } ]
}
```

Principes :

- **Simples à déclarer** (vigilance du prompt §12) : un contrat émergent est deux schémas JSON + une liste d'opérations, déclarables inline au manifeste (§3.6). Rien de plus.
- **Sémantique d'erreurs à deux niveaux** : les erreurs *mécaniques* du transport (`PermissionDenied`, `CapabilityNotFound`, `CapabilityUnavailable`, `OperationTimeout`, `QuotaExceeded` — SDK 07 §7, API-ERR-001) restent la responsabilité du Core/proxy et **ne sont pas déclarées dans le contrat** ; les erreurs *métier* du contrat sont déclarées, avec code stable et schéma de détails — le format d'enveloppe est aligné sur le format d'erreur commun de l'ApiGateway (arch. 10 §9).
- **Schémas en JSON Schema** (draft 2020-12) : déclaratifs, sérialisables sur l'IPC (`orbit.ipc/1`), validables côté Core (pydantic), cohérents avec les choix existants (manifeste 05 §4, DEC-P03/DEC-P06). Aucune dépendance au typage Python : condition de l'indépendance de mode d'exécution (§6).

### 3.3 Critères de compatibilité d'une capacité avec un contrat (vérifiables)

La question « la capacité X réalise-t-elle le contrat C ? » doit être **vérifiable mécaniquement** (contrainte OQ-12, lien avec 18). Règles proposées (COMPAT-001 appliquée aux contrats) :

| Règle | Contenu | Vérification |
|---|---|---|
| **CT-001** | L'évolution **rétrocompatible** d'un contrat (ajout de champ optionnel, ajout d'opération, ajout de code d'erreur) est une **MINOR** au sein du même `@major` | Diff de la définition, classification déclarée par l'owner |
| **CT-002** | Tout changement **cassant** (retrait/restriction de champ, retrait d'opération, changement de sémantique d'un code d'erreur) impose un **nouveau `@major`** — qui est un contrat distinct, coexistant avec l'ancien | Idem ; le registre refuse de réécrire une définition cassante sous un même `@major` |
| **CT-003** | À l'enregistrement d'une capacité réalisant un contrat, le Core vérifie : (a) le schéma d'entrée de la capacité **accepte tout payload valide** selon le schéma d'entrée du contrat ; (b) la sortie de la capacité est **valide selon** le schéma de sortie du contrat ; (c) la capacité expose toutes les opérations du contrat | Vérification **structurelle** à l'enregistrement (inspection des schémas déclarés) + **validation des `examples` du contrat** contre les schémas de la capacité (les deux côtés, comme 11 §5) |
| **CT-004** | Nouveau `@major` de contrat (ou de capacité) ⇒ **nouvelle autorisation** (les grants ne sont jamais propagées) | Compat-003 / 12 §6, inchangé |

La limite assumée de CT-003 : la subsomption complète de schémas JSON n'est pas décidable en général. La vérification v1 est **structurelle + par exemples** — pragmatique, suffisante pour l'usage, compatible P6 (« chaque abstraction doit payer son coût »). Le renforcement éventuel (moteur de subsomption) est reporté sans remettre en cause le format (voir QO-4, §11).

### 3.4 Relation contrat ↔ CapabilityRef ↔ manifeste

```text
Consumer ──adresse──► contract:git:pr-feed@2
                          │ résolution (Core, §5)
                          ▼
              CapabilityRef  generic:gitlab-connector:pr-feed@2
                          │ (le lien est déclaré au manifeste du fournisseur)
                          ▼
              manifeste capabilities[].contract = "contract:git:pr-feed@2"
```

- **Manifeste du fournisseur** (extension de [arch. 05 §2/§3](../../documentation/architecture/05-plugin-manifest.md), champ optionnel rétrocompatible — arch. 05 §8) :

  ```yaml
  capabilities:
    - kind: generic
      name: pr-feed
      version: "2"
      contract: contract:git:pr-feed@2        # contrat catalogué réalisé
      # ou, pour un contrat émergent (définition inline, voir §3.6) :
      # contractDefinition: schemas/capabilities/pr-feed.contract.json
  ```

- **Règle de cohérence** (extension de MANIFEST-001) : une capacité déclarée avec `contract` doit être enregistrée en Initialize avec le même lien, et satisfaire CT-003 ; sinon écart bloquant (`InstalledInvalid`), comme pour toute incohérence déclaration/inscription.
- **Familles existantes** : `api`, `tool`, `mcp`, `event` restent des **familles de contrats standardisés implicites** (11 §1.1). Leurs références (`tool:core.http-request`, `event:publish:<pattern>`…) sont **inchangées** et ne portent pas de champ `contract` en v1 — leur relation aux contrats nommés est traitée en §7 (aucune rupture, TOOL-*, événements préservés).
- **Un contrat n'est pas une capability** (11 §1.1) : le registre distingue les deux objets ; plusieurs capacités peuvent référencer le même `contract` (CAP-008), une capacité peut réaliser plusieurs contrats (déclarations multiples) si les vérifications CT-003 passent pour chacun.

### 3.5 Catalogue et stockage dans le registre (pour 05-01)

Le CapabilityRegistry héberge le **catalogue des contrats** (arch. 03 §1, « lecture par contrats » : « le CapabilityRegistry tiendra le catalogue des contrats d'interface »). Proposition de persistance dans `orbit.db` (DEC-P09), à ajuster par 05-01 :

```text
contracts        (contract_major_id PK,  -- "contract:git:pr-feed@2"
                  version,               -- SemVer complet de la définition
                  owner,                 -- "core" | plugin-id (source de standardisation)
                  category,              -- technical | functional
                  definition_json,       -- ContractDefinition complète (schémas inclus)
                  created_at)

capability_contract (capability_ref, contract_major_id, verified_at, check_result)
                    -- n-à-n : lien capacité ↔ contrat, résultat CT-003
```

- Les contrats **catalogués** du Core sont livrés en fichiers de schéma versionnés avec le Core/SDK (comme les JSON Schema du manifeste, 05 §4) et injectés dans le registre au démarrage — un contrat Core n'est jamais modifié par un plugin.
- Les contrats **émergents** sont enregistrés depuis les manifestes des plugins `generic` (à l'activation du premier fournisseur, retrait à l'arrêt du dernier — liveness LC-006).
- Requête de découverte par contrat : « quelles capacités actives réalisent `contract:git:pr-feed@2` ? » avec statut d'autorisation par entrée (CAP-001 conservé : découverte ≠ autorisation).

### 3.6 Émergence et standardisation (DEC-V29)

1. Un besoin d'interopérabilité apparaît : un plugin expose une capacité `generic` avec une **définition de contrat émergente** inline (`contractDefinition`, fichier JSON au format §3.2, id `contract:<domaine-fonctionnel>:<nom>@1`, owner = plugin-id).
2. Un second plugin veut la réaliser : il déclare `contract:` pointant le même identifiant et fournit une définition conforme — le Core vérifie la concordance des définitions (CT-003).
3. Si plusieurs fournisseurs apparaissent : proposition de **standardisation** — le contrat passe dans le catalogue du Core (owner `core`), les définitions inline deviennent des références au contrat catalogué. La standardisation est une décision humaine (commanditaire/Core), jamais automatique — c'est l'application directe de DEC-V29.

### 3.7 Exemples complets

#### Exemple A — contrat technique du Core (catalogué, owner `core`)

Le contrat HTTP sortant, réalisé par l'outil natif `tool:core.http-request` (DEC-V27 : HTTP sortant au périmètre v1) :

```jsonc
{
  "id": "contract:core:http-client@1",
  "version": "1.0.0",
  "owner": "core",
  "category": "technical",
  "description": "Requête HTTP sortante, encadrée par le Core (timeouts, quotas, sandbox réseau).",
  "operations": [
    {
      "name": "request",
      "description": "Exécute une requête HTTP et retourne la réponse bornée.",
      "input_schema": {
        "type": "object",
        "required": ["method", "url"],
        "properties": {
          "method":  { "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"] },
          "url":     { "type": "string", "format": "uri" },
          "headers": { "type": "object", "additionalProperties": { "type": "string" } },
          "body":    { "type": "string" },
          "timeout_s": { "type": "number", "maximum": 120 }
        },
        "additionalProperties": false
      },
      "output_schema": {
        "type": "object",
        "required": ["status", "headers", "body"],
        "properties": {
          "status":  { "type": "integer" },
          "headers": { "type": "object", "additionalProperties": { "type": "string" } },
          "body":    { "type": "string" }
        }
      },
      "errors": [
        { "code": "DNS_FAILURE", "description": "Résolution DNS impossible." },
        { "code": "TLS_ERROR", "description": "Échec de négociation TLS." },
        { "code": "RESPONSE_TOO_LARGE", "description": "Réponse au-delà du quota de taille." }
      ],
      "idempotent": false
    }
  ],
  "error_semantics": {
    "envelope": { "code": "string", "message": "string", "details": "object?" }
  },
  "examples": [
    { "operation": "request",
      "input":  { "method": "GET", "url": "https://api.example.com/v1/pulls" },
      "output": { "status": 200, "headers": { "content-type": "application/json" }, "body": "[…]" } }
  ]
}
```

Un plugin pourrait fournir un fournisseur alternatif réalisant `contract:core:http-client@1` (proxy HTTP, journalisation spécifique) : le consommateur n'est pas modifié (CAP-008), la substitution est un choix utilisateur (DEC-V30) notifié (DEC-V31).

#### Exemple B — contrat fonctionnel `generic` (émergent, owner plugin)

Le contrat de flux de PR, aligné sur l'exemple fil rouge de [arch. 11 §2](../../documentation/architecture/11-capability-system.md) :

```jsonc
{
  "id": "contract:git:pr-feed@2",
  "version": "2.0.0",
  "owner": "github-connector",          // émergent ; deviendra "core" si standardisé (DEC-V29)
  "category": "functional",
  "description": "Flux paginé de pull requests d'un dépôt Git hébergé.",
  "operations": [
    {
      "name": "list-prs",
      "description": "Liste paginée des PR d'un dépôt, triées par activité.",
      "input_schema": {
        "type": "object",
        "required": ["repo"],
        "properties": {
          "repo":   { "type": "string", "pattern": "^[^/]+/[^/]+$" },
          "state":  { "enum": ["open", "closed", "all"], "default": "open" },
          "cursor": { "type": "string" },      // pagination standard (arch. 10 §10)
          "limit":  { "type": "integer", "minimum": 1, "maximum": 100 }
        },
        "additionalProperties": false
      },
      "output_schema": {
        "type": "object",
        "required": ["items"],
        "properties": {
          "items": { "type": "array", "items": {
            "type": "object",
            "required": ["number", "title", "state", "updated_at"],
            "properties": {
              "number": { "type": "integer" },
              "title":  { "type": "string" },
              "state":  { "enum": ["open", "closed"] },
              "author": { "type": "string" },
              "updated_at": { "type": "string", "format": "date-time" }   // ISO 8601 UTC, TIME-001
            } } },
          "next_cursor": { "type": ["string", "null"] }
        }
      },
      "errors": [
        { "code": "REPO_NOT_FOUND", "description": "Dépôt inexistant ou inaccessible." },
        { "code": "AUTH_FAILED", "description": "Identifiants du fournisseur invalides." }
      ],
      "idempotent": true
    }
  ],
  "error_semantics": { "envelope": { "code": "string", "message": "string", "details": "object?" } },
  "examples": [
    { "operation": "list-prs",
      "input":  { "repo": "orbit/orbit", "state": "open", "limit": 20 },
      "output": { "items": [ { "number": 42, "title": "Add contracts", "state": "open",
                               "author": "jeremy", "updated_at": "2026-11-29T10:00:00Z" } ],
                  "next_cursor": null } }
  ]
}
```

Réalisation par `generic:github-connector:pr-feed@2` **et**, par exemple, `generic:gitlab-connector:pr-feed@1` : deux fournisseurs du même contrat, consommateur inchangé.

## 4. Adressage SDK côté consommateur (pour 03-01)

Proposition de signatures (extension de `CapabilityAccess`, arch. 07 §3.7 — rétrocompatible, les signatures actuelles restent valides pour les références concrètes) :

```python
class CapabilityAccess:
    # existant, inchangé (références concrètes) :
    def expose(self, definition, handler) -> CapabilityId
    def discover(self, *, kind: str | None = None) -> list[CapabilityDescription]
    def request_access(self, capability: CapabilityRef, reason: str) -> AccessRequest
    def invoke(self, capability: CapabilityRef, payload: Mapping) -> Any
    def is_authorized(self, capability: CapabilityRef) -> bool

    # nouveau — adressage par contrat :
    def discover_contract(self, contract: ContractRef) -> list[ContractOffer]
    #   → capacités actives réalisant le contrat + statut d'autorisation + fournisseur
    #     (découverte ≠ autorisation, CAP-001)
    def invoke_contract(self, contract: ContractRef, operation: str,
                        payload: Mapping, *, timeout: float | None = None) -> Any
    #   → résolution (§5) + check à chaque invocation (CAP-009) + acheminement
    def is_contract_authorized(self, contract: ContractRef) -> bool
    #   → consultation (grant par contrat, DEC-V31)
```

L'extension `ContractRef = contract:<domaine>:<nom>@<major>` est un type distinct de `CapabilityRef` ; aucune surcharge sémantique des références existantes.

## 5. Mécanisme de résolution multi-fournisseurs (DEC-V30)

### 5.1 Principe

La résolution est **côté Core**, au moment de la consommation, dans le pipeline proxy existant (arch. 03 §4 : identification → autorisation → encadrement → audit). Elle transforme `(contract, operation, payload)` en capacité concrète invoquée. Le consommateur ne choisit jamais un fournisseur par son identité ; l'**utilisateur** choisit — c'est la décision DEC-V30.

```text
invoke_contract(contract, op, payload)
  1. Liveness   : capacités actives réalisant le contrat (registre, §3.5)
  2. Sélection  : binding de l'utilisateur (§5.2) ou choix à la volée (§5.3)
  3. Autorisation : check à chaque invocation sur la capacité concrète résolue
                   (CAP-009, PERM-003) — grant par contrat (DEC-V31, §8.1)
  4. Encadrement + audit : timeout, quota, AuditLog (inchangés, arch. 03 §4)
  5. Acheminement : proxy du fournisseur → handler (in-process ou IPC, §6)
```

### 5.2 Sélection : bindings explicites et politiques optionnelles

| Mécanisme | Contenu | Portée |
|---|---|---|
| **Défaut (sans binding)** | Plusieurs fournisseurs actifs → **choix explicite de l'utilisateur à la consommation** (DEC-V30) ; un seul fournisseur actif → sélection automatique de celui-ci (aucun choix inutile) | Par consommation |
| **Binding utilisateur** (politique) | L'utilisateur peut enregistrer, par (consommateur × contrat `@major`) : `pin:<CapabilityRef>` (fournisseur épinglé) ou `prefer-core` (contrats techniques : garder le fournisseur Core tant qu'il est actif) | Automatisation, révocable dans l'UI |
| **Interdits** | Aucune politique déclarée **par un plugin** (ni au manifeste, ni par code) : les politiques sont des choix utilisateur, comme les grants (PERM-002). Aucune négociation automatique de compatibilité (option (d) de OQ-13, écartée par DEC-V30) | — |

Un binding est une **préférence de routage**, pas une autorisation : il ne crée jamais de droit (ARCH-004). Persistance proposée dans `orbit.db` (coût nul, multi-clients cohérent DEC-T07 — tous les accès voient le même routage) ; détail à trancher avec 05-01 (QO-5, §11).

### 5.3 Choix utilisateur à la consommation — articulation avec les demandes d'accès (arch. 11 §4)

Première consommation d'un contrat multi-fournisseurs sans binding :

1. `invoke_contract` retourne une erreur **non bloquante** de type nouveau : `ResolutionRequired` (code SDK ajouté à la liste canonique 07 §7) portant la liste des fournisseurs actifs — le consommateur continue en mode dégradé, comme pour `PermissionDenied` (CAP-003 : asynchrone, non bloquant).
2. Le consommateur (ou l'UI) déclenche une **demande de résolution** vers l'utilisateur : même canal que les demandes d'accès — notification du NotificationCenter, carte de demande (design system, UI-EVOL-01/UI-DEC-P05/P06), jamais une modale plugin (PLUGIN-ISO-005).
3. L'utilisateur choisit le fournisseur ; il peut cocher « mémoriser pour ce plugin et ce contrat » → binding persisté.
4. L'utilisateur relance (ou le plugin relance) : la consommation aboutit, autorisation vérifiée sur la capacité choisie.

Cet écran unique combine la demande d'accès (si le contrat n'est pas encore accordé) et le choix du fournisseur : une seule interruption utilisateur au lieu de deux — l'articulation demandée par OQ-14 (« l'UX articulera les deux »).

### 5.4 Substitution de fournisseur (DEC-V31)

Événements qui constituent une **substitution** : l'utilisateur change un binding ; le fournisseur épinglé disparaît (Stop, Pause, désinstallation — liveness arch. 11 §6) et un autre fournisseur est disponible ; un fournisseur revient et l'utilisateur y revient.

| Cas | Comportement |
|---|---|
| Binding `pin:X`, X indisponible, d'autres fournisseurs actifs | **Pas de bascule silencieuse** : la consommation échoue `CapabilityUnavailable` (comportement liveness existant) + notification « fournisseur indisponible, alternatives : … » ; l'utilisateur choisit (à la consommation ou par nouveau binding). Option de politique `confirm` : bascule après confirmation explicite |
| Binding `prefer-core` (contrats techniques) | Le Core reste fournisseur tant qu'il est actif ; un fournisseur tiers n'est choisi qu'à la demande de l'utilisateur |
| Consommation sans binding, fournisseurs multiples | Choix à chaque consommation (§5.3) — toute bascule passe donc par un geste utilisateur visible |
| Substitution avec grant par contrat active | La consommation est **routée puis notifiée** : notification « <consommateur> utilise désormais <fournisseur B> pour <contrat> » (AuditLog + NotificationCenter). Les capacités `dangerous` du domaine outils (DEC-V27) utilisent le mode **confirmation** : pas d'acheminement avant réponse |
| Aucun fournisseur actif | `CapabilityNotFound` (comportement existant), grants **suspendues sans effet** puis réactivées (12 §6, inchangé) |

La notification de substitution est le mécanisme qui concilie grant par contrat (transparence) et contrôle humain (DEC-V31, option (c)). La ligne de partage notification/confirmation par catégorie de contrat est une question ouverte (QO-2, §11).

## 6. Indépendance du mode d'exécution (contrainte OQ-12)

Le contrat, la résolution et l'autorisation sont **identiques** in-process et subprocess :

| Étape | in-process | subprocess |
|---|---|---|
| Déclaration du contrat (fournisseur) | Manifeste + `expose()` pendant Initialize | Manifeste + `expose()` → message `registry/*` IPC (DEC-P07) — le manifeste, donc le lien `contract`, est connu du Core **avant** le spawn |
| Adressage (consommateur) | `ctx.capabilities.invoke_contract(...)` | `sdk/capabilities.invokeContract` sur le canal JSON-RPC `orbit.ipc/1` — référence de contrat **textuelle** (sérialisable), jamais une référence d'objet |
| Résolution | Côté Core, dans le pipeline proxy (§5.1) | **Identique** : la résolution est toujours Core-side, le Host Agent ne résout rien |
| Schémas | JSON Schema persisté au registre | Idem — les payloads IPC sont déjà validés contre les schémas déclarés (arch. 09 §4.1, budget/timeout inchangés) |
| Erreurs | Erreurs SDK canoniques + erreurs métier du contrat | Idem, sérialisées dans la réponse `invoke/*` |

Aucun mécanisme nouveau : la conception s'insère dans l'existant (contrainte du prompt §6). C'est une conséquence directe du choix « schémas JSON + références textuelles » (§3.2) — les alternatives non sérialisables sont écartées pour cette raison (§9).

## 7. Indirection service par service (DEC-V32, P6)

DEC-V32 impose un rythme **service par service**, en vérifiant que l'indirection paie son coût (P6 : deux implémentations concrètes prévisibles, ou exigence de sécurité explicite). Verdict pour les services Core v1 :

| Service / capacité | v1 | Justification P6 |
|---|---|---|
| **Capacités `generic` inter-plugins** | **Contrats nommés, pleine application** | C'est le cas d'usage fondateur (CAP-008 : substitution sans modification du consommateur) ; deux implémentations concrètes prévisibles dès qu'un domaine existe (ex. connecteurs Git) |
| **Outils (natifs et plugins)** | **Famille standardisée implicite, sans rupture** — chaque `ToolDefinition` (nom, schémas, risk, version, arch. 14 §2) **est** le contrat de l'outil ; adresses `tool:<provider>:<name>@<major>` inchangées | TOOL-003 (activation par (plugin, outil)) exige une granularité plus fine qu'un unique contrat famille : unifier tous les outils sous un seul contrat `contract:core:tool@1` casserait TOOL-003 et DEC-V27. L'indirection supplémentaire « outil → contrat nommé » n'a pas de seconde implémentation prévisible en v1 → reportée. Les trois niveaux d'autorisation (DEC-V27) s'appliquent tels quels (§8.3) |
| **Événements** | **Famille standardisée implicite, sans rupture** — `event:publish:<pattern>` / `event:subscribe:<pattern>` inchangés (03 §5, DEC-P04, DEC-V24) | Le découplage producteur/abonné est déjà total (bus typé, motifs) ; l'indirection par contrat n'ajouterait rien mesurable → reportée |
| **API HTTP (`api`)** | Inchangée (routes, versioning 10 §6) ; les schémas de requête/réponse déjà déclarés jouent le rôle de contrat | Les consommateurs sont des clients HTTP externes, hors périmètre des contrats en v1 (DEC-V32 : extension aux clients externes postérieure à DEC-V23) |
| **MCP** | Inchangé (13) ; consommation externe déjà passée par la passerelle centralisée (DEC-V14) | Idem |
| **Services Core via `ctx.*` (stockage, config, logs, secrets…)** | Les services du contexte **restent** les fournisseurs par défaut des contrats techniques (SDK-006) ; la formalisation en contrats nommés substituables est **reportée** sauf cas motivé (ex. `contract:core:http-client@1` de l'exemple A, adossé à l'outil natif existant — même famille, aucune nouvelle mécanique) | Le remplacement du StorageManager ou du bus par un fournisseur tiers n'a aucune implémentation concrète prévisible en v1 (P6) ; l'indirection paierait un coût sans bénéfice immédiat. Le modèle au contrat ne les exclut pas (IEventBus conçu pour évoluer, DEC-V24) |

Synthèse : en v1, la couche contrats nommés s'applique aux capacités `generic` et, à titre illustratif/encadré, aux contrats techniques adossés à des outils natifs existants ; outils, événements, API et MCP conservent leurs références actuelles (aucune casse TOOL-*, aucune casse `event:*`), et la généralisation reste ouverte service par service (DEC-V32).

## 8. Articulation avec les décisions prises

### 8.1 Grants par contrat (DEC-V31) × vérification sur la capacité invoquée (CAP-009, PERM-003)

- La grant (12 §1) voit son champ `capability` accepter une **référence de contrat** (`contract:git:pr-feed@2`) en plus d'une `CapabilityRef`. Grant par contrat = couvre toute capacité active vérifiant CT-003 pour ce `@major`.
- La vérification reste **à chaque invocation, sur la capacité concrète résolue** (CAP-009/PERM-003, sans cache — DEC-V12/CAP-005) : le `check()` résout la chaîne capacité → contrat et cherche une grant active sur l'un ou l'autre ; la décision est audité avec **les deux références** (contrat demandé + capacité invoquée) — traçabilité de la substitution (DEC-V31).
- Rétrocompatibilité : les références sans contrat (outils, événements, api, mcp, generic « historiques ») se comportent exactement comme aujourd'hui — grant sur la capacité concrète.
- Nouveau `@major` de contrat ⇒ nouvelle identité ⇒ **nouvelle autorisation** (COMPAT-003 appliqué aux contrats, CT-004) ; `@1` et `@2` coexistent, la migration est à la charge du fournisseur (arch. 18 §5).

### 8.2 Trois niveaux d'autorisation des outils (DEC-V27) × granularité contrats

Les niveaux `refusé` / `approbation à chaque accès` / `auto-accepté` (DEC-V27, OQ-09) s'expriment comme **politique par outil** (par (consommateur × outil)), qui **se superpose** à la granularité des grants sans la remplacer :

- L'auto-acceptation enregistre la volonté de l'utilisateur de ne pas être sollicité à chaque accès — elle n'est possible que pour les outils autorisés (`risk: safe` par défaut, arch. 12 §3) et n'outrepasse jamais une révocation (PERM-005).
- Pour les outils **réalisant un contrat technique catalogué** (ex. HTTP natif), la substitution du fournisseur réinitialise le niveau à `approbation à chaque accès` (substitution = changement de capacité concrète invoquée, TOOL-002 conservé pour les `dangerous` : toujours confirmation explicite).

### 8.3 Versionnage (DEC-P10, 18 §2.2)

SemVer sur quatre objets désormais : Core, SDK, plugins, **contrats** (COMPAT-004 étendu) + capacités. La version majeure fait partie de l'identité des deux (capacité et contrat) ; dépréciation d'un contrat : avertissement à l'enregistrement des fournisseurs puis suppression en majeure suivante (esprit SDK-005) — détail de calendrier laissé au fournisseur, comme pour les API (arch. 10 §6).

## 9. Alternatives écartées

| Alternative | Raison de l'écart |
|---|---|
| Contrats = protocoles/typing Python uniquement | Non sérialisables sur l'IPC, invérifiables au manifeste (validation avant import de code, MANIFEST-005), casse l'indépendance subprocess (§6) |
| Grant par capacité concrète uniquement (option (b) OQ-14) | Contradit CAP-007/DEC-V31 : le consommateur devrait connaître le fournisseur ; tranché par le commanditaire (DEC-V31 : option (c)) |
| Résolution automatique / négociation de compatibilité (option (d) OQ-13) | Écartée par DEC-V30 : choix explicite de l'utilisateur par consommation |
| Résolution statique à l'installation (binding figé) | Contredit la résolution « au moment de la consommation » et la liveness (fournisseurs apparaissant/disparaissant, arch. 11 §6) ; interdit la substitution CAP-008 |
| Contrats distribués par un registre externe de packages | Post-v1 (aligné OQ-03 : registre de plugins post-v1) ; en v1, catalogue livré avec le Core + émergence inline |
| Unifier outils et capacités sous un contrat unique `contract:core:*` | Casse TOOL-003 et la granularité DEC-V27 (§7) |
| Vérification de compatibilité par subsomption formelle complète | Non décidable en général ; coût disproportionné v1 (P6) — CT-003 structurel + exemples (QO-4) |

## 10. Impacts — propositions documentaires (RIEN d'appliqué)

À soumettre séparément au commanditaire (méthode DEC-J05), après validation de cette conception :

| Cible | Proposition |
|---|---|
| `architecture/11` | §1.1 : référence au présent format (`contract:<domaine>:<nom>@<major>`, contrats catalogués/émergents) ; §2 : relation CapabilityRef ↔ contrat ; §3 : découverte par contrat (`discover_contract`) ; nouveau registre de règles CT-001..004 + erreurs SDK (`ResolutionRequired`) ; §8 : scénario mis à jour avec résolution multi-fournisseurs |
| `architecture/05` | §2/§3/§4 : champ optionnel `capabilities[].contract` (référence) et `capabilities[].contractDefinition` (chemin de définition inline émergente) ; règle de cohérence MANIFEST-001 étendue ; JSON Schema v1 étendu (champs optionnels rétrocompatibles, §8) |
| `architecture/07` | §3.7 : signatures `discover_contract` / `invoke_contract` / `is_contract_authorized` ; §7 : erreur `ResolutionRequired` ajoutée aux erreurs canoniques |
| `architecture/12` | §1 : champ `capability` de la grant accepte un contrat (alignement DEC-V31 — la note ⚠ du journal sur §1 non resynchronisé est déjà suivie en §4 du journal) ; §6 : cycle de vie des grants par contrat |
| `architecture/14` | Note §1 : relation outils ↔ contrats techniques (famille implicite, §7 de la présente conception) — inchangé sinon |
| `architecture/19` | OQ-12 : passage DIFFÉRÉE → TRANCHÉE (référence au présent document) après validation ; OQ-13 : renvoi au mécanisme §5 |
| Prompt **03-01** | Signatures §4 ci-dessus (types `ContractRef`, erreur `ResolutionRequired`) ; rétrocompatibilité SemVer annoncée par DEC-J04 |
| Prompt **05-01** | Tables `contracts` / `capability_contract` (§3.5) ; moteur de résolution (§5) ; vérification CT-003 à l'enregistrement ; API d'administration des bindings |
| Prompt **05-02** | Grants par contrat (§8.1) ; audit avec double référence ; UX de demande combinée accès+choix (§5.3) |
| Prompt **06-01** | Superposition des trois niveaux DEC-V27 avec la granularité contrats (§8.2) ; réinitialisation du niveau à la substitution |
| `ui/08-permissions.md`, `ui/13-notifications.md` (futur) | Cartes de demande combinées (accès + choix fournisseur) et notifications de substitution — à porter par la phase 04/05 via les canaux habituels |

## 11. Questions ouvertes (non tranchées — à porter au commanditaire)

| ID | Question | Recommandation de la conception (non décisionnelle) | Échéance |
|---|---|---|---|
| QO-1 | **UX exacte du choix multi-fournisseurs** : la demande combinée (accès + choix, §5.3) réutilise-t-elle à l'identique les composants de demande d'accès (UI-EVOL-01, UI-DEC-P05/P06) ou nécessite-t-elle un composant dédié (Shared Component type Consumer Access List, UI-EVOL-04) ? | Réutiliser les composants existants (carte de demande + liste de choix dans le panneau), composant partagé si le volume le justifie | Avant 05-02 / phase 04 UX |
| QO-2 | **Notification vs confirmation par défaut à la substitution** (DEC-V31 laisse les deux) : périmètre de chaque mode par catégorie de contrat | `technical` → notification ; `functional` → notification ; tout ce qui est `dangerous`/effectful → confirmation | Avant 05-02 |
| QO-3 | **Gouvernance de nommage des domaines fonctionnels** (arbitrage des collisions `contract:<domaine>:*` lors de l'émergence) | Le Core arbitre au moment de la standardisation (DEC-V29) ; registre des domaines réservés tenu dans le catalogue | Peut suivre 05-01 |
| QO-4 | **Profondeur de CT-003** : la vérification structurelle + exemples suffit-elle, ou faut-il un moteur de subsomption JSON Schema (partiel) dès 05-01 ? | Structurel + exemples en v1 ; réévaluer à l'usage | 05-01 |
| QO-5 | **Persistance des bindings** (`orbit.db` vs `config/orbit.toml`) et sémantique multi-clients (DEC-T07 : binding global ou par accès ?) | `orbit.db`, binding par (consommateur × contrat) global à l'instance | 05-01 |
| QO-6 | **Périmètre v1 des contrats techniques catalogués** : l'exemple A (`http-client`) est-il le seul contrat technique catalogué en v1, ou en faut-il d'autres (fichiers sandboxés, compression) ? | Un seul (http-client) : il a un fournisseur concret unique mais une deuxième implémentation prévisible ; les autres attendent un cas réel (P6) | 06-01 |

## 12. Vérification des contraintes OQ-12 (traçabilité)

| Contrainte (arch. 19 OQ-12) | Satisfaction | Section |
|---|---|---|
| Compatibilité vérifiable (lien avec 18) | Règles CT-001..004, SemVer des contrats, `@major` dans l'identité, nouvelle autorisation si cassant | §3.3, §8.3 |
| Indépendance du mode d'exécution (in-process/subprocess) | Schémas JSON sérialisables, résolution Core-side, canaux `orbit.ipc/1` existants, aucun mécanisme nouveau | §6 |
| Gouvernance conforme à DEC-V29 | Contrats techniques catalogués owner `core` ; contrats fonctionnels émergents inline `generic` puis standardisés ; arbitrage humain | §3.1, §3.6 |

Scénarios types tracés (prompt §8) :

| Scénario | Trajectoire |
|---|---|
| Un seul fournisseur | Sélection automatique, check CAP-009, aucun choix utilisateur |
| Plusieurs fournisseurs | `ResolutionRequired` → demande combinée (accès + choix) → binding optionnel (§5.3) |
| Substitution avec notification | Pin indisponible → pas de bascule silencieuse ; notification/confirmation DEC-V31 ; audit à double référence (§5.4, §8.1) |
| Rupture majeure `@2` | `contract:git:pr-feed@2` distinct de `@1`, coexistence, grants non héritées, nouvelle demande (CT-004, §8.1) |
| Consommation depuis subprocess | Adressage textuel sur `sdk/*` IPC, résolution et autorisation identiques (§6) |

## 13. Registre des règles proposées par cette conception

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| CT-001 | Évolution rétrocompatible d'un contrat = MINOR au même `@major` | MUST | PROPOSED |
| CT-002 | Changement cassant d'un contrat = nouveau `@major` (coexistant) | MUST | PROPOSED |
| CT-003 | Compatibilité capacité ↔ contrat vérifiée structurellement + par exemples à l'enregistrement | MUST | PROPOSED |
| CT-004 | Nouveau `@major` de contrat ou de capacité ⇒ nouvelle autorisation | MUST | PROPOSED |
| CT-005 | La résolution est Core-side, au moment de la consommation, dans le pipeline proxy existant | MUST | PROPOSED |
| CT-006 | Aucune politique de résolution déclarée par un plugin ; les bindings sont des choix utilisateur | MUST | PROPOSED |
| CT-007 | Aucune substitution silencieuse : notification (ou confirmation) à chaque changement de fournisseur résolu | MUST | PROPOSED (DEC-V31) |
| CT-008 | Les familles `api`/`tool`/`mcp`/`event` gardent leurs références et leurs règles actuelles (aucune rupture TOOL-*/`event:*`) | MUST | PROPOSED |

---

*Fin de la conception. Le statut de ce document est PROPOSED : il attend la validation humaine du commanditaire (critère VALIDATED du prompt 00-04). Aucune documentation n'a été modifiée ; les propositions du §10 seront soumises séparément (méthode DEC-J05).*
