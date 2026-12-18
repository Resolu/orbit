# PROMPT 15-06 — Registre d'actions de vue et dispatch `invoke`

| | |
|---|---|
| **Identifiant** | 15-06 |
| **Phase** | 15 — Extensibilité de l'UI des plugins |
| **Ordre** | 63 / 68 |
| **Prérequis** | 15-02 VALIDATED · 05-02 VALIDATED · 07-02 VALIDATED |
| **Statut** | VALIDATED (2026-12-18, revue orchestrateur : 44 tests backend et 3 Vitest rejoués, IPC subprocess action rejoué, typecheck/lint verts après retrait d'un import inutilisé) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) ; les plugins n'accèdent au Core que par le SDK (ARCH-002), et chaque invocation de capacité suit la séquence identification → autorisation → encadrement → audit (CORE-006, ARCH-004 : découverte ≠ autorisation, aucun cache). Le descriptif `orbit.view/1` permet déjà à un bouton de référencer une action `invoke` (`handler`, `invocation_id`), mais la route `POST /api/plugins/{plugin_id}/ui/invoke` répond aujourd'hui un échec fermé `CAPABILITY_UNAVAILABLE` : aucun registre de handlers n'existe (`core/src/orbit/core/api/plugin_ui_routes.py`).

C'est le manque n°1 constaté par un plugin réel (`next_step.md` §3.1) : un bouton « Lancer l'analyse » s'affiche mais ne peut rien déclencher. Ce prompt livre le chaînon manquant : le plugin enregistre ses handlers d'action via le SDK, le Core les invoque depuis la route, avec permission, timeout, audit et gestion des erreurs.

## 2. Objectif

Permettre à un plugin d'enregistrer des handlers d'action de vue à l'Initialize (`ctx.ui.register_action`), et à `POST …/ui/invoke` de les exécuter de façon encadrée (permission, timeout, concurrence, idempotence, audit), en in-process comme en subprocess, avec une réponse typée et des erreurs canoniques qui ne fuient jamais l'intérieur du plugin.

## 3. Prérequis à vérifier

- 15-02 VALIDATED : `ctx.ui` étendu, manifeste web.
- 05-02 VALIDATED : `PermissionManager`, séquence CORE-006.
- 07-02 VALIDATED : authentification loopback, audit par requête.
- 03-05 VALIDATED : mode subprocess et IPC (`orbit.ipc/1`).
- `prompts/reports/15-01-plugin-web-ui-spec.md` VALIDATED : contrat exact de `action.invoke` et de la réponse.
- Dépôt propre (hors `next_step.md`).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `prompts/reports/15-01-plugin-web-ui-spec.md` § actions.
- `next_step.md` §3.1–3.2 (lecture seule).
- `documentation/architecture/03-core-components.md` § CORE-006, `12-permissions-and-authorization.md` §5, `07-plugin-sdk.md` §3.10, `10-api-gateway.md` §9.
- `documentation/ui/15-plugin-ui-integration.md` §2.
- Code : `core/src/orbit/core/api/plugin_ui_routes.py`, `core/src/orbit/core/ui/descriptors.py`, `core/src/orbit/core/sdkhost/providers.py` (`SdkUiProvider`), `core/src/orbit/core/sdkhost/factory.py`, `sdk/src/orbit/sdk/ui.py`, `sdk/src/orbit/sdk/_host.py`, `sdk/src/orbit/sdk/host/providers.py` (`IpcUiProvider`), `core/src/orbit/core/sdkhost/ipc*` (protocole), `ui/src/services/view-descriptors.ts`, `ui/src/components/plugin-view/PluginViewHost.vue`.

## 5. Tâches à réaliser

### 5.1 SDK

1. `UiAccess.register_action(name, handler)` :
   - uniquement pendant `on_initialize` (même règle que `register_view`, CUI-1501) ;
   - `name` conforme au motif des identifiants (réutiliser celui du descriptif), unique par plugin ;
   - `handler` callable `Mapping[str, Any] -> Any` (sync ou async), documenté ;
   - enregistrement réversible dans le ledger du contexte (LC-006) : unregister au Stop/compensation ;
   - erreurs SDK canoniques (`UiRegistrationError`, `ValidationFailed`, `CapabilityUnavailable`).
2. Étendre `UiProvider` (`_host.py`) avec `register_action(plugin_id, name, handler)` / `unregister_action(...)` (défauts fermés pour les déploiements non câblés).

### 5.2 Core

3. Nouveau `core/src/orbit/core/ui/view_actions.py` : `ViewActionRegistry`
   - `register(plugin_id, name, handler, *, source="in-process"|"subprocess")`, `unregister`, `drop_plugin`, `resolve(plugin_id, name)` ;
   - thread-safe ; un handler par `(plugin_id, name)` ; doublon refusé ;
   - abonnement au cycle de vie pour le retrait (mêmes états serveur que `descriptors.py`).
4. `SdkUiProvider.register_action/unregister_action` : appelle le registre avec l'identité vérifiée du plugin (jamais fournie par le plugin, PERM-004).
5. Mode subprocess : relayer l'invocation au processus du plugin par un message IPC dédié (`ui/invokeAction` ou équivalent du protocole `orbit.ipc/1`), avec `invocation_id`, `handler`, `args`, timeout, et remontée du résultat/erreur. Le handler s'exécute dans le processus du plugin ; le Core ne l'exécute pas. Mettre à jour le schéma IPC, le Host Agent et les tests de contrat IPC.
6. Câblage dans `factory.py`/`app.py` : registre créé et attaché à `server.app.state.view_action_registry` (ou au registre de descripteurs), accès au `PermissionManager`, au budget d'exécution et au journal d'audit.

### 5.3 Route `POST /api/plugins/{plugin_id}/ui/invoke`

7. Valider la requête (pydantic existant) : `view_id` publié, `action` existant dans le descriptif, `invocation_id` UUID v4, `args` bornés (taille, profondeur, types JSON).
8. Séquence par requête :
   - authentification loopback (existante) ;
   - la vue appartient au plugin et est servie ; la permission de l'action est celle de la vue (navigation, CUI-317), vérifiée sans cache pour le principal — aucun second système de permissions (BRIDGE-008) ;
   - résolution du handler depuis le descriptif (`actions[action].handler`) puis du registre ;
   - handler inconnu → `NOT_FOUND`/`VALIDATION_FAILED` typé ; registre absent → `CAPABILITY_UNAVAILABLE` (comportement actuel conservé si non câblé) ;
   - exécution encadrée : timeout (constante, ex. 30 s), concurrence maximale par vue (ex. 1) ou par plugin (ex. 4), `asyncio.to_thread` pour un handler sync in-process, annulation coopérative documentée ;
   - audit : plugin, vue, action, `invocation_id`, principal, décision, durée, résultat (succès/échec) sans les args ni le payload complets si 15-01 les juge sensibles ;
   - réponse `{ invocation_id, status: "completed"|"failed", payload?, error? }` ; exception du plugin → `PLUGIN_ERROR` masqué (ni stack, ni chemin), `request_id` présent ;
   - idempotence : un `invocation_id` déjà en cours → `CONFLICT` typé ; déjà terminé → réponse mémorisée (durée bornée) ou `CONFLICT` documenté ; jamais une double exécution.
9. Ne pas injecter implicitement le payload dans le descriptif : le plugin reste propriétaire de son `state`/`payloads` ; la réponse est consommée par le Host (et peut être republiée par le plugin s'il le souhaite). Documenter ce choix.

### 5.4 UI

10. `ui/src/services/view-descriptors.ts` : typage de la réponse d'invocation (`status`, `payload`, `error`) et mapping des erreurs.
11. `PluginViewHost.vue` : après une action `invoke`, utiliser la réponse (rafraîchir les nœuds ciblés par `on.success.refresh` par GET, afficher l'erreur via toast/état d'échec), état `loading` du bouton déjà existant, pas de double clic (désactivation pendant l'appel).

## 6. Contraintes techniques

- CORE-006 et ARCH-004 : permission vérifiée à chaque invocation, aucun cache.
- Le handler est du code de plugin : il ne doit jamais s'exécuter dans le processus du Core pour un plugin subprocess, ni recevoir d'objet Core (seulement des données JSON).
- Timeout réel : un handler bloqué ne doit pas bloquer l'événementiel ni les autres requêtes (thread/limite).
- Erreurs : format commun arch. 10 §9, jamais de stack, chemin, secret ou exception brute du plugin.
- `documentation/` intouchable (DEC-J05).
- Compatibilité : les descriptifs existants sans actions `invoke` restent valides ; la route conserve un échec typé si le registre n'est pas câblé.
- Code typé, testé, sans sur-ingénierie.

## 7. Fichiers et composants concernés

- Core : `core/src/orbit/core/ui/view_actions.py` (nouveau), `api/plugin_ui_routes.py`, `sdkhost/providers.py`, `sdkhost/factory.py`, `app.py`, `ui/descriptors.py` (consultation des actions), éventuel schéma IPC.
- SDK : `sdk/src/orbit/sdk/ui.py`, `_host.py`, `host/providers.py`, `version.py`.
- UI : `ui/src/services/view-descriptors.ts`, `ui/src/components/plugin-view/PluginViewHost.vue`, i18n.
- Tests : `tests/unit/test_view_actions.py`, `tests/unit/test_plugin_ui_routes.py`, `tests/integration/test_view_action_dispatch.py`, `tests/unit/sdk/test_ui.py`, tests IPC, `ui/tests/plugin-view-actions.spec.ts`.

## 8. Tests attendus

Tests réels, exécutés :
- **SDK** : enregistrement en Initialize, refus hors Initialize, nom invalide, doublon, désenregistrement au Stop (ledger), provider non câblé.
- **Régistre** : register/resolve/drop, thread safety, doublon, cycle de vie.
- **Route** : action valide → handler exécuté et payload retourné ; handler inconnu ; action inconnue du descriptif ; vue non publiée ; UUID invalide ; args trop gros ; registre non câblé → `CAPABILITY_UNAVAILABLE` ; permission de vue refusée ; exception du plugin → `PLUGIN_ERROR` masqué avec `request_id` ; timeout ; double invocation simultanée → une seule exécution ; audit écrit.
- **Subprocess** : un plugin subprocess enregistre un handler, le Core l'invoque par IPC, le résultat revient, l'arrêt du plugin retire le handler (si l'infrastructure subprocess de test existe ; sinon test de contrat IPC + test d'intégration simulé, et le signaler honnêtement).
- **UI** : réponse exploitée, rafraîchissement ciblé, erreur affichée, pas de double clic.
- `scripts/run-tests.sh lint` vert ; suite complète à la fin.

## 9. Critères d'acceptation

1. Un plugin enregistre une action et un clic de bouton déclenche réellement son handler, avec payload retourné.
2. Les refus (permission, handler inconnu, vue inconnue, timeout, double invocation) sont typés et testés.
3. Une exception du plugin ne fuit ni stack, ni chemin, ni secret.
4. L'audit de chaque invocation est présent.
5. En subprocess, le handler s'exécute dans le processus du plugin (ou une limite explicite est documentée et testée).
6. Le registre est nettoyé au Stop/désactivation.
7. `documentation/` est intacte ; aucun commit.
8. Tous les tests passent (résultats exacts dans le rapport).

## 10. Validation humaine

L'agent produit `prompts/reports/15-06-view-actions-report.md` (statut proposé, résumé, fichiers, décisions, tests exacts, AC PASS/FAIL/PARTIAL avec preuve, risques). L'orchestrateur rejoue les tests d'invocation et d'erreur avant validation. L'agent s'arrête : aucun prompt ultérieur sans validation.

## 11. Ne pas modifier

- `documentation/` (divergences → section H).
- `next_step.md`.
- `prompts/README.md`, prompts validés, `prompts/reports/decisions-journal.md`.
- Le format `orbit.view/1` (les actions existent déjà ; aucune nouvelle version ici).
- Le pipeline d'authentification loopback.
- Aucun commit, push, stash, checkout ou reset.

## 12. Livrables et points de vigilance

Livrables : `register_action` SDK, `ViewActionRegistry`, dispatch de la route, support subprocess, UI, tests, rapport.

Pièges :
- Un handler sync bloquant doit tourner hors de la boucle asyncio.
- Ne pas oublier de retirer le handler au Stop (sinon fuite et exécution après désactivation).
- L'`invocation_id` vient du client : ne jamais l'utiliser comme preuve d'identité, seulement comme clé d'idempotence.
- Ne pas sérialiser l'exception du plugin dans la réponse.
- En subprocess, le résultat doit passer par le protocole JSON-RPC existant, pas par un objet Python partagé.
