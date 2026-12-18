# 14-01 — Jeton loopback dans l'UI web

- **Statut proposé** : DONE
- **Date** : 2026-12-18
- **Portée** : UI web déployée (servie par le Core), sans modification du Core.

## Résumé

L'UI web déployée ne portait jamais le jeton loopback : `tokenProvider` valait
`() => null` / `() => ''` partout et `coreToken()` n'est injecté que par le
shell desktop Tauri (13-02) ou par le proxy Vite en développement. Chaque
appel d'administration recevait donc `401 UNAUTHENTICATED` (API-AUTH-001,
OQ-05/DEC-V23) et les pages restaient vides.

Correctif : l'utilisateur colle une fois le jeton dans **Paramètres >
Connexion**. Il est stocké dans `localStorage` (clé namespacée
`orbit.ui.loopback-token`), puis utilisé par tous les clients HTTP
(`Authorization: Bearer`) et par le WebSocket d'événements (`?token=`, un
navigateur ne pouvant pas poser d'en-tête sur le handshake). Quand le Core
répond 401, un bandeau « Core authentication required » renvoie vers cet
écran au lieu de laisser une UI vide.

Aucun jeton n'est injecté dans le HTML servi par le Core, aucun cookie n'est
posé, et le Core continue d'exiger le jeton à chaque requête.

## Fichiers créés

| Fichier | Rôle |
|---|---|
| `ui/src/services/auth-token.ts` | Service de jeton : lecture/écriture/suppression `localStorage`, état réactif, priorité, marquage 401 |
| `ui/src/components/settings/ConnectionSettings.vue` | Section Paramètres > Connexion (champ masqué, Save, Clear confirmé, statut, aide) |
| `ui/src/components/CoreAuthBanner.vue` | Bandeau d'authentification avec lien vers Paramètres > Connexion |
| `ui/tests/auth-token.spec.ts` | Vitest du service (set/get/clear, trim, réactivité, priorité, 401) |
| `ui/tests/core-api-token.spec.ts` | Vitest HTTP + WebSocket : jeton UI, priorité, en-tête/`?token=`, 401 |
| `ui/tests/connection-settings.spec.ts` | Vitest de la section Paramètres (statut, save, clear confirmé) |
| `ui/tests/auth-banner.spec.ts` | Vitest du bandeau et du marquage 401 via `/health` |
| `tests/e2e/test_web_ui_auth.py` | E2E réel Core + Vite sans injection de jeton + Chromium |
| `prompts/reports/14-01-web-ui-auth-report.md` | Ce rapport |

## Fichiers modifiés

| Fichier | Changement |
|---|---|
| `ui/src/services/core-api.ts` | Priorité `provider explicite > jeton UI > injection desktop` ; marquage 401 |
| `ui/src/services/core-events.ts` | Même priorité pour l'URL WebSocket (`?token=`) |
| `ui/src/services/health.ts` | Utilise le jeton effectif et marque un 401 |
| `ui/src/components/AppShell.vue` | Monte `CoreAuthBanner` |
| `ui/src/components/settings/SettingsPage.vue` | Catégorie `connection` affichable même quand le Core refuse le reste de la page |
| `ui/src/services/settings.ts` | Catégorie `connection` dans la navigation Paramètres |
| `ui/src/i18n/en.ts` | Chaînes du bandeau et de Paramètres > Connexion |
| `ui/tests/settings-page.spec.ts` | 10 catégories au lieu de 9 |
| `tests/e2e/test_settings_page.py` | 10 catégories au lieu de 9 |
| `tests/e2e/slice_harness.py` | `token_file` optionnel pour couper l'injection du proxy Vite dans l'E2E |
| `BUILD.md` | Note d'usage après `scripts/deploy-local.sh` |

## Décisions

1. **Où est stocké le jeton** : `localStorage`, clé
   `orbit.ui.loopback-token` (même famille que les préférences `orbit.ui.*`).
   Le champ est de type `password` et le jeton n'est jamais réaffiché ni
   journalisé. Suppression après confirmation (CONFIRM-001).
2. **Priorité** : `tokenProvider` explicite (seams de test / hôte embarqué) >
   jeton saisi dans l'UI > `coreToken()` (injection desktop). Le repli est
   centralisé dans `CoreAdminApiClient.send`/`sendArchive`,
   `CoreEventsClient.buildUrl` et `fetchHealth`, donc tous les clients
   existants en bénéficient sans changer chaque construction.
3. **WebSocket** : `?token=` est ajouté à l'URL ; le Core l'accepte déjà
   (`core/src/orbit/core/api/auth.py`, `token_from_websocket`). Aucun
   changement backend.
