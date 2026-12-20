# PROMPT 15-05 — Services du pont et permissions

| | |
|---|---|
| **Identifiant** | 15-05 |
| **Phase** | 15 — Extensibilité de l'UI des plugins |
| **Ordre** | 62 / 68 |
| **Prérequis** | 15-04 VALIDATED · 09-03 VALIDATED · 07-02 VALIDATED |
| **Statut** | VALIDATED (2026-12-18, revue orchestrateur : 161 Vitest ciblés et 99 tests backend rejoués, typecheck/lint verts ; limite assumée : `notify.push` affiché localement faute de route de création Core) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) ; les plugins n'accèdent au Core que par le SDK (ARCH-002) et le système de permissions n'est pas une sandbox (ARCH-007). Depuis la décision du commanditaire (2026-12-18), une vue de plugin peut être **web** : son JS s'exécute dans une iframe sandboxée à origine opaque, et le Host expose des services contrôlés par le pont `orbit.ui.bridge/1` (15-01, 15-03, 15-04).

Ce prompt implémente les méthodes du pont côté parent. Principe directeur : **refus par défaut**. Une méthode n'est disponible que si (a) le manifeste du plugin l'a déclarée dans `web.bridge` (15-02), (b) le Host la supporte, et (c) l'utilisateur a la permission du service sous-jacent. Le contenu de l'iframe n'est jamais digne de confiance : chaque paramètre est validé et borné.

## 2. Objectif

Implémenter et tester les méthodes v1 du pont : thème, navigation interne, notifications, dialogue de confirmation, abonnement aux événements du plugin, invocation d'action de vue, requête API bornée au namespace du plugin, lecture/écriture de configuration et presse-papiers. Aucune méthode ne donne au plugin un accès au jeton loopback, à l'API d'administration du Core, au DOM du Host ou aux données d'un autre plugin.

## 3. Prérequis à vérifier

- 15-04 VALIDATED : transport du pont (`web-bridge.ts`), hôte sandboxé.
- 09-03 VALIDATED : NotificationCenter et UI des notifications.
- 07-02 VALIDATED : authentification et permissions de l'API.
- 15-02 VALIDATED : ensemble fermé des méthodes et déclaration `web.bridge`.
- `prompts/reports/15-01-plugin-web-ui-spec.md` VALIDATED : contrat exact de chaque méthode.
- Dépôt propre (hors `next_step.md`).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `prompts/reports/15-01-plugin-web-ui-spec.md` § méthodes du pont.
- `documentation/architecture/12-permissions-and-authorization.md` §1, §3, §8.
- `documentation/architecture/17-security.md`.
- `documentation/ui/13-notifications.md`, `documentation/ui/03-navigation.md`, `documentation/ui/14-settings.md`.
- `documentation/design-system/plugins/component-api.md`.
- Code : `ui/src/services/web-bridge.ts`, `ui/src/services/orbit-ui.ts`, `ui/src/services/notifications.ts`, `ui/src/services/core-events.ts`, `ui/src/services/view-descriptors.ts`, `ui/src/services/clipboard.ts`, `ui/src/services/settings.ts`, `ui/src/stores/router.ts`, `ui/src/stores/navigation.ts`, `ui/src/stores/toasts.ts`, `ui/src/stores/view-permissions.ts`.

## 5. Tâches à réaliser

### 5.1 Table de dispatch et permissions

1. Créer `ui/src/services/web-bridge-methods.ts` : table méthode → `{ handler, capability, permission, allowedFor(pluginId, viewId) }`, construite à partir de l'ensemble fermé partagé et des capacités actives renvoyées par `ui.ready` (mapping §6.5 de la spécification : `navigate`, `notify`, `dialogs`, `events`, `actions`, `api`, `config.read`, `config.write`, `clipboard` ; `ui.ready`, `ui.resize` et `theme.get` sont des méthodes de base).
2. À la réception d'une requête : valider la méthode, son autorisation, les paramètres (types, clés, longueurs, profondeur), puis exécuter. Erreurs canoniques : `method_not_allowed`, `invalid_params`, `permission_denied`, `unavailable`, `timeout`, `internal`.
3. Journaliser côté Host chaque refus (plugin, vue, méthode, raison) sans donnée sensible ; ne jamais journaliser le contenu des paramètres au-delà des bornes documentées.

