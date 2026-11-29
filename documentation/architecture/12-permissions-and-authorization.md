# 12 — Permissions et autorisation

## 1. Modèle général

**Sujets (principaux)** — tout acteur identifiable qui invoque :

| Principal | Exemple | Identité émise par |
|---|---|---|
| `plugin:<id>` | `plugin:ci-monitor` | Core (jeton d'identité, DEC-P08) |
| `core` | les outils natifs | système |
| `http-client:<nom>` | `http-client:ci-cd-bot` | auth de l'API Gateway (10§8, OQ-05) |
| `mcp-client:<nom>` | `mcp-client:claude-desktop` | auth du McpGateway (13§6) |
| `user` | l'utilisateur local | système |

**Objets** — les capacités référencées (`<kind>:<provider>:<name>@<major>`), y compris les événements (`event:publish:<pattern>`, `event:subscribe:<pattern>`).

**Grant** — la décision élémentaire persistée :

```jsonc
{
  "grant_id": "gr_01H…",
  "consumer": "plugin:ci-monitor",
  "capability": "generic:github-connector:pr-feed@2",
  "scope": { },                    // contraintes optionnelles (ex. rate limit)
  "state": "active",               // active | suspended | revoked
  "granted_by": "user",            // decision humaine, jamais un plugin
  "granted_at": "2025-01-15T10:32:00Z",
  "reason": "Suivi des PR"
}
```

**Granularité des grants (TRANCHÉE — DEC-V31, tranche OQ-14)** : dans le modèle par contrats d'interface ([11§1.1](11-capability-system.md), DEC-P13), le consommateur s'adresse à un contrat sans connaître le fournisseur. La grant porte sur le **contrat** (couvrant toute capacité compatible), avec **notification/confirmation utilisateur à la substitution de fournisseur** ; la vérification reste effectuée, à chaque invocation, sur la capacité concrète invoquée (CAP-009, PERM-003). Les permissions restent **centralisées** et la découverte d'une fonctionnalité ne vaut jamais autorisation (ARCH-004). Le mécanisme technique de résolution multi-fournisseurs reste en conception (DEC-V30, voir OQ-12).

## 2. Exigences VALIDATED et leur couverture

| Exigence (mandat §10) | Mécanisme |
|---|---|
| Permissions par plugin consommateur | `consumer` de la grant |
| Permissions par plugin fournisseur | `capability.provider` ; un fournisseur peut restreindre l'éligibilité (liste blanche déclarative) |
| Permissions par capacité | `capability` (référence incluant la version majeure) |
| Permissions par interface | Le `kind` (api/tool/mcp/event/generic) est dans la référence ; des grants par type sont possibles (ex. `mcp:consume:external`) |
| Nouveaux accès après installation | `request_access()` (11§4) + UI d'administration ; aucun code consommateur modifié |
| Révocation immédiate | `revoke()` → prochaine invocation refusée (CAP-005) |
| Vérification à chaque invocation | `IPermissionManager.check()` dans chaque proxy (CORE-006) |
| Identité réelle de l'appelant | Identité injectée par le proxy SDK, infalsifiable (SDK-001) |
| Protection contre l'usurpation | §4 |
| Journalisation des accès et refus | AuditLog (§7) |

## 3. Politique par défaut (PROPOSED)

| Action | Défaut | Configurable |
|---|---|---|
| Plugin → outil natif | **Refus**, sauf liste d'outils « sûrs » définie par le Core (ex. horloge, JSON) | oui, global et par outil |
| Plugin → capacité d'un autre plugin | Refus | oui (pré-autorisation possible par politique) |
| Plugin → publication d'événements dans son espace `plugin.<son-id>.*` | **Autorisé** (son propre espace) | oui |
| Plugin → abonnement à des événements d'autrui | Refus | oui |
| Plugin → abonnement aux événements du NotificationCenter (`core.notification.*`) | Refus | oui (03 §7bis) |
| Plugin → consommation MCP externe | Refus (demande explicite) | oui |
| Client HTTP externe → API d'un plugin | Refus | oui |
| Client MCP → outils exposés | Refus, sauf approbation par outil | oui |
| UI locale | Lecture large, écriture selon confirmation UX (confirmations design system) | — |

Le principe : **refus par défaut, délégation humaine, granularité croissante**. Les `permissions.recommended` du manifeste sont des *suggestions* présentées à l'installation (décision en un écran), jamais des droits (DEC-V11).

## 4. Identité et protection contre l'usurpation (VALIDATED — DEC-P08)

- À chaque activation, le LifecycleManager génère un **jeton d'identité** (`PluginIdentity`) lié à `(plugin_id, instance_id)` ; ce jeton vit dans le PluginContext, hors de portée des conventions normales d'usage du plugin.
- Les proxys SDK **injectent** l'identité à chaque appel : le plugin ne transmet jamais son identité lui-même. In-process, le proxy est un objet créé par le Core dont les références ne fuient pas (SDK-002) ; en subprocess, le jeton est vérifié à l'initialisation de la session IPC (09§4.1).
- Limite assumée (ARCH-007) : en in-process, un plugin **malveillant** peut contourner le SDK (introspection,monkey-patching). Le modèle protège contre l'**erreur** et l'**imprudence**, pas contre le code malveillant dans le processus partagé (17). Les plugins non approuvés peuvent être exécutés en subprocess, où le canal IPC est authentifié et le périmètre d'appel strict.

## 5. Déclaré ≠ accordé (VALIDATED — DEC-V11)

```text
manifeste (permissions.recommended) ──► suggestion à l'installation ──► décision utilisateur
                                                                            │
                                                                    AuthorizationRegistry
                                                                            │
                             invocation ◄──── check() à chaque fois ◄───────┘
```

- Le manifeste ne **limite** jamais : un plugin peut demander à tout moment l'accès à une capacité qui n'était pas déclarée, y compris installée après lui.
- Un fournisseur peut déclarer une **politique de fournisseur** (liste blanche de consommateurs éligibles, validation manuelle requise) — elle restreint l'*éligibilité à la demande*, pas les droits existants.

## 6. Cycle de vie des grants

| Événement | Effet sur les grants |
|---|---|
| Révocation | `revoked` immédiat ; invocation suivante refusée |
| Désinstallation du **consommateur** | `suspended` ; restaurées à la réinstallation du même id (après confirmation) |
| Désinstallation du **fournisseur** | Grants conservées mais **sans effet** (capacité absente) ; réactivées si la capacité réapparaît |
| Mise à jour majeure de la capacité (`@3`) | Grants de `@2` non propagées automatiquement : nouvelle demande (par conception, la version majeure est un nouveau contrat) |
| Purge des données du fournisseur | Grants **conservées** (elles sont un état d'autorisation, pas une donnée du plugin) |

API d'administration (UI/CLI, jamais SDK) :

```python
class IAuthorizationRegistry:   # côté administration
    def list(self, filter: GrantFilter) -> list[GrantView]
    def grant(self, request: GrantRequest) -> Grant        # créé par décision utilisateur
    def revoke(self, grant_id: GrantId) -> None
    def history(self, filter: GrantFilter) -> list[AuditEntry]
```

## 7. AuditLog

- **Append-only**, distinct des logs applicatifs (03§6) : une entrée ne peut être ni modifiée ni supprimée par le Core lui-même.
- Événements audités : accès accordés/refusés (toutes capacités), changements de grants (qui, quoi, quand), invocations d'outils sensibles (outils marqués `audited` — ex. exécution de commandes), connexions MCP, changements d'état de plugins.
- Entrée type : horodatage, principal, objet, décision, contexte (request/invocation id), résultat.
- Rétention configurable ; export possible. C'est la base de la revue de sécurité (17§8).

## 8. Quotas et limites (PROPOSED)

Pour protéger le processus partagé d'un consommateur défaillant :

- Quota de fréquence par (consommateur, capacité) : défaut généreux (ex. 100 invocations/min), configurable.
- Quota de taille de payload par type de capacité.
- Dépassement → `QuotaExceeded` + journalisation. Les quotas sont un mécanisme de *stabilité*, pas de sécurité.

## 9. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| PERM-001 | Refus par défaut pour tout accès inter-principaux (sauf espace d'événements propre) | MUST | PROPOSED |
| PERM-002 | Seul un humain (ou une politique explicite) crée une grant ; jamais un plugin | MUST | PROPOSED |
| PERM-003 | Vérification à chaque invocation, sans cache | MUST | VALIDATED |
| PERM-004 | Identité injectée par le proxy, jamais auto-déclarée | MUST | PROPOSED |
| PERM-005 | Révocation immédiate, effective à la prochaine invocation | MUST | VALIDATED |
| PERM-006 | Grants suspendues (pas supprimées) à la désinstallation | MUST | PROPOSED |
| PERM-007 | Audit append-only, distinct des logs | MUST | VALIDATED |
| PERM-008 | Les permissions ne sont pas une sandbox (limites documentées) | MUST | VALIDATED |
