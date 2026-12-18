# PROMPT 06-01 — ToolRegistry et ToolManager

| | |
|---|---|
| **Identifiant** | 06-01 |
| **Phase** | 06 — Système d'outils |
| **Ordre** | 33 / 51 |
| **Prérequis** | 05-02 VALIDATED · 00-03 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) : le système d'outils fournit un **catalogue de fonctions réutilisables** invocables par les plugins (et plus tard par les clients MCP), avec activation par plugin et vérification à chaque usage (TOOL-003). Un outil **disponible n'est pas actif pour tous** : l'activation est une décision par (consommateur, outil), révocable immédiatement. La découverte reste distincte de l'autorisation (ARCH-004) et toute invocation traverse la même séquence de proxys que toute capacité (CORE-006 : identification → autorisation → encadrement → audit), avec les quotas et l'audit du système de permissions (12 §7/§8). Les outils sont des capacités `kind: tool` dans le modèle à trois registres (11).

## 2. Objectif

Implémenter **ToolRegistry** (inventaire des outils disponibles et leurs contrats) et **ToolManager** (activation par plugin, autorisation, invocation encadrée : schéma, timeout, quotas, audit), ainsi que la surface SDK `ctx.tools`.

## 3. Prérequis à vérifier

1. Prompt **05-02 VALIDATED** : PermissionManager opérationnel (check à chaque invocation, refus par défaut, quotas, audit) — le ToolManager s'appuie dessus sans le redéfinir.
2. Registres de 05-01 VALIDATED (AuthorizationRegistry, AuditLog) ; CapabilityRegistry capable d' indexer des capacités `kind: tool`.
3. Prompt **00-03 VALIDATED** ; SDK 03-01 avec PluginContext et erreurs canoniques.
4. Vérifier dans `prompts/reports/decisions-journal.md` les décisions impactant les outils (notamment OQ-09 pour le périmètre — traité en 06-02, pas ici) et les défauts de quotas éventuels.

