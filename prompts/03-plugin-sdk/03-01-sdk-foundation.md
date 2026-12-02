# PROMPT 03-01 — Socle du Plugin SDK (paquet `orbit.sdk`)

| | |
|---|---|
| **Identifiant** | 03-01 |
| **Phase** | 03 — Plugin SDK |
| **Ordre** | 16 / 51 |
| **Prérequis** | 02-06 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins : le Core fournit les mécanismes et n'implémente aucun métier (ARCH-001). Les plugins n'accèdent au Core qu'au travers du SDK, paquet `orbit.sdk`, qui constitue la seule interface publique et versionnée entre un plugin et le Core (ARCH-002) ; la communication directe entre plugins est interdite (ARCH-003). Le SDK est distribué avec le Core, partagé par tous les plugins in-process (DEC-V04), et versionné en SemVer indépendamment du Core (DEC-P10, SDK-005). La phase 02 a livré un système de plugins fonctionnel (manifeste, registre, loader, LifecycleManager, installation, PluginManager) : ce prompt construit le contrat que les plugins consommeront, sans toucher au comportement de la phase 02.

## 2. Objectif

Créer le paquet `orbit.sdk` : contrats publics (PluginContext, services, erreurs canoniques, utilitaires de cycle de vie), proxys d'identité et d'encadrement, et la vérification matérielle de la frontière Core/SDK. Les surfaces `api`, `tools`, `mcp`, `capabilities` et `permissions` ne sont PAS exposées dans cette version (elles arrivent en phases 05–08) ; leur absence est documentée dans la politique d'évolution SemVer du SDK.

## 3. Prérequis à vérifier

