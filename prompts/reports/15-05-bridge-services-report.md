# 15-05 — Services du pont et permissions (compte rendu)

| | |
|---|---|
| **Prompt** | 15-05 (phase 15 — extensibilité de l'UI des plugins) |
| **Statut proposé** | **VALIDATED** (proposé) — les 8 critères d'acceptation du prompt sont démontrés ; limites suivies (notify.push local, action/config en couture), validation humaine requise |
| **Spécification de référence** | `prompts/reports/15-01-plugin-web-ui-spec.md` §6.4–6.7 (VALIDATED) — fait foi en cas de divergence |
| **Décision directrice** | 2026-12-18 : modèle hybride ; iframe sandboxée à origine opaque, pont `orbit.ui.bridge/1` |
| **Documentation** | `documentation/` **intacte** (DEC-J05) ; `next_step.md` non touché ; aucun commit, push, stash, checkout ou reset |

---

## 1. Résumé

Ce prompt branche les **services** du pont sur le transport de 15-04, avec un principe de refus par défaut à trois verrous : capacité déclarée au manifeste (transport), handler enregistré par le Host (table de dispatch), permission du service sous-jacent (vérifiée à l'appel, sans cache).

- **Table de dispatch** (`ui/src/services/web-bridge-methods.ts`) : une entrée par méthode v1 (`navigate`, `notify.toast`, `notify.push`, `dialog.confirm`, `events.subscribe/unsubscribe`, `action.invoke`, `api.request`, `config.get/save`, `clipboard.write`), avec capacité, permission, timeout de la spécification, sérialisation (dialogues et navigation), garde d'identité de session, schéma fermé de paramètres et handler.
- **Transport** (`ui/src/services/web-bridge.ts`) : les handlers peuvent désormais porter un timeout et une sérialisation FIFO par méthode ; une `BridgeError` levée par un service conserve son code canonique ; toute autre exception devient `PLUGIN_ERROR` sans message ni stack.
- **Intégration** (`PluginWebViewHost.vue`) : la table est créée avec la session, les capacités déclarées sont transmises à `ui.ready`, le dialogue de confirmation est rendu par le Host (hors iframe), le flux d'événements du Host n'est ouvert qu'au premier abonnement, et le démontage résout les dialogues en attente, résilie les abonnements puis ferme port, session et flux.
- **Transport des capacités** : il manquait (constat de 15-04 §8) ; la réponse de session web porte maintenant `bridge` (liste déclarée de la vue), ajout **additif** côté Core documenté en §3 et §6.

## 2. Fichiers

### Créés

| Fichier | Rôle |
|---|---|
| `ui/src/services/web-bridge-methods.ts` | Table de dispatch, schémas fermés, permissions, handlers, abonnements, disposition |
| `ui/tests/web-bridge-methods.spec.ts` | 66 tests : validation par méthode, navigation, notifications, dialogue, événements, action, API, config, presse-papiers |
| `ui/tests/web-bridge-permissions.spec.ts` | 40 tests sur le transport réel : refus sans déclaration, sans handler, acceptation ; erreurs, timeout, sérialisation |
| `prompts/reports/15-05-bridge-services-report.md` | Le présent rapport |

### Modifiés

| Fichier | Changement |
|---|---|
| `ui/src/services/web-bridge.ts` | `BridgeMethodHandlerEntry` (`handle`, `timeoutMs`, `serialized`), file FIFO par méthode, timeout par méthode, mapping `BridgeError` → code canonique, purge des files au `dispose` ; `ui.ready` n'annonce que les capacités actives |
| `ui/src/components/plugin-view/PluginWebViewHost.vue` | Table de services, capacités de session, `DsConfirmationDialog` du Host, flux d'événements paresseux, disposition complète au démontage |
| `ui/src/services/web-session.ts` | `bridgeCapabilities` (liste fermée bornée lue dans la réponse de session) |
| `ui/src/stores/notifications.ts` | `ingestBridgeNotification` : source `plugin:<id>` injectée, présentation locale (liste + toast) |
| `ui/src/i18n/en.ts` | Clé `bridge.clipboard.copied` |
| `ui/tests/plugin-web-view-host.spec.ts` | Fixture de session complétée ; test du passage capacités + table au pont ; parsing de `bridge` |
| `core/src/orbit/core/ui/web_assets.py` | `WebViewManifestDeclaration`, `load_web_view_manifest_declaration`, `bridge` transporté par la cible et la concession de session |
| `core/src/orbit/core/api/plugin_ui_routes.py` | Réponse `POST …/web-session` : champ `bridge` |
| `tests/unit/test_web_assets.py`, `tests/unit/test_plugin_ui_routes.py` | Preuve de la lecture des capacités et de leur transport |

## 3. Décisions

1. **Transport des capacités par la session web** (et non par le payload de navigation de 15-02, qui l'a délibérément exclu). Le Core sert déjà la vue web par session ; ajouter `bridge` à cette réponse est le plus petit ajout qui permette à `ui.ready` de répondre les capacités actives (§6.4) sans rouvrir un contrat validé. Le champ est additif : un ancien Core (sans `bridge`) donne `[]` côté Host, donc toutes les méthodes hors base restent refusées.
2. **Validation dans la table, enveloppe dans le protocole** : `web-bridge-protocol.ts` garde l'enveloppe fermée et les bornes JSON ; chaque service valide son schéma fermé avant tout effet de bord. Aucun import circulaire.
3. **Trois verrous distincts** : `BRIDGE_METHOD_NOT_DECLARED` (manifeste), `CAPABILITY_UNAVAILABLE` (pas de handler dans ce Host), `PERMISSION_DENIED` (service sous-jacent). Les tests nommés couvrent les trois par méthode.
4. **Permission sans cache et échec fermé** : la vérification passe par `GET /api/core/permissions/check` (`CoreAdminApiClient`), et une erreur du Core est un refus. La navigation vérifie la permission de la vue *cible* (CUI-317) et l'état actif du plugin.
5. **`navigate` prend `view_id`** (contrat §6.4), avec alias exact de route enregistrée ; le prompt disait `{ route }`, la spécification fait foi. Une route externe, `javascript:` ou `file:` n'est jamais atteignable : résolution stricte dans le registre de navigation du plugin émetteur.
6. **Événements** : seuls `event.<plugin-id>.*` et `event.<plugin-id>.<nom>.*` (et `plugin.…`) sont acceptés ; l'identifiant du plugin est échappé comme littéral. La regex littérale de §6.4 n'acceptait pas la forme simple `event.<id>.*` pourtant nommée par le prompt ; la forme simple est acceptée en plus, jamais une autre origine. Données masquées (`token`, `secret`, `password`, `authorization`, `cookie`, `api_key`), bornées à 16 Kio (troncature signalée), débit 64/s, quota 8, abonnements détruits au démontage.
7. **`action.invoke`** : branchement complet sur la route existante `POST /api/plugins/{id}/ui/invoke` avec `invocation_id` généré côté Host (UUID 36). Le registre d'actions étant livré en 15-06, la route répond aujourd'hui `CAPABILITY_UNAVAILABLE` : testé et documenté, pas présenté comme complet.
8. **`config.get/save`** : couture `BridgeConfigApi` injectable. 15-10 n'étant pas livré, aucune route n'existe : les deux méthodes répondent `CAPABILITY_UNAVAILABLE` (tests explicites) ; le chemin nominal et le refus de permission sont testés avec un service factice.
9. **`notify.push`** : source toujours injectée (`plugin:<id>`), champ `source` refusé par le schéma fermé. Faute de route HTTP de création dans le NotificationCenter, la notification est présentée localement par le store de notifications (liste + toast) et **non persistée** ; une route Core remplacerait l'adaptateur sans changer le contrat du pont.
10. **`clipboard.write`** : écriture par le service du Host (jamais par l'iframe, Permissions Policy refusée), taille ≤ 4096, toast de confirmation ; un refus navigateur devient `PERMISSION_DENIED` `reason="user-activation-required"`.
11. **`dialog.confirm`** : sérialisé par le transport, rendu par `DsConfirmationDialog` du Host, sans timeout humain ; au démontage, la table résout `false` et l'hôte ferme le dialogue.

## 4. Tests exécutés et résultats exacts

| Commande | Résultat |
|---|---|
| `npx vitest run tests/web-bridge-methods.spec.ts tests/web-bridge-permissions.spec.ts` | **106 passed** (66 + 40), 2 fichiers |
| `npx vitest run tests/plugin-web-view-host.spec.ts tests/web-bridge.spec.ts tests/web-bridge-protocol.spec.ts` | **55 passed** (14 + 27 + 14), 3 fichiers |
| `npm run test` (suite UI complète) | **51 fichiers, 581 tests passed**, 48,81 s |
| `npx vitest run tests/navigation.spec.ts` (test connu instable sous charge, isolé) | **30 passed** |
| `npm run typecheck` | OK (aucune erreur) |
| `npm run lint` | OK (`eslint . --max-warnings 0`) |
| `uv run pytest tests/unit/test_web_assets.py tests/unit/test_plugin_ui_routes.py -q` | **70 passed** |
| `uv run ruff check` + `ruff format --check` (4 fichiers Python modifiés) | OK |
| `scripts/run-tests.sh` (suite backend complète) | **1796 passed**, 4 warnings, 555,59 s |

Aucun test n'a échoué ; `navigation.spec.ts` n'a pas échoué dans la suite complète et a été rejoué isolément par précaution (vert).

## 5. Divergences prompt ↔ spécification

La spécification 15-01 fait foi ; points signalés :

1. **`navigate`** : le prompt écrit `{ route }`, la spécification `{ view_id, query? }` avec alias de route. Implémenté selon la spécification.
2. **`notify.push`** : le prompt mentionne `priority?` et `actions?` ; §6.4 ne les admet pas (les demandes d'action sont hors pont v1). Ils sont refusés comme champs inconnus.
3. **Motif d'événement** : la regex littérale de §6.4 exige un segment intermédiaire (`event.<id>.<nom>.*`) alors que le prompt nomme `plugin.<id>.*`. Les deux formes sont acceptées, aucune autre.
4. **Capacités dans `ui.ready`** : §6.4 l'exige, mais ni le payload de navigation (15-02) ni la session (15-03) ne les transportaient. Résolu par un champ `bridge` additif de la réponse de session (décision §3.1), à arbitrer.

## 6. Critères d'acceptation

| # | Verdict | Preuve |
|---|---|---|
| 1 | **PASS** | `web-bridge-permissions.spec.ts` : pour chacune des 11 méthodes, refus sans capacité (`BRIDGE_METHOD_NOT_DECLARED`), refus sans handler (`CAPABILITY_UNAVAILABLE`), dispatch si déclarée + enregistrée. `theme.get` reste disponible sans capacité. |
| 2 | **PASS** | Tests nommés par méthode (33 cas paramétrés) + cas valides ; `web-bridge-methods.spec.ts` couvre en plus la permission refusée de `navigate` et de `config.save`. |
| 3 | **PASS** | `isValidPluginApiPath` testé (`/../core`, `//`, `%2e%2e`, `https://`, `\`, longueur) ; l'URL est toujours construite en `/api/plugins/<plugin-id>` + suffixe validé, jamais une origine libre. |
| 4 | **PASS** | `parseEventPattern` refuse `event.other.*`, `ui.*`, `*` ; un événement d'un autre plugin n'est pas relayé (test réel sur le listener) ; identifiant de plugin échappé comme littéral. |
| 5 | **PASS** | `notify.push` transmet `pluginId` au service ; `{source:'plugin:evil'}` est refusé (`BRIDGE_INVALID_PARAMS`) ; les données d'événement sont masquées. |
| 6 | **PASS** | `dispose` de la table : abonnements résiliés, dialogues résolus `false` (test du dialogue en attente) ; hôte : `services.dispose()`, `settleConfirm(false)`, `bridge.dispose('host-unmount')`, `DELETE` de session, flux d'événements fermé (tests de démontage de 15-04 toujours verts). |
| 7 | **PASS** | `git status` : aucun fichier de `documentation/` ; `next_step.md` non modifié ; aucun commit, push, stash, checkout ou reset. |
| 8 | **PASS** | **106** tests UI ciblés, **581** tests UI complets, **1796** tests backend complets, typecheck, lint et ruff verts. |

## 7. Limites et risques

- **`action.invoke`** : le passage du pont est complet et testé, mais la route répond `CAPABILITY_UNAVAILABLE` tant que 15-06 n'a pas livré le registre d'actions. Le succès et le mapping d'erreur sont testés avec un invocateur injecté.
- **`config.get/save`** : indiscutablement indisponibles tant que 15-10 n'a pas livré la route ; rien n'est feint.
- **`notify.push`** : présenté localement, non persisté par le Core (aucune route de création dans le NotificationCenter). La source est injectée et bornée ; un rechargement de page perd l'entrée.
- **Capacités** : dépendent du nouveau champ `bridge` de la session. Avec un Core antérieur, la liste est vide et toutes les méthodes hors base sont refusées par défaut (comportement sûr, mais aucune méthode ne fonctionne).
- **`api.request`** : atteint tout le namespace `/api/plugins/<id>/…` du plugin, y compris ses propres routes `ui/…` ; c'est le périmètre du plugin, jamais `/api/core` ni un autre plugin. Aucune permission par route n'est ajoutée côté Host : l'ApiGateway décide.
- **Débit des toasts** : quota local de 5 par 10 s en plus de la file de toasts du Host et du débit du pont (50 req/s).
- **Pas de test navigateur réel** (E2E Playwright) pour le pont dans l'iframe : les tests jsdom valident le protocole, les schémas et le cycle de vie, pas l'application réelle du sandbox (15-11).
- **Le pont n'est pas une frontière de sécurité** : le contenu de l'iframe peut contourner le runtime ; les garanties sont la validation du parent et les décisions du Core (15-01 §4.1).

## 8. Points à décider

1. Valider le champ `bridge` additif de la réponse de session web (ou préférer un autre transport : payload de navigation, plugin detail).
2. Arbitrer `notify.push` : présentation locale assumée en v1, ou route Core de création à ajouter ultérieurement.
3. Confirmer les bornes locales non chiffrées par la spécification : quota de toasts (5/10 s), troncature d'événement `{truncated: true}`, motifs d'événement acceptant la forme simple.
4. Confirmer que `config.save` doit rester refusé par défaut tant que la permission `config:write:<plugin-id>` n'est pas accordée (comportement implémenté).

L'agent s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.