4. **401 explicite** : `errorFrom` (HTTP) et `fetchHealth` marquent l'état
   « rejected » ; le bandeau s'affiche. Il n'apparaît pas sans 401 pour ne pas
   être un faux positif quand le proxy de développement injecte le jeton.
5. **Paramètres > Connexion disponible sans Core** : la catégorie contourne
   l'état de chargement/erreur de la configuration, sinon un 401 rendrait le
   formulaire de jeton inaccessible (cercle vicieux). Après sauvegarde, la
   configuration est rechargée.

## Tests exécutés et résultats exacts

| Commande | Résultat |
|---|---|
| `cd ui && npm run typecheck` | PASS |
| `cd ui && npm run lint` | PASS |
| `cd ui && npm run test` | PASS — 45 fichiers, 416 tests |
| `npx vitest run tests/{auth-token,core-api-token,connection-settings,auth-banner}.spec.ts` | PASS — 24 tests |
| `uv run pytest tests/e2e/test_web_ui_auth.py -q` | PASS — 1 test, 12,07 s |
| `uv run pytest tests/e2e/test_settings_page.py -q` | PASS — 5 tests, 20,22 s |
| `scripts/run-tests.sh lint` | PASS — ruff, format, mypy (172 fichiers) |
| `scripts/run-tests.sh` (suite complète) | 1658 passed, 4 failed en 568,85 s |
| Relance isolée des 4 échecs | PASS — 4 tests en 11,10 s |

Les 4 échecs de la suite complète étaient
`test_notifications_ui.py::test_critical_request_modal_defer_and_answer`,
`test_bootstrap.py::test_stop_timeout_forces_stop_without_hanging`,
`test_config_bootstrap.py::test_bootstrap_absent_config_starts_with_defaults`
et `test_config_bootstrap.py::test_bootstrap_stop_timeout_comes_from_config`.
Ils passent tous isolément : flakiness sous charge de la suite complète,
sans rapport avec ce correctif (aucun de ces chemins ne touche l'UI ni le
jeton).

## Preuve du scénario déployé

`tests/e2e/test_web_ui_auth.py` démarre un vrai Core et un vrai serveur Vite
dont le proxy n'injecte **aucun** jeton (`VITE_CORE_TOKEN_FILE` pointe vers un
fichier absent), puis vérifie dans Chromium :

1. sans jeton, le bandeau « Core authentication required » est visible ;
2. il mène à `/settings/connection`, statut « Not configured » ;
3. après collage du jeton du Core et « Save token », le statut passe à
   « Configured » ;
4. `/settings/general` affiche le port réel du Core dans le formulaire
   (donc `GET /api/core/config` a réussi avec le jeton de l'UI, le proxy
   n'en fournissant aucun) ;
5. le WebSocket `/api/core/events` observé contient `token=<jeton>` ;
6. le jeton survit à un rechargement ;
7. après suppression confirmée, le bandeau réapparaît.

## Limites et risques

- `localStorage` est lisible par le même utilisateur local : assumé et
  cohérent avec le fichier de jeton lui-même en 0600, lisible par ce même
  utilisateur. Aucun nouveau niveau d'exposition.
- Le jeton est par profil de navigateur : à recoller dans un autre
  navigateur ou après effacement du stockage. Aucun écran de rotation.
- Le bandeau dépend d'un 401 observé : si aucun appel n'a encore eu lieu,
  il n'apparaît pas. C'est volontaire pour ne pas gêner le mode développement
  où le proxy injecte le jeton.
- Le jeton n'est pas chiffré au repos dans le navigateur (pas de clé
  disponible de toute façon).
- Le proxy Vite de développement continue d'injecter le jeton ; l'E2E
  ci-dessus le désactive explicitement pour prouver le chemin déployé.

## Conformité aux règles

- `documentation/` intacte (aucune modification).
- `prompts/README.md` et les prompts inchangés ; seul
  `prompts/reports/14-01-web-ui-auth-report.md` est créé.
- Aucun commit, push, stash, checkout ou reset : tout reste non commité.
- Aucun changement de comportement du Core ni des décisions VALIDATED.

## Points à décider

- Faut-il ouvrir automatiquement Paramètres > Connexion au premier 401, ou
  garder le bandeau cliquable (comportement actuel) ?
- Faut-il afficher un indicateur d'état d'authentification dans l'en-tête
  global, en plus du bandeau ?
- Faut-il proposer un bouton « tester le jeton » qui appelle `/health` avant
  de sauvegarder ?