Si un prérequis manque : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/architecture/14-tool-system.md` — **intégralement** (§1 rôle et DEC-P12, §2 ToolDefinition TOOL-001/002, §3 registre et manager, §4 cycle de vie, §5 activation et partage, §7 flux d'invocation, §8 erreurs).
2. `documentation/architecture/12-permissions-and-authorization.md` — §7 (audit des outils sensibles), §8 (quotas), §3 (politique par défaut, outils natifs « sûrs »).
3. `documentation/architecture/03-core-components.md` — §4 (séquence des proxys), §3 (contrats `IToolRegistry`/`IToolManager`).
4. `documentation/architecture/07-plugin-sdk.md` — §3.5 (`ToolAccess`), §7 (erreurs canoniques).
5. `documentation/architecture/06-plugin-lifecycle.md` — §3.4 (retrait des capacités avant `on_stop`, LC-006), §3 (Initialize : moment d'enregistrement).
6. `documentation/architecture/05-plugin-manifest.md` — §2/§3 (`capabilities[] kind: tool` avec `inputSchema`, `recommends.tools`, MANIFEST-001).
7. `documentation/architecture/17-security.md` — §4 (validation des entrées, outils `dangerous`).

## 5. Tâches à réaliser

1. **`ToolDefinition`** (contrat `orbit.sdk.tools`) : `name` (unique dans l'espace du fournisseur), `provider` (attribué par le Core), `version` (SemVer), `description`, `input_schema` **obligatoire** (TOOL-001), `output_schema` (recommandé), `idempotent`, `risk` ∈ {`safe`, `effectful`, `dangerous`}, `audited` **forcé à `True` si `risk == "dangerous"`** (TOOL-002), `timeout_default` ; handler conforme à `ToolHandler`.
2. **ToolRegistry** : inventaire des outils disponibles (nom, schéma, version, fournisseur, statut actif/retiré) ; enregistrement pendant l'Initialize du fournisseur, rapproché du manifeste (MANIFEST-001) ; retrait des outils d'un fournisseur **avant** `on_stop` (LC-006, TOOL-006) ; la disponibilité suit celle du fournisseur (Pause → outils indisponibles à l'invocation).
3. **ToolManager** :
   - **Activation par (consommateur, outil)** TOOL-003 : décision utilisateur ou politique, révocable immédiatement, vérifiée à chaque invocation via le PermissionManager (jamais de cache, CAP-005) ;
   - **Découverte ≠ autorisation** : `ctx.tools.discover()` liste tous les outils actifs **avec** le statut d'autorisation de l'appelant (ARCH-004) ;
   - **Chaîne d'invocation (14 §7)** : check → validation du schéma d'entrée (**rejet avant le handler**) → timeout → exécution → audit (accès journalisé avec durée et taille) ;
   - **Outils de plugin partageables** TOOL-004 : fournisseur `plugin:A`, consommateur `plugin:B`, même chaîne d'autorisation que toute capacité (11) ;
   - **Erreurs (14 §8)** : `CapabilityNotFound` (outil retiré), `PermissionDenied` (désactivé pour l'appelant), `ValidationFailed` (schéma), `OperationTimeout`, `ToolError` (exception du fournisseur, message contenu), `QuotaExceeded`.
4. **`ctx.tools` (SDK, 07 §3.5)** : `register(definition, handler)`, `discover(pattern)`, `invoke(tool, args, timeout)`, `is_authorized(tool)` ; enregistrement uniquement pendant Initialize ; identité injectée par le proxy (SDK-001).
5. **Recommandations du manifeste** : lire `recommends.tools` et exposer les suggestions d'activation (API d'administration + événement) pour l'écran de décision — l'activation effective reste une décision humaine (PERM-002, CUI-506) ; l'UI correspondante est le prompt 06-03.
6. **Audit** : toute invocation d'outil `audited` (y compris tous les `dangerous`, TOOL-002) écrit une entrée append-only ; les refus le sont aussi (PERM-007).

## 6. Contraintes techniques

- Règles structurantes : TOOL-001 à TOOL-006, ARCH-004, CORE-006, PERM-003/005/007, SDK-001, MANIFEST-001, LC-006.
- Le ToolManager n'**autorise** pas lui-même : il délègue au PermissionManager (03 §1) ; le ToolRegistry n'autorise jamais (03 §1) et n'importe que le Storage (CORE-003).
- Aucun chemin de code privilégié : les outils des plugins et (en 06-02) les outils natifs suivent exactement ce contrat (TOOL-005, DEC-P12).
- **Interdiction de modifier `documentation/`** ; correction nécessaire → signalée dans le compte rendu.
- Si une tâche nécessite de modifier un composant d'une phase précédente (ex. séquence des proxys de 05-02, registres de 05-01) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander une validation si une décision VALIDATED est remise en cause.
- **Aucun commit ni push git automatiques.**
- Les choix non tranchés (valeurs de quotas, outil auto-autorisés « sûrs ») renvoient à `prompts/reports/decisions-journal.md` et à la politique de 12 §3 ; les implémenter comme configuration, pas comme des constantes d'arbitrage local.

## 7. Fichiers et composants concernés

- Core : `orbit.core.tools` (ToolRegistry, ToolManager) ; intégration au CapabilityRegistry (`kind: tool`) et au rapprochement manifeste (MANIFEST-001).
- SDK : sous-contexte `ctx.tools` ; ToolDefinition/ToolHandler/ToolResult dans `orbit.sdk.tools`.
- Storage : persistance des activations (grants `tool:*`) — déjà portée par l'AuthorizationRegistry.
- Pas d'UI dans ce prompt (06-03) ; pas d'outils natifs ici (06-02).

## 8. Tests attendus

Unitaires et d'intégration, au minimum :

1. **Invocation autorisée / refusée** : après activation, l'invocation passe et est auditée ; sans activation, → `PermissionDenied` **avant** le handler ; après révocation, l'invocation suivante échoue (PERM-005).
2. **Schéma invalide** : `args` non conformes → `ValidationFailed` et le handler **n'est jamais exécuté** (prouver l'absence d'appel, cas d'échec du risque principal de TOOL-001).
3. **Timeout** : handler plus lent que le timeout → `OperationTimeout`, ressources du handler arrêtées/annulées si possible, entrée d'audit avec résultat d'échec.
4. **Retrait au stop** : Stop du fournisseur → outils retirés **avant** `on_stop` ; invocation suivante → `CapabilityNotFound` (pas `PermissionDenied`) ; l'outil réapparaît après réactivation.
5. **Partage inter-plugins (TOOL-004)** : plugin B active l'outil de plugin A et l'invoque ; révocation coupe B sans affecter d'autres consommateurs.
6. **Audit** : outil `dangerous` forcément audité (test : déclaration `audited: false` + `risk: dangerous` → valeur forcée et journalisée) ; refus journalisés.
7. **Quotas** : dépassement → `QuotaExceeded`, autres consommateurs non affectés.
8. **Manifeste (MANIFEST-001)** : outil déclaré non enregistré à la fin d'Initialize → transition en échec (compensation) ; outil enregistré non déclaré → écart détecté et signalé.

## 9. Critères d'acceptation

1. Un plugin enregistre un outil pendant Initialize ; il apparaît dans `ctx.tools.discover()` avec son statut d'autorisation pour l'appelant.
2. Une invocation sans activation échoue avec `PermissionDenied` et est auditée ; une invocation activée passe la chaîne check → validation → timeout → exécution → audit.
3. Un schéma d'entrée invalide rejette l'appel avant d'atteindre le handler.
4. Le Stop du fournisseur retire ses outils avant `on_stop` ; les appelants voient `CapabilityNotFound`.
5. Un outil de plugin A peut être activé pour le plugin B via la même chaîne d'autorisation.
6. `recommends.tools` est exposé comme suggestion d'activation sans créer de droit.
7. Un outil `dangerous` est systématiquement audité, sans possibilité de désactiver l'audit.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, composants concernés, tests exécutés et résultats (y compris les cas d'échec volontaires), critères d'acceptation validés avec preuve, risques identifiés, décisions nécessitant une intervention humaine (ex. politique d'activation initiale, valeur des quotas).

- **VALIDATED** : chaîne d'invocation complète conforme à 14 §7, TOOL-001..006 vérifiés par tests, retrait au stop prouvé.
- **PARTIAL** : restes identifiés (ex. recommandations manifeste partiellement câblées) listés.
- **BLOCKED** : PermissionManager ou registres insuffisants.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et les fichiers de prompts.
- Le PermissionManager (05-02) et les registres (05-01) : consommation uniquement.
- Les composants UI de la phase 04 : aucune modification (06-03 s'en charge).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas court-circuiter le PermissionManager « parce que c'est aussi une capacité » : le ToolManager délègue le check, il n'en réimplémente pas la logique ; sinon les règles divergent entre capacités et outils.
- TOOL-001 est une défense en profondeur : la validation doit échouer **fermée** (rejet avant handler), y compris si le schéma est absent — un outil sans `input_schema` doit être refusé à l'enregistrement, pas validé à l'invocation.
- Ne pas confondre disponibilité (fournisseur actif) et activation (consommateur autorisé) : les erreurs diffèrent (`CapabilityNotFound` vs `PermissionDenied`) et l'UI de 06-03 les rend séparément (CUI-603).
- Le retrait au stop est un ordre strict (LC-006) : un appel concurrent pendant le Stop doit voir l'outil déjà retiré, jamais un état intermédiaire.
- Les outils `idempotent: false` n'ont pas de retry automatique du Core : ne pas introduire de mécanisme de rejeu implicite dans la chaîne d'invocation.
- Garder les quotas au niveau ToolManager (consommateur × outil) et s'assurer qu'ils ne comptent pas double avec ceux de 05-02 : un seul compteur par (consommateur, capacité `tool:...`).