- Prompt **02-06 VALIDATED** : PluginManager, LifecycleManager et tests d'intégration de la phase 02 fonctionnent (activate → stop → disable → uninstall d'un plugin factice).
- Les composants 01-02 à 01-06 existent (bootstrap, EventBus, ConfigurationManager, LoggingSystem, StorageManager) avec leurs tests verts.
- Les fichiers `prompts/reports/00-01-audit-report.md` et `prompts/reports/decisions-journal.md` sont présents ; consulter le journal pour toute décision affectant le SDK (version de Python, mode d'exécution par défaut).

Si un prérequis manque : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/architecture/07-plugin-sdk.md` — **intégralement** : PluginContext (§2), contrats de services (§3.1–3.3, 3.6, 3.10), cycle de vie côté plugin (§4), versionnage (§5), règles d'usage (§6), erreurs canoniques (§7), registre SDK-001..005.
2. `documentation/architecture/04-plugin-architecture.md` §3 (contrat de la classe de plugin et des callbacks) et §4 (ressources du plugin, STRUCT-003).
3. `documentation/architecture/09-runtime-and-dependencies.md` §2 (modèle d'exécution in-process, DEC-P02, sync/async).
4. `documentation/architecture/15-configuration-and-storage.md` §2.2–2.3 (config plugin, `on_change`) et §3 (API SDK de stockage document/KV, STOR-001..004).
5. `documentation/architecture/03-core-components.md` §4 (politique transverse des proxys : identification → autorisation → encadrement → audit, CORE-006) et §6 (LoggingSystem).
6. `documentation/architecture/18-versioning-and-compatibility.md` (politique SemVer, dépréciation).

## 5. Tâches à réaliser

1. **Paquet `orbit.sdk` distinct du core** : package séparé (répertoire/projet propre), version `1.0.0` initiale en SemVer (DEC-P10, SDK-005), publiable indépendamment. Le SDK ne dépend d'aucun module interne du Core.
2. **PluginContext** : identité lecture seule injectée par le Core — `plugin_id`, `plugin_version`, `instance_id` (unique par activation), `sdk_version` — et sous-contextes de services. L'identité est émise par le Core, infalsifiable par le plugin (SDK-001, DEC-P08) : construire l'objet de sorte qu'un plugin ne puisse pas altérer ces champs.
3. **Invalidation au Destroy** (SDK-002) : après Destroy, tout appel de service lève `PluginUnloadedError` — aucun effet fantôme (raccorder à l'étape Destroy du LifecycleManager de 02-04).
4. **Erreurs canoniques du SDK** (07 §7) : `PermissionDenied`, `CapabilityNotFound`, `CapabilityUnavailable`, `OperationTimeout`, `PluginUnloadedError`, `QuotaExceeded` — exceptions publiques du paquet, documentées ; les exceptions internes du Core ne fuient jamais dans le SDK.
5. **SDK-003** : les méthodes bloquantes existent en versions sync ET async ; async recommandé dans la boucle (DEC-P02).
6. **Service `logger`** : logger corrélé — `plugin_id` et `invocation_id` injectés par le proxy, le plugin ne peut pas usurper la source (03 §6).
7. **Service `config`** : valeurs fusionnées (defaults du manifeste < fichier du plugin < overrides globaux), validées par le schéma ; `get()` et `on_change()` (callback `ConfigChange`, désabonnement renvoyé) — câblé sur le ConfigurationManager de 01-04 (CFG-001/002).
8. **Service `storage`** : PluginStorage document/KV (get/set/delete/query, transaction, blobs) qui DÉLÈGUE au StorageManager de 01-06 ; isolation stricte à l'espace du plugin (STOR-001) ; en prévision du subprocess, aucune opération ne lit directement le fichier SQLite côté plugin (STOR-002).
9. **Service `resources`** : lecture des assets du dossier du plugin (`assets/`), chemins résolus et sandboxés par le Core (STRUCT-003). Inclure le **catalogue de ressources d'i18n** exigé par I18N-001 (audit 00-01, AUD-023) : clés externalisées, pluriels, placeholders — sans lui la règle « zéro texte en dur » est inapplicable aux plugins ; il sera consommé par le descriptif déclaratif des vues (03-06).
10. **Service `events`** : `publish(type, data)` et `subscribe(pattern, handler, buffered=True)` au travers des proxys de l'EventBus de 01-03 (CORE-005 : un abonné lent ne bloque jamais un producteur). **TEMPORAIRE ET EXPLICITE** : la vérification d'autorisation de publication/abonnement est limitée dans cette version à l'espace propre du plugin (`event:<id>.*` par défaut, refus hors espace) ; le contrôle complet par le PermissionManager (autorisations par type d'événement, 12 §5, ARCH-004) arrive en phase 05 — marquer ce périmètre dans le code et la documentation du SDK comme provisoire, à ne pas considérer comme un choix d'autorisation final.
11. **Utilitaires de cycle de vie** (`ctx.lifecycle`) : `create_task(name, cancel_on_stop)` , `spawn_thread(name, target)`, `on_state_change(callback)`, `set_health(report)` — tout ce qui est créé via `lifecycle` est INVENTORIÉ (registre des tâches/threads par instance), pour le Stop forcé et le futur HealthMonitor (PLUGIN-CLS-004, 07 §4).
12. **Surfaces non exposées** : `api`, `tools`, `mcp`, `capabilities`, `permissions`, `secrets` ne sont PAS présentes sur le PluginContext. Documenter dans le SDK (CHANGELOG + docstring du PluginContext) la trajectoire d'évolution SemVer : ces sous-contextes seront ajoutés en versions mineures rétrocompatibles (ajout = mineure, DEC-P10, 18).
13. **Frontière matérielle ARCH-002** : garantir qu'aucun import `orbit.core.*` ni `orbit._*` n'est possible depuis le SDK ni depuis un plugin — par un paquet séparé et/ou une vérification d'imports automatisée (test de non-import + lint). Le SDK ne révèle que des contrats publics versionnés.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** (architecture, ui, design-system) : toute correction nécessaire passe par une proposition soumise à validation humaine.
- Si l'exécution nécessite de modifier un composant d'une phase précédente (01-02 à 01-06, 02-01 à 02-06) : expliquer pourquoi, identifier les conséquences, proposer la correction, et demander une validation humaine si une décision VALIDATED est remise en cause.
- Pas de commit ni de push git automatiques ; vérifier l'état du dépôt avant toute modification.
- Règles à respecter : SDK-001 à SDK-005, CORE-004/005/006, STOR-001..004, STRUCT-003, PLUGIN-CLS-004/005, GLOB-003 (garde-fou sur les entrées encadrées), DEC-P02/P08/P10, DEC-V04. Découverte ≠ autorisation (ARCH-004) : aucun cache de décision d'autorisation.
- Le SDK n'exécute jamais de logique métier et ne décide d'aucune autorisation lui-même : il applique la séquence des proxys (03 §4).
- Code typé, lisible, gestion explicite des erreurs, interfaces publiques documentées ; TDD chaque fois que pertinent.

## 7. Fichiers et composants concernés

- Créés : paquet `orbit.sdk` (contrats, proxys, erreurs, lifecycle, docstring/CHANGELOG) dans la structure définie par 01-01.
- Modifiés : LifecycleManager de 02-04 uniquement pour le branchement Destroy → invalidation du contexte (prévenir dans le compte rendu si d'autres retouches sont nécessaires).
- Créés : suite de tests unitaires et de contrat du SDK.

## 8. Tests attendus

- **Unitaires** : identité immuable (tentative de mutation rejetée) ; erreurs canoniques levées aux bons moments ; config fusion + `on_change` ; storage isolé (échappement de chemin refusé et journalisé — cas d'échec) ; resources sandboxées (chemin relatif hors `assets/` refusé — cas d'échec) ; inventaire lifecycle (tâche créée puis annulée au Stop, thread enregistré puis arrêté).
- **SDK-002** : après Destroy, chaque service lève `PluginUnloadedError` (tester les six familles, pas seulement storage — cas d'échec).
- **SDK-003** : chaque méthode bloquante a ses variantes sync et async ; une méthode sync longue exécutée dans la boucle est détectée/encadrée selon DEC-P02.
- **Contrat** : un « faux plugin » (double de test consommant le SDK comme le ferait un vrai plugin, sans importer le Core) exécute un cycle complet Initialize → Start → Stop → Destroy via le LifecycleManager : inscriptions, logs corrélés, événements publiés/abonnés, stockage persistant, invalidation au Destroy.
- **Non-import (ARCH-002)** : test automatisé qui échoue si un module du SDK ou d'un plugin de test importe `orbit.core.*` ou `orbit._*` (cas d'échec).
- **Échecs à couvrir** : handler d'événement qui lève (ni producteur ni autres abonnés affectés, CORE-005) ; stockage hors espace du plugin ; timeout d'opération encadrée → `OperationTimeout`.

## 9. Critères d'acceptation

1. Le paquet `orbit.sdk` existe, est versionné SemVer, et n'importe aucun module interne du Core (vérification automatisée verte).
2. Un plugin de test consomme le SDK de bout en bout (contrat) sur un cycle de vie complet, sans autre interface.
3. L'identité injectée est non falsifiable, et tout appel après Destroy lève `PluginUnloadedError`.
4. Les six erreurs canoniques du SDK (07 §7) sont implémentées et documentées.
5. Les services logger, config, storage, resources, events et lifecycle sont fonctionnels et conformes aux règles citées.
6. Aucune surface `api/tools/mcp/capabilities/permissions/secrets` n'est exposée, et la trajectoire d'évolution SemVer est documentée dans le SDK.
7. Le périmètre d'autorisation provisoire d'`events` est marqué explicitement (code + doc) comme temporaire jusqu'à la phase 05.
8. Aucune documentation et aucun fichier hors périmètre n'a été modifié.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés, composants concernés, tests exécutés et résultats (y compris les échecs restants), critères d'acceptation validés avec preuve, risques identifiés, décisions nécessitant une intervention humaine (notamment toute retouche du LifecycleManager de 02-04).

- **VALIDATED** : paquet SDK complet, tests unitaires et de contrat verts, frontière ARCH-002 vérifiée, aucune modification hors périmètre.
- **PARTIAL** : services livrés partiellement ; les restes sont listés dans le compte rendu.
- **BLOCKED** : prérequis manquant ou décision requise non tranchée (journal des décisions).

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- Les autres fichiers de `prompts/` (README, prompts, rapports).
- Les surfaces hors périmètre : registres et machinerie des phases 05–08 (permissions, outils, MCP, API des plugins) — ne pas les pré-implémenter.
- Les décisions VALIDATED (DEC-V02/V03/V04/V11) ; toute remise en cause passe par le commanditaire.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas transformer le SDK en couche « aimante » qui finirait par réexposer l'implémentation interne : seuls les contrats publics versionnés traversent la frontière (ARCH-002, 18).
- L'invalidation SDK-002 doit couvrir les références conservées par le plugin (proxys capturés dans des closures, callbacks `on_change`/`subscribe` non désabonnés) : tester ces cas de fuite.
- Le service `events` temporaire est le risque principal de dérive : sans marquage explicite, un plugin de démonstration pourrait dépendre d'un comportement d'autorisation qui changera en phase 05 (et serait alors un changement cassant à corriger).
- Ne pas implémenter `ctx.secrets` « en attendant » (OQ-07) : son absence est un choix, le référencer dans la doc du SDK.
- Le registre des tâches (PLUGIN-CLS-004) est la matière première du futur HealthMonitor (10-01) : concevoir les structures pour qu'il puisse les consommer sans refonte.
