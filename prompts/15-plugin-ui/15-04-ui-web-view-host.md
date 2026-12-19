# PROMPT 15-04 — Hôte UI sandboxé et pont côté parent

| | |
|---|---|
| **Identifiant** | 15-04 |
| **Phase** | 15 — Extensibilité de l'UI des plugins |
| **Ordre** | 61 / 68 |
| **Prérequis** | 15-03 VALIDATED · 04-07 VALIDATED |
| **Statut** | VALIDATED (2026-12-18, revue orchestrateur : 54 Vitest ciblés rejoués, typecheck/lint verts, bridge.js syntaxe OK, sandbox vérifié) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001). L'UI Host est une application Vue 3 servie par le Core (DEC-T04) ; elle rend les vues de plugins soit en mode déclaratif (`orbit.view/N`, Shadow DOM, DEC-T10/DEC-J02), soit, depuis la décision du commanditaire (2026-12-18), en mode **web** : les assets du plugin sont servis par le Core (15-03) et montés dans une **iframe sandboxée à origine opaque**.

Ce prompt réalise le côté Host du mode web : le composant conteneur, le choix du mode, le handshake et la couche de transport du pont `orbit.ui.bridge/1`. Les méthodes métier du pont (navigation, notifications, actions, événements, config) sont implémentées en 15-05 ; ici on établit le canal, sa validation, ses limites et son cycle de vie. Le Host n'exécute jamais le JS du plugin : il tourne dans l'iframe, isolé.

## 2. Objectif

Livrer `PluginWebViewHost.vue` et la couche de pont côté parent : iframe `sandbox` correcte, URL de session sans jeton, handshake par nonce puis `MessageChannel`, validation stricte des messages, corrélation requête/réponse avec timeouts et limites, renouvellement/fermeture de session, injection du thème, états loading/error/gone, démontage propre. Tests Vitest réels.

## 3. Prérequis à vérifier

- 15-03 VALIDATED : routes `web-session` (POST/renew/DELETE), service d'assets, runtime `__orbit__/bridge.js`, `theme.css`, `fonts.css`.
- 04-07 VALIDATED : `PluginViewHost.vue`, `PluginViewErrorBoundary.vue`, `PluginDisabledBanner.vue`, navigation de vues, `orbit.ui` côté Host.
- `prompts/reports/15-01-plugin-web-ui-spec.md` VALIDATED : protocole exact du pont, attributs `sandbox`, tailles/limites.
- L'UI et ses tests tournent (`cd ui && npm run test`).
- Dépôt propre (hors `next_step.md`).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `prompts/reports/15-01-plugin-web-ui-spec.md` §4.2 (iframe), §6 (pont), §7 (thème), §8 (a11y) — source de vérité.
- `documentation/ui/15-plugin-ui-integration.md` (CUI-1501..1508).
- `documentation/ui/18-responsive-and-accessibility.md`.
- `documentation/design-system/plugins/isolation.md` et `integration.md`.
- `documentation/architecture/17-security.md`.
- Code : `ui/src/components/plugin-view/PluginViewHost.vue`, `PluginViewErrorBoundary.vue`, `PluginDisabledBanner.vue`, `ui/src/services/view-descriptors.ts`, `ui/src/services/orbit-ui.ts`, `ui/src/stores/router.ts`, `ui/src/stores/navigation.ts`, `ui/src/services/preferences.ts`, `ui/src/styles/tokens.css`, `ui/vite.config.ts`.

## 5. Tâches à réaliser

### 5.1 Sélection du mode

1. Dans `PluginViewHost.vue` (ou un composant de choix dédié), router selon `view.renderer` :
   - `declarative` (ou absent) → flux existant inchangé ;
   - `web` → `PluginWebViewHost.vue` ;
   - `web` sans `web_entry` ou sans session disponible → écran « vue indisponible » avec cause lisible (jamais une iframe vide).
2. Conserver les garanties existantes : bandeau de désactivation (CUI-1505), Error Boundary confinée (CUI-1508), retrait de navigation (LC-006), page de remplacement.

### 5.2 Session et iframe