### 5.2 Méthodes

4. `theme.get` → `{ tokens: {...sémantiques...}, density, reducedMotion, colorScheme }`, en lecture seule.
5. `navigate` `{ route }` → uniquement une route interne connue du routeur ; vérifier la permission de la vue cible (CUI-317) et l'état du plugin cible ; jamais une URL externe, `javascript:`, `file:` ou une route d'administration non autorisée. Réponse `{ ok: true }` après navigation.
6. `notify.toast` `{ level, message }` → `toasts.show` avec source `plugin:<id>` injectée (CUI-1301) ; limites de longueur et de débit.
7. `notify.push` `{ title, body?, level?, priority?, actions? }` → NotificationCenter (source injectée, catégorie informative). Les demandes d'action (`notify.request`) ne font pas partie du pont v1.
8. `dialog.confirm` `{ title, message, confirmLabel?, danger? }` → dialogue natif DsConfirmationDialog ; réponse booléenne ; une seule demande à la fois par iframe.
9. `events.subscribe` `{ pattern }` / `events.unsubscribe` `{ subscriptionId }` : accepter uniquement les motifs du namespace du plugin (`plugin.<plugin_id>.*` et, si 15-01 le prévoit, `ui.view.changed` pour ses propres vues) ; valider le motif ; relayer depuis le WebSocket du Host seulement les événements correspondants, filtrés et bornés ; abonnement détruit au démontage ; quota d'abonnements.
10. `action.invoke` `{ action, args? }` → appelle le client HTTP `POST …/ui/invoke` avec l'`invocation_id` généré côté Host, retourne `{ status, payload? }` ; erreurs du Core mappées sans fuite. Dépend de 15-06 (si non disponible dans la chaîne, implémenter le passage du pont et brancher sur le registre livré en 15-06).
11. `api.request` `{ method, path, body? }` : `path` est un suffixe **relatif** construit par le parent en `/api/plugins/<plugin_id>/…` ; refuser une autre origine, un chemin absolu, `/api/core/…`, un autre plugin, `..`, une méthode hors `GET/POST/PUT/PATCH/DELETE` autorisées par 15-01 ; taille de corps bornée ; exécuter avec le client authentifié du Host ; mapper le statut et le corps retournés (sans en-têtes sensibles).
12. `config.get` / `config.save` `{ patch }` → via l'API de configuration de 15-10 (si 15-10 n'est pas encore livré, exposer la méthode uniquement si la route existe, sinon `unavailable` et test explicite) ; permission et validation côté Core.
13. `clipboard.write` `{ text }` → service presse-papiers du Host, limite de taille, confirmation visuelle (toast) conforme.

### 5.3 Intégration et cycle de vie

14. Brancher la table sur `web-bridge.ts` (15-04) ; chaque requête est exécutée dans l'ordre d'arrivée par méthode si 15-01 l'exige (dialogues et navigation sérialisés, notifications parallélisables).
15. Au démontage de la vue : résilier les abonnements, fermer les dialogues en attente (réponse `cancelled`), rejeter les requêtes en cours, supprimer les listeners.
16. Mettre à jour `ui/src/i18n/en.ts` pour les messages d'erreur visibles (si certains remontent à l'utilisateur).

## 6. Contraintes techniques

- Refus par défaut et double contrôle : allowlist du manifeste (Core) + permission du service (Host) + validation des paramètres.
- Le plugin ne peut pas naviguer vers une route hors de son périmètre autorisé par la permission, ni lire les événements d'un autre plugin.
- Les notifications ont une source injectée par le Host (CUI-1301) ; un plugin ne peut pas fournir `source`.
- BRIDGE-008 : aucun second système de permissions ; BRIDGE-009 : le thème est en lecture seule.
- Limites de la spécification : messages 64 Kio, 32 requêtes en attente, 50 req/s (rafale 100), timeouts par méthode (§6.6).
- Ne pas ajouter un second système de permissions : réutiliser `PermissionManager`/les routes Core existantes.
- Aucune donnée du Host (jeton, cookie, DOM, stores) n'est transmise telle quelle : seule la projection documentée.
- Code TypeScript strict, tests Vitest.

