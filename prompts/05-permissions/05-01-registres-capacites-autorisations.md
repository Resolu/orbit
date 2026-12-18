# PROMPT 05-01 — Registres de capacités, d'autorisations et journal d'audit

| | |
|---|---|
| **Identifiant** | 05-01 |
| **Phase** | 05 — Système de permissions |
| **Ordre** | 29 / 51 |
| **Prérequis** | 03-01 VALIDATED · 00-03 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins : il fournit les mécanismes et n'implémente aucune logique métier (ARCH-001) ; les plugins n'accèdent au Core qu'au travers du SDK (ARCH-002) et aucune communication directe entre plugins n'existe (ARCH-003). Le modèle d'interopérabilité repose sur le **modèle à trois registres** (VALIDATED — DEC-V13) : PluginRegistry (qui existe), CapabilityRegistry (qu'est-ce qui est exposé), AuthorizationRegistry (qui peut utiliser quoi) — ces registres sont **découplés** et ne dépendent que du Storage interne (CORE-003). Le principe directeur ARCH-004 (découverte ≠ autorisation) est appliqué dès ce niveau : exposer une capacité n'accorde aucun droit. Les plugins non approuvés ne sont pas contenus par les permissions (ARCH-007) : ce modèle protège contre l'erreur et l'imprudence, pas contre le code malveillant in-process.

## 2. Objectif

Implémenter les trois fondations du système de permissions : **CapabilityRegistry** (inventaire des capacités actives), **AuthorizationRegistry** (grants persistées) et **AuditLog** (journal append-only distinct des logs). Ces trois composants sont la couche de vérité sur laquelle le PermissionManager (05-02), le système d'outils (06) et l'API Gateway (07) s'appuieront.

## 3. Prérequis à vérifier

1. Prompt **03-01 VALIDATED** : le paquet `orbit.sdk` existe (PluginContext, erreurs canoniques, `ctx.events`, `ctx.storage`, logger), avec le mécanisme temporaire d'autorisation de 03-01.
2. Prompt **00-03 VALIDATED** : feuille de route consolidée disponible.
3. Les composants des phases 01–02 sont en place : StorageManager + `orbit.db` avec migrations (01-06), LifecycleManager (02-04), PluginRegistry (02-02), bus d'événements (01-03).
4. `prompts/reports/decisions-journal.md` existe : vérifier s'il contient des décisions impactant les registres (ex. rétention d'audit, OQ-06) et s'y conformer.