3. `ui/src/services/web-session.ts` : client HTTP des trois routes via le client Core authentifié existant, types `WebSession { sessionId, ticket, expiresAt, renewAfterSeconds, entryPath, bridgeVersion }`, erreurs typées (`401`, `403`, `404`, `409`), jamais de log du ticket.
4. `PluginWebViewHost.vue` :
   - demander la session au montage, afficher `DsLoadingState` pendant ce temps, `DsErrorState` avec « Réessayer » et lien vers Paramètres > Connexion sur 401 ;
   - générer un `nonce` de 128 bits (`crypto.getRandomValues`), construire `src = /api/plugins/{id}/ui/web/{ticket}/{entryPath}#orbit={nonce}` ; le nonce n'est jamais envoyé au serveur ni loggé ;
   - créer l'iframe avec `sandbox="allow-scripts"` **uniquement**, attribut `allow` refusant toutes les permissions (caméra, micro, géolocalisation, presse-papiers, plein écran…), `title` = `web.title` ou libellé de la vue (a11y), `referrerpolicy="no-referrer"`, dimensions définies par 15-01 ;
   - filet de chargement (timeout handshake 10 s → erreur locale), gestion `load` (réinitialisation du handshake à chaque navigation), démontage (iframe retirée du DOM, listeners retirés, port fermé, requêtes en attente rejetées, `DELETE` de la session) ;
   - renouvellement de session (`renew`) tant que la vue est affichée, conformément à `renew_after_seconds` ; échec de renouvellement → erreur locale + Retry (nouvelle session) ;
   - écouter les préférences (thème, densité, réduction de mouvement) et envoyer la notice `theme.changed` à l'iframe.
5. Ne jamais placer le jeton loopback, un cookie ou une donnée d'administration dans l'URL, les attributs ou le DOM autour de l'iframe.

### 5.3 Protocole du pont (parent)

