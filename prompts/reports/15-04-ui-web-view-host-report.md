# 15-04 — Hôte UI sandboxé et pont côté parent (compte rendu)

| | |
|---|---|
| **Prompt** | 15-04 (phase 15 — extensibilité de l'UI des plugins) |
| **Statut proposé** | **VALIDATED** (proposé) — tous les critères d'acceptation §9 sont couverts et testés ; validation humaine requise |
| **Décision directrice** | 2026-12-18 : modèle hybride ; iframe sandboxée à origine opaque, pont `orbit.ui.bridge/1` |
| **Spécification de référence** | `prompts/reports/15-01-plugin-web-ui-spec.md` (VALIDATED) — fait foi en cas de divergence |
| **Documentation** | `documentation/` **intacte** (DEC-J05) ; aucun commit, push, stash, checkout ou reset |

---

## 1. Résumé

Côté Host du mode web :

- **Sélection du mode** dans `PluginViewHost.vue` : `renderer: web` monte `PluginWebViewHost` ; `declarative` (ou absent) garde exactement le pipeline existant (descripteur, Shadow DOM, Error Boundary) ; l'état CUI-1505 d'une vue web (plugin désactivé, vue retirée) affiche l'écran de remplacement fourni par `RouteView` et démonte l'iframe.
- **Session** (`web-session.ts`) : client HTTP des trois routes (`POST web-session`, `POST …/renew`, `DELETE …`), jeton loopback en `Authorization` (priorité jeton UI > injection desktop), erreurs typées `UNAUTHENTICATED`, `FORBIDDEN`, `NOT_FOUND`, `CONFLICT`, `RATE_LIMITED`, `HTTP`, `NETWORK`, `INVALID_RESPONSE`. Le ticket reste en mémoire, n'est jamais journalisé ni placé ailleurs que dans l'URL de l'iframe.
- **Iframe** (`PluginWebViewHost.vue`) : `sandbox="allow-scripts"` **uniquement**, `allow` refusant explicitement toutes les fonctionnalités, `referrerpolicy="no-referrer"`, `title`, `loading="eager"`, hauteur bornée `[120, 4000]` mise à jour par `ui.resize`. L'URL est `/api/plugins/{id}/ui/web/{ticket}/{entry}#orbit={nonce}` (nonce 128 bits, jamais envoyé au serveur). État loading, erreur (Retry + lien Paramètres > Connexion sur 401), absence d'entrée, échec de renouvellement, timeout de handshake 10 s.
- **Cycle de vie** : session créée au montage, renouvelée selon `renew_after_seconds`, `DELETE` au démontage/échec, port fermé, iframe retirée, requêtes en attente rejetées, listeners retirés.
- **Protocole** (`web-bridge-protocol.ts`) : enveloppe fermée `orbit.ui.bridge/1`, ids `[A-Za-z0-9_-]{8,64}`, classes requête/réponse/notice, erreurs `{code, message, retryable, details}`, schémas fermés par méthode, JSON borné, hello/accept fermés.
- **Transport parent** (`web-bridge.ts`) : handshake `hello` filtré par `event.source === contentWindow` puis nonce, transfert de `port2`, écoute exclusive du port ensuite ; corrélation des requêtes, timeouts, fermeture des attentes ; limites 64 Kio, 32 en attente, 50 req/s rafale 100, 3 violations en 10 s ; compteurs pour messages malformés, doublons et réponses orphelines ; `dispose()` idempotent.
- **Runtime enfant** (`core/.../web_runtime/bridge.js`) : file d'appels avant `ready` (≤ 32, 5 s), timeout de handshake 10 s pour `ui.ready`, refus de remplacer un `window.orbit` existant (notice `protocol.violation`), application de `theme.changed`, `orbit.request/on/theme/resize` existants.

## 2. Fichiers

### Créés

| Fichier | Rôle |
|---|---|
| `ui/src/components/plugin-view/PluginWebViewHost.vue` | Hôte iframe sandboxée, session, handshake, thème, états loading/error/gone |
| `ui/src/services/web-session.ts` | Client HTTP typé des routes `web-session`/`renew`/`DELETE` |
| `ui/src/services/web-bridge-protocol.ts` | Enveloppe, constantes, validateurs fermés, schémas de méthodes de base, nonce |
| `ui/src/services/web-bridge.ts` | Parent : handshake, MessagePort, requêtes, limites, violations, thème, dispose |
| `ui/tests/plugin-web-view-host.spec.ts` | 13 tests : iframe, session, renouvellement, erreurs, thème, sélection de mode, client HTTP |
| `ui/tests/web-bridge.spec.ts` | 27 tests : handshake, requêtes, limites, violations, dispose, runtime enfant exécuté |
| `ui/tests/web-bridge-protocol.spec.ts` | 14 tests : schémas fermés, classes de messages, bornes, nonce |
| `prompts/reports/15-04-ui-web-view-host-report.md` | Le présent rapport |

### Modifiés

| Fichier | Changement |
|---|---|
| `ui/src/components/plugin-view/PluginViewHost.vue` | Branche `web` séparée de la phase déclarative (mode, CUI-1505, retry) ; aucune connexion d'événements ouverte pour une vue web |
| `ui/src/i18n/en.ts` | Clés `pluginWeb.*` (chargement, badge, erreurs, action Connexion) |
| `core/src/orbit/core/ui/web_runtime/bridge.js` | File avant `ready`, timeout `ui.ready` 10 s, garde `window.orbit` existant, rejet des appels en file à la fermeture |

Aucun fichier de `documentation/` n'a été touché ; `next_step.md` est resté non modifié.

## 3. Décisions

1. **Branche web isolée du mode déclaratif** : `PluginViewHost` conserve sa machine `phase` pour le déclaratif et utilise `webUnavailable` + une clé de remontage pour le web. Les tests 04-07 existants sont inchangés et verts.
2. **Nonce dans le fragment uniquement** : généré par `crypto.getRandomValues` (16 octets → 22 caractères base64url), comparé au `hello`, jamais envoyé au Core (le fragment n'est pas transmis en HTTP) et jamais journalisé.
3. **Pas de validation par `event.origin`** : l'origine opaque vaut `"null"` ; la seule acceptation est `event.source === iframe.contentWindow`, puis le port privé (BRIDGE-002).
4. **Le parent ne fait confiance à rien** : taille UTF-8, enveloppe fermée, schéma par méthode, type et bornes avant toute lecture ; les erreurs sont répondues avec un code canonique, jamais une stack.
5. **Limites appliquées côté parent** : seau à jetons 50/s rafale 100, 32 requêtes en attente, 3 violations en 10 s → fermeture avec le code de la dernière violation. Les messages trop gros sont ignorés et comptés.
6. **Thème** : `ThemeSnapshot` lu depuis `data-theme`/`data-density`/`data-contrast`, `prefers-reduced-motion` et découverte bornée (≤ 256) des `--orbit-*` des feuilles de style ; envoyé dans `ui.ready` puis en notice `theme.changed` sur changement de densité, d'attributs de thème ou de mouvement réduit.
7. **Session et jeton séparés** : le client de session utilise le jeton loopback (via `effectiveToken`), l'iframe ne reçoit que le ticket. Un 401 marque l'état d'authentification pour la bannière du shell.
8. **Échec = nouvelle session** : timeout de handshake, violation du pont et échec de renouvellement ferment le port, la session et l'iframe ; Retry en ouvre une nouvelle.
9. **Runtime enfant non frontière de sécurité** : la file avant `ready` et la garde `window.orbit` améliorent le protocole, mais toutes les garanties restent dans le parent et le Core (15-01 §6.1).

## 4. Tests exécutés et résultats exacts

| Commande | Résultat |
|---|---|
| `npx vitest run tests/web-bridge-protocol.spec.ts tests/web-bridge.spec.ts tests/plugin-web-view-host.spec.ts` | **54 passed** (14 + 27 + 13), 3 fichiers |
| `npm run test` (suite UI complète) | **49 fichiers, 474 tests passed**, 47,65 s |
| `npm run typecheck` | OK (aucune erreur) |
| `npm run lint` | OK (`eslint . --max-warnings 0`) |
| `node --check core/src/orbit/core/ui/web_runtime/bridge.js` | OK |
| `uv run pytest tests/unit/test_web_assets.py tests/unit/test_plugin_ui_routes.py tests/security/test_web_assets_security.py tests/integration/test_web_view_serving.py -q` | **98 passed**, 18,59 s |
| `scripts/run-tests.sh` (suite backend complète) | **1795 passed**, 4 warnings, 554,20 s |

Aucun test n'a échoué ; aucun test instable n'a eu besoin d'être rejoué isolément.

## 5. Divergences prompt ↔ spécification

La spécification 15-01 fait foi ; points signalés :

1. **Réinitialisation du handshake au `load`** : le prompt et la spéc. §6.2 parlent d'un « nouveau nonce » à chaque navigation de l'iframe. Le nonce vit dans le fragment de l'URL : le changer sans recharger ne peut pas être lu par l'enfant. Implémenté : au `load` suivant le premier, l'ancien port est fermé et le handshake ré-armé avec le nonce du fragment courant ; un Retry crée une nouvelle session et un nouveau nonce. À arbitrer si un rechargement forcé est souhaité.
2. **Titre de l'iframe** : le prompt dit `web.title` ou libellé de la vue. `web.title` n'est pas transporté par le payload de navigation (15-02) : le titre accessible est `view.title || view.label` + nom du plugin. Proposition : transporter `web.title` en 15-05 ou l'ajouter au payload.
3. **Source des capacités** : `ui.ready` doit renvoyer les capacités déclarées (§6.4), mais ni le payload de navigation ni la réponse de session de 15-03 ne les transportent. 15-04 renvoie `capabilities: []` ; le branchement réel appartient à 15-05.
4. **`ui.resize`** : traité comme notice sans réponse ; une requête portant un `id` reçoit `BRIDGE_INVALID_PARAMS`. La spéc. §6.4 le décrit comme notice.
5. **URL de l'iframe** : §4.2 montre l'URL sans fragment, §6.2 impose `#orbit=<nonce>` ; appliqué selon §6.2.

Aucune divergence n'a nécessité de modifier `documentation/`.

## 6. Critères d'acceptation

| # | Verdict | Preuve |
|---|---|---|
| 1 | **PASS** | Le mode déclaratif est inchangé : branche `v-else` séparée, test « keeps the declarative pipeline for a view without renderer », suite 04-07 incluse dans les **474** tests UI verts. |
| 2 | **PASS** | `sandbox="allow-scripts"` exact, absence d'`allow-same-origin`, `allow` tout refusé, `referrerpolicy`, `title`, pas de `name`/`tabindex` ; `src` conforme `…#orbit=[A-Za-z0-9_-]{22}` et sans jeton loopback (test nommé). |
| 3 | **PASS** | Tests nommés : autre source ignoré, nonce erroné ignoré, hello à champ inconnu ignoré, message malformé, id dupliqué, réponse orpheline, message > 64 Kio, rafale limitée, 33e requête en attente refusée, méthode inconnue et non déclarée, paramètres invalides. |
| 4 | **PASS** | `dispose()` envoie `close`, ferme le port, rejette les attentes, est idempotent ; test composant : démontage → `dispose('host-unmount')` + `DELETE` de la session ; timeout → iframe retirée + session fermée. |
| 5 | **PASS** | Test « sends theme.changed when the density changes » ; test runtime « applies the theme » (`data-theme`, `data-density`, `data-reduced-motion`, style `--orbit-*`) et « theme.onChange ». |
| 6 | **PASS** | `title` non vide, `allow` restreint, aucun `tabindex` ajouté ; restitution du focus au déclencheur au démontage (A11Y-006). |
| 7 | **PASS** | `git status` : aucun fichier de `documentation/` ; `next_step.md` non modifié ; aucun commit, push, stash, checkout ou reset. |
| 8 | **PASS** | **54** tests UI ciblés, **474** tests UI complets, **1795** tests backend complets, typecheck et lint verts. |

## 7. Risques et limites

- **Pas de capacités dans `ui.ready`** en 15-04 : toutes les méthodes hors base répondent `BRIDGE_METHOD_NOT_DECLARED` ; les services réels arrivent en 15-05.
- **Le runtime enfant n'est pas une frontière de sécurité** : un plugin peut le contourner ; seules la validation parent et les décisions du Core comptent.
- **Thème partiel** : les tokens de base sont déjà servis par `theme.css` dans l'iframe ; la découverte de tokens du Host est bornée et best effort (feuilles cross-origin ignorées).
- **Course possible au `load` initial** : le premier `load` est ignoré pour ne pas fermer un port déjà établi ; une navigation interne ultérieure ré-arme le handshake.
- **`web.title` absent** du payload de navigation : titre accessible dérivé du libellé de vue.
- **Pas de test navigateur réel** (E2E Playwright) : les tests jsdom valident les attributs, le protocole et le cycle de vie, pas l'application réelle du sandbox par le navigateur (15-11).
- **Le ticket est lisible dans l'URL** par l'utilisateur local qui inspecte son navigateur (risque assumé T10) ; la portée reste la lecture des assets statiques de la vue.

## 8. Points à décider

1. Faut-il recharger l'iframe pour régénérer le nonce au `load`, ou garder le nonce du fragment (implémenté) ?
2. Où transporter les capacités du pont (`web.bridge`) pour `ui.ready` : payload de navigation ou réponse de session ?
3. Transporter `web.title` pour le titre accessible, ou conserver le libellé de vue ?
4. Confirmer les codes de fermeture en cas de violations répétées (dernière violation observée) et la fenêtre de 10 s.

L'agent s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.