Si un prérequis manque : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/architecture/11-capability-system.md` — §1 (modèle à trois registres), §2 (définition d'une capacité, `CapabilityRef`, types `kind`), §6 (vivacité et révocabilité).
2. `documentation/architecture/12-permissions-and-authorization.md` — §1 (principaux, objets, structure d'une grant), §6 (cycle de vie des grants, API `IAuthorizationRegistry`), §7 (AuditLog).
3. `documentation/architecture/03-core-components.md` — §1 (responsabilités AuthorizationRegistry, AuditLog), §3 (contrats pseudo-code), §6 (distinction logs / audit).
4. `documentation/architecture/06-plugin-lifecycle.md` — §3.4 (séquence Stop : retrait des capacités avant `on_stop`, LC-006), §6 (compensation).
5. `documentation/architecture/07-plugin-sdk.md` — §3.7 (`ctx.capabilities.expose`), §7 (erreurs SDK canoniques).
6. `documentation/architecture/18-versioning-and-compatibility.md` — §2.2 (COMPAT-003 : grants par version majeure).
7. `documentation/architecture/15-configuration-and-storage.md` — emplacement et migrations de `orbit.db` (DEC-P09).

## 5. Tâches à réaliser

1. **`CapabilityRef`** : type partagé avec parseur et validation stricts du format `<kind>:<provider>:<name>@<major>` ; `kind` ∈ {`api`, `tool`, `mcp`, `event`, `generic`} (11 §2) ; la version majeure fait partie de l'identité (`@1` et `@2` sont deux capacités distinctes, COMPAT-001/003). Un ref malformé est rejeté avec une erreur typée, jamais silencieusement normalisé.
2. **CapabilityRegistry** : inventaire des capacités actives — fournisseur, type, version, contrat (schémas déclarés), disponibilité (available / paused / stopping) ; aligné sur les activations : enregistrement pendant Initialize via `ctx.capabilities.expose`, retrait **avant** l'appel à `on_stop` (LC-006), Pause → disponible mais indisponible pour invocation (11 §6) ; aligné aussi sur la compensation en fin d'Initialize (06 §6 : aucune inscription à moitié exposée).
3. **AuthorizationRegistry** : grants persistées dans `orbit.db` avec migration versionnée : `(consumer, provider, capability, scope, state, granted_by, granted_at, reason)` ; états `active` / `suspended` / `revoked` ; suspension (pas suppression) des grants du **consommateur** à sa désinstallation (PERM-006), restauration à la réinstallation après confirmation ; grants **par version majeure** : `@2` n'hérite jamais des grants de `@1` (COMPAT-003) ; grants du fournisseur désinstallé conservées mais sans effet (11 §6) ; API d'administration `list / grant / revoke / history` (12 §6) — réservée à l'administration (UI/CLI), jamais exposée au SDK.
4. **AuditLog** : journal **append-only**, distinct du LoggingSystem (PERM-007, 03 §6) : une entrée ne peut être ni modifiée ni supprimée par le Core ; entrées horodatées avec principal, objet, décision, contexte (`request_id` / `invocation_id`), résultat ; événements audités dès ce niveau : accès accordés/refusés, changements de grants (qui, quoi, quand) ; persistance dédiée (table ou base séparée de `orbit.db` au choix, à justifier dans le compte rendu), rétention configurable, export possible.
5. **SDK — `ctx.capabilities.expose(definition, handler)`** : enregistrement d'une capacité pendant Initialize ; l'inscription alimente le CapabilityRegistry avec l'identité vérifiée du fournisseur (PERM-004 : le plugin ne transmet jamais son identité lui-même) ; en dehors d'Initialize, l'appel échoue (même règle que les autres inscriptions, 06).
6. **Événements** : publier `plugin.<id>.capability.registered/withdrawn` et `core.grant.changed` sur l'EventBus pour que les couches supérieures (UI, MCP) réagissent sans couplage.

## 6. Contraintes techniques

- Règles structurantes : CAP-006 (un fournisseur unique, un type, une version majeure par capacité), CORE-003 (les registres n'importent aucun composant Core hors Storage), PERM-006, PERM-007, COMPAT-003, LC-006.
- Un registre ne **juge** jamais : CapabilityRegistry décrit, AuthorizationRegistry stocke ; l'évaluation revient au PermissionManager (05-02).
- **Interdiction de modifier `documentation/`** (architecture, ui, design-system) : toute correction nécessaire est signalée dans le compte rendu, jamais appliquée.
- Si une tâche nécessite de modifier un composant d'une phase précédente (ex. SDK de 03-01, LifecycleManager de 02-04) : expliquer pourquoi, identifier les conséquences, proposer la correction dans le compte rendu ; si la correction remet en cause une décision VALIDATED, demander une validation humaine avant d'appliquer.
- **Aucun commit ni push git automatique** ; vérifier l'état du dépôt avant de commencer.
- Les choix non tranchés par les documents ou le journal des décisions sont listés dans le compte rendu et référencés à `prompts/reports/decisions-journal.md`, jamais arbitrés localement.
- Code typé, gestion explicite des erreurs, interfaces publiques documentées, pas de sur-ingénierie ; TDD chaque fois que pertinent.

## 7. Fichiers et composants concernés

- Core : `orbit.core.capabilities` (CapabilityRegistry), `orbit.core.authorization` (AuthorizationRegistry), `orbit.core.audit` (AuditLog) — noms définitifs alignés sur l'arborescence créée en 01-01.
- SDK : extension de `orbit.sdk` (sous-contexte `ctx.capabilities.expose`).
- Storage : migration de `orbit.db` (tables capabilities/grants) + stockage d'audit.
- Aucun composant UI dans ce prompt.

## 8. Tests attendus

Unitaires et d'intégration, au minimum :

1. **Cycle de vie d'une capacité** aligné sur les transitions : Activate → capacité enregistrée et `available` ; Stop → capacité retirée **avant** `on_stop` (vérifier l'ordre réel d'exécution, pas seulement le résultat) ; Pause → `CapabilityUnavailable` côté appelant ; échec d'Initialize → aucune inscription résiduelle (compensation).
2. **Cycle de vie d'une grant** : création par décision humaine, suspension à la désinstallation du consommateur, restauration à la réinstallation après confirmation, révocation, non-propagation d'une grant `@1` vers `@2` (COMPAT-003).
3. **Append-only** : tenter de modifier ou supprimer une entrée d'audit échoue (cas d'échec explicite, pas seulement l'écriture nominale) ; une entrée contient principal, objet, décision, contexte et résultat.
4. **SDK** : `expose` hors Initialize échoue ; `expose` en double (même ref) est rejeté ; le fournisseur enregistré est l'identité vérifiée, pas une identité déclarée par le plugin (tentative d'usurpation → rejet).
5. **Découplage** : une capacité existe sans grant ; une grant existe sans capacité active (fournisseur désinstallé) — aucun invariant rompu.

## 9. Critères d'acceptation

1. Un plugin peut exposer une capacité via `ctx.capabilities.expose` pendant Initialize et elle apparaît dans le CapabilityRegistry avec fournisseur, type, version et contrat.
2. Un Stop retire la capacité du registre avant `on_stop` et un appelant reçoit `CapabilityUnavailable` (pas une exception brute).
3. Une grant est persistée dans `orbit.db`, survit à un redémarrage d'Orbit, et porte un état `active` / `suspended` / `revoked`.
4. La désinstallation du consommateur suspende ses grants sans les supprimer ; la réinstallation les restaure après confirmation.
5. Une grant créée pour `@1` n'autorise pas `@2` de la même capacité.
6. Aucune entrée de l'AuditLog ne peut être modifiée ou supprimée par le Core ; chaque accès ou changement de grant y figure.
7. Le CapabilityRegistry et l'AuthorizationRegistry n'importent aucun composant Core hors Storage (CORE-003 vérifié).

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés, composants concernés, tests exécutés et résultats (y compris les cas d'échec volontaires), critères d'acceptation validés avec preuve, risques identifiés, décisions nécessitant une intervention humaine (ex. emplacement physique de l'audit, politique de rétention initiale).

- **VALIDATED** : les trois registres respectent DEC-V13, PERM-006/007, COMPAT-003 et passent les tests.
- **PARTIAL** : travail partiel avec restes identifiés (ex. export d'audit différé) listés.
- **BLOCKED** : prérequis manquant ou incohérence bloquante avec la documentation.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- `prompts/README.md` et les fichiers de prompts.
- Le contrat SDK livré en 03-01 au-delà de l'ajout documenté de `ctx.capabilities.expose` ; le LifecycleManager ; le LoggingSystem.
- Aucune décision VALIDATED (DEC-V13, PERM-003, PERM-005).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas fusionner CapabilityRegistry et AuthorizationRegistry « par simplicité » : le découplage (11 §1) est une décision VALIDATED — une grant peut survivre, suspendue, à une désinstallation, ce qui est impossible si les deux sont une seule table.
- Ne pas déléguer l'append-only à la seule bonne foi du code applicatif : garantir qu'aucun chemin (Core, administration, UI) n'expose de mise à jour ou suppression d'entrée d'audit.
- Ne pas oublier le cas « fournisseur désinstallé, grant conservée » : la grant reste stockée mais doit être sans effet, sans lever d'erreur sur la capacité inexistante lors des listages.
- La reconstruction du CapabilityRegistry à chaque activation (11 §1) ne doit pas créer de fenêtre où une capacité active paraît absente pendant un Stop réussi : retrancher avant `on_stop`, jamais après.
- Vérifier la distinction event `event:publish:<pattern>` / `event:subscribe:<pattern>` comme objets de grant (12 §1) : c'est le fondement de l'exception « espace d'événements propre » appliquée en 05-02.