6. `ui/src/services/web-bridge-protocol.ts` : types et validateurs stricts de l'enveloppe `orbit.ui.bridge/1` (§6.3 de la spec) : `orbit`, `id` (8..64 `[A-Za-z0-9_-]`), `method`, `params`, réponses `ok/result` ou `ok:false/error { code, message, retryable, details }`, notices `kind: "notice"`. Schémas fermés par méthode, types stricts, chaînes bornées.
7. `ui/src/services/web-bridge.ts` : classe parent
   - **handshake** : écouter `message` sur `window` ; n'accepter que `event.source === iframe.contentWindow`, `data.orbit === "orbit.ui.bridge/1"`, `kind === "hello"` et `nonce` identique ; répondre `accept` avec `port2` transféré ; ensuite n'écouter que `port1` ;
   - `request(method, params, { timeoutMs })` : corrélation par `id`, une seule réponse acceptée, rejet typé au timeout, à la fermeture du port ou à la destruction ;
   - limites : message ≤ 65 536 octets UTF-8, ≤ 32 requêtes en attente, 50 req/s rafale 100, 3 violations → fermeture `BRIDGE_*` ; messages malformés, ids inconnus, doublons, réponses non sollicitées ignorés et comptés (pas de crash) ;
   - méthode non supportée/non déclarée : erreur typée côté parent (l'application réelle est en 15-05) ;
   - `dispose()` : notice `close`, fermeture du port, rejet de toutes les attentes, idempotent.
8. Le parent ne fait jamais confiance au contenu de l'iframe : toute donnée reçue est validée (types, bornes, clés autorisées) avant d'être utilisée.

### 5.4 Runtime côté iframe

9. Compléter `__orbit__/bridge.js` (livré en 15-03) côté enfant : lecture du nonce dans le fragment, envoi de `hello`, attente d'`accept` (vérifier `event.source === window.parent` et le nonce), récupération du port, envoi de `ui.ready`, API `orbit.request(method, params)`, `orbit.on(method, handler)`, helpers de la spec (§6.8), application de `theme.changed` sur `document.documentElement` (`data-theme`, `data-density`, `data-reduced-motion`). Pas de dépendance, pas de secret.
10. Fournir un exemple d'entrée HTML minimal dans le plugin de référence (15-11) ; ici, seuls les tests unitaires du runtime peuvent être écrits.

## 6. Contraintes techniques

- `documentation/` intouchable (DEC-J05).
- Le JS du plugin ne doit jamais être évalué dans le contexte du Host (`eval`, import dynamique, injection de script dans le document parent interdits).
- Toujours vérifier `event.source` au handshake et n'échanger ensuite que sur le `MessagePort` ; ne pas se fier à `event.origin` qui vaut `"null"` pour une origine opaque.
- Respecter WCAG 2.2 AA côté Host (titre d'iframe, focus, pas de piège).
- Respecter `prefers-reduced-motion` et la densité (LAYOUT-014).
- Aucun secret dans le bundle ; aucun log de ticket ni de nonce.
- Code TypeScript strict (`exactOptionalPropertyTypes`), tests Vitest.

## 7. Fichiers et composants concernés

- Créés : `ui/src/components/plugin-view/PluginWebViewHost.vue`, `ui/src/services/web-session.ts`, `ui/src/services/web-bridge.ts`, `ui/src/services/web-bridge-protocol.ts`, `ui/tests/plugin-web-view-host.spec.ts`, `ui/tests/web-bridge.spec.ts`, `ui/tests/web-bridge-protocol.spec.ts`.
- Modifiés : `ui/src/components/plugin-view/PluginViewHost.vue`, `ui/src/types/navigation.ts` (si 15-02 ne l'a pas déjà fait), `ui/src/i18n/en.ts`, `ui/src/services/view-descriptors.ts` si la session y est ajoutée, `ui/src/components/plugin-view/shadow-styles.ts` si des styles partagés sont nécessaires.

## 8. Tests attendus

Vitest réels, exécutés :
- sélection du mode : déclaratif inchangé, web monte l'iframe, web sans session → écran d'erreur ;
- iframe : `sandbox="allow-scripts"` exact (absence des flags interdits), `allow` refusant tout, `title`, `src` sans jeton et avec fragment nonce, `referrerpolicy` ;
- handshake : message d'une autre source ignoré, nonce erroné ignoré, `hello` valide → `accept` avec port, `ui.ready` → réponse de session ;
- requêtes : réponse corrélée, timeout, port fermé, requête en double, réponse orpheline, message malformé, dépassement de taille/débit/en attente ;
- session : renouvellement, échec de renouvellement, `DELETE` au démontage ;
- cycle de vie : démontage → port fermé, attentes rejetées, iframe retirée, aucun listener résiduel ;
- thème : changement de densité/thème → notice `theme.changed` ;
- désactivation du plugin pendant la vue → bandeau/écran de remplacement (CUI-1505) et iframe détruite ;
- a11y : titre présent, `allow` restreint, pas de `tabindex` piégeux ajouté par le Host.

`npm run typecheck`, `npm run lint`, `npm run test` verts. Suite complète à la fin.

## 9. Critères d'acceptation

1. Une vue déclarative continue de fonctionner exactement comme avant (tests 04-07 verts).
2. Une vue web monte une iframe sandboxée à origine opaque, sans aucun jeton dans l'URL/DOM.
3. Le pont refuse les messages forgés, malformés, hors limites ou non sollicités, avec des tests nommés.
4. Le démontage ne laisse ni iframe, ni listener, ni promesse en attente, et ferme la session.
5. Le thème et la densité sont transmis et mis à jour.
6. L'accessibilité de base du conteneur est vérifiée.
7. `documentation/` est intacte ; aucun commit.
8. Tous les tests passent (résultats exacts dans le rapport).

## 10. Validation humaine

L'agent produit `prompts/reports/15-04-ui-web-view-host-report.md` (statut proposé, résumé, fichiers, décisions, tests exacts, AC PASS/FAIL/PARTIAL avec preuve, risques). L'orchestrateur rejoue typecheck/lint/Vitest ciblés avant validation. L'agent s'arrête : aucun prompt ultérieur sans validation.

## 11. Ne pas modifier

- `documentation/` (divergences → section H).
- `next_step.md`.
- `prompts/README.md`, prompts validés, `prompts/reports/decisions-journal.md`.
- Le comportement du mode déclaratif et ses tests.
- Le Core backend (ce prompt est côté UI ; les routes existent depuis 15-03).
- Aucun commit, push, stash, checkout ou reset.

## 12. Livrables et points de vigilance

Livrables : composant hôte web, client de session, protocole et transport du pont, runtime enfant, tests, rapport.

Pièges :
- `sandbox="allow-scripts allow-same-origin"` est un défaut critique : l'iframe pourrait atteindre l'origine du Host. Ne jamais l'écrire, même pour un test de commodité.
- `event.origin` vaut `"null"` pour une origine opaque : la vérification fiable est `event.source === iframe.contentWindow` puis l'usage d'un `MessagePort`.
- Un listener `message` sur `window` reçoit aussi les messages d'autres frames : toujours filtrer la source.
- Le nonce dans le fragment n'est pas envoyé au serveur : ne pas le mettre dans la query string.
- Le thème ne doit pas être injecté en CSS dans l'iframe (impossible cross-origin) : passer par messages + attributs.
- Ne pas oublier de fermer le port, de supprimer l'iframe et de fermer la session au démontage (fuite mémoire et session orpheline).