## 7. Fichiers et composants concernés

- Créés : `ui/src/services/web-bridge-methods.ts`, `ui/tests/web-bridge-methods.spec.ts`, `ui/tests/web-bridge-permissions.spec.ts`.
- Modifiés : `ui/src/services/web-bridge.ts`, `ui/src/services/orbit-ui.ts` (si partage de helpers), `ui/src/i18n/en.ts`, éventuellement `ui/src/services/core-events.ts` (abonnement filtré réutilisable).

## 8. Tests attendus

Vitest réels, exécutés, avec services factices injectés :
- **Autorisation** : chaque méthode refusée si non déclarée, si Host non supportée, si permission absente ; autorisée sinon. Un test paramétré par méthode.
- **Validation** : paramètres manquants, type erroné, chaîne trop longue, objet trop profond, clés inconnues → `invalid_params` sans exécution.
- **navigate** : route interne autorisée ; route externe, `javascript:`, route non permise, route d'un plugin désactivé → refus.
- **notifications** : source forcée au plugin, `source` fournie refusée, quota/débit.
- **dialog.confirm** : une demande à la fois, annulation au démontage, réponse transmise.
- **events** : motif d'un autre plugin refusé ; événements filtrés ; désabonnement et démontage.
- **api.request** : `/api/core/...`, un autre plugin, chemin absolu, `..`, méthode inconnue → refus ; requête valide → réponse mappée.
- **action.invoke** : succès, erreur Core mappée, `invocation_id` unique.
- **config** : disponible/indisponible selon 15-10, refus de validation.
- **clipboard** : taille et confirmation.
- `npm run typecheck`, `npm run lint`, `npm run test` verts ; suite complète à la fin.

## 9. Critères d'acceptation

1. Chaque méthode est refusée par défaut et n'est disponible que sous les trois conditions de §1.
2. Un test nommé prouve le refus de chaque méthode non autorisée et l'acceptation du cas valide.
3. `api.request` ne peut atteindre que le namespace HTTP du plugin émetteur (tests d'évasion).
4. `events.subscribe` ne peut recevoir que les événements du plugin émetteur.
5. Les notifications portent la source injectée, jamais celle du plugin.
6. Le démontage nettoie abonnements, dialogues et requêtes.
7. `documentation/` est intacte ; aucun commit.
8. Tous les tests passent (résultats exacts dans le rapport).

## 10. Validation humaine

L'agent produit `prompts/reports/15-05-bridge-services-report.md` (statut proposé, résumé, fichiers, décisions, tests exacts, AC PASS/FAIL/PARTIAL avec preuve, risques). L'orchestrateur rejoue les tests de permissions avant validation. L'agent s'arrête : aucun prompt ultérieur sans validation.

## 11. Ne pas modifier

- `documentation/` (divergences → section H).
- `next_step.md`.
- `prompts/README.md`, prompts validés, `prompts/reports/decisions-journal.md`.
- Le transport du pont (15-04) au-delà du branchement de la table.
- Le Core backend (sauf si une route manquante est explicitement justifiée dans le rapport ; les routes existantes de 15-03 et 15-10 sont réutilisées).
- Aucun commit, push, stash, checkout ou reset.

## 12. Livrables et points de vigilance

Livrables : table de dispatch, implémentation des méthodes, tests de permissions, rapport.

Pièges :
- Ne pas concaténer un chemin fourni par le plugin sans normalisation ni préfixe imposé par le parent.
- Un plugin peut envoyer des messages très rapidement : prévoir le débit et la taille avant d'exécuter.
- Un dialogue en attente au démontage doit être résolu, sinon fuite de promesse.
- Ne pas relayer tous les événements du bus au plugin « au cas où ».
- Ne pas oublier que la permission de navigation d'une vue est vérifiée à la navigation, pas seulement à l'affichage de la sidebar.
