# 15-01 — Spécification : UI web possédée par les plugins (mode hybride)

| | |
|---|---|
| **Prompt** | 15-01 (phase 15 — Extensibilité de l'UI des plugins), étape de **conception** |
| **Statut proposé** | **VALIDATED** (proposé) — tous les critères d'acceptation §9 du prompt sont couverts, la validation humaine reste requise |
| **Décision directrice** | Décision du commanditaire du **2026-12-18** : modèle **hybride** — déclaratif conservé par défaut, vue web possédée par le plugin, montée dans une **iframe sandboxée à origine opaque** avec un **pont `postMessage`** ; le Host n'exécute jamais le code du plugin |
| **Décisions appliquées** | DEC-T10 (précisée), DEC-T04, DEC-T05, DEC-T08, DEC-T15, DEC-V07 (GLOB-001), DEC-V08, DEC-V11, DEC-V17, DEC-V19, DEC-V23, DEC-V25, DEC-V28, DEC-P02, DEC-P10, DEC-J01, DEC-J02, DEC-J05, DEC-P13 / ARCH-009 |
| **Sources de référence** | `documentation/architecture/{01,05,07,10,12,15,17,18}`, `documentation/ui/{14,15,17,18,19}`, `documentation/design-system/{plugins/*, components/*, accessibility/guidelines.md, validation/checklist.md}`, `documentation/technology/{04,09,10,11}`, `prompts/reports/{decisions-journal,documentation-corrections,view-descriptor-spec,14-01-web-ui-auth-report}.md`, `next_step.md` |
| **Livrables** | Le présent document · section **H** ajoutée à `prompts/reports/documentation-corrections.md` · proposition **DEC-J08** (§11.2) |
| **Documentation** | `documentation/` n'est pas modifiée (DEC-J05). Toute divergence est une proposition de la section H. |

**Vocabulaire normatif** : MUST / MUST NOT / SHOULD / MAY au sens de la RFC 2119, en français (« doit », « ne doit jamais », « devrait », « peut »). Les identifiants locaux `WEB-*`, `WEB-SEC-*`, `WEB-ASSET-*`, `WEB-SESSION-*`, `BRIDGE-*`, `A11Y-WEB-*`, `COMPAT-WEB-*` sont **propres à ce rapport** ; ils sont listés en annexe E et sont proposés à la promotion documentaire par la section H.

---

## 1. Objet, décision et portée

### 1.1 Ce que le commanditaire a décidé

Le 2026-12-18, le commanditaire a décidé d'aller au-delà du catalogue fermé `orbit.view/N` : un plugin doit pouvoir afficher « l'écran web ou autre » qu'il veut. Le modèle retenu est **hybride** :

1. le **rendu déclaratif** (`orbit.view/N`, Host) reste le mode **par défaut** et le chemin recommandé pour les vues simples ;
2. une vue peut être **web** : le plugin livre des assets statiques HTML/CSS/JS, le Core les sert, le Host les monte dans une **iframe sandboxée** à origine opaque et n'expose que des services contrôlés par un pont `postMessage`.

Cette décision **précise** DEC-T10, elle ne l'annule pas. DEC-T10 avait écarté « iframe par plugin » comme mécanisme général de rendu des pages de plugins, au motif qu'il casse l'unité visuelle du design system et contredit PLUGIN-ISO-*. Le mode web n'est **pas** un mécanisme général : il est opt-in, par vue, déclaré au manifeste, isolé, et il ne remplace jamais le mode déclaratif par défaut. La justification du commanditaire est le besoin réel d'écrans riches (graphiques, formulaires, pages métier complètes) qu'un catalogue fermé ne couvrira pas raisonnablement.

### 1.2 Ce que « le Host n'exécute jamais le code du plugin » signifie exactement

| Sens | Vérifié par |
|---|---|
| Le Host ne fait jamais `eval`, `new Function`, `import()` ni injection de `<script>` avec du contenu du plugin | Revue de code + test de non-régression (15-04) |
| Le Host n'injecte jamais de HTML/CSS/JS du plugin dans son propre DOM (pas de `innerHTML`, pas de `blob:`/`data:`/`javascript:` URL construite depuis le plugin) | WEB-010, test 15-04 |
| Le seul conteneur d'exécution du code web du plugin est l'iframe sandboxée | WEB-SEC-001 |
| Le pont ne transporte que des **données JSON validées** (jamais du code, jamais un fragment HTML exécutable) | BRIDGE-003, BRIDGE-013 |
| Le navigateur exécute bien le JS du plugin, dans le contexte de l'iframe | Limite assumée §4.11 |

« Ne s'exécute pas dans le Host » signifie : pas dans le contexte JavaScript, le DOM ni l'origine du Host. Le navigateur exécute le code du plugin dans un **contexte de navigation séparé**, à origine opaque, sans capacité héritée. Ce n'est ni une sandbox OS, ni une garantie contre une faille du navigateur (ARCH-007, §4.11).

### 1.3 Relations avec les documents de référence

| Document | Ce que cette spécification en fait |
|---|---|
| `ui/15-plugin-ui-integration.md` | Reprend sans changement l'enregistrement/retrait de vue (CUI-1501..1508), le namespace `/plugins/<id>/` (CUI-313), la permission de navigation (CUI-317) et l'écran de remplacement (CUI-1505) ; ajoute le mode web (§3.5). |
| `view-descriptor-spec.md` | Ne modifie rien du format `orbit.view/1` ; définit le mode web comme **orthogonal** et exclusif (§3.7). |
| `arch. 17` | S'ajoute au modèle de confiance sans prétendre contenir le code plugin côté processus (§4.11). |
| `arch. 10` | Ajoute des routes sous `/api/plugins/{plugin_id}/ui/…` (jamais sous `/api/core`) (§5.4). |
| `arch. 12` | Réutilise les permissions existantes plutôt que d'en créer un second système (§6.5). |
| `arch. 07 §3.10` | `ctx.ui` gagne l'enregistrement d'une vue web, jamais une méthode de rendu (§3.4). |
| `technology/04` §4 | Le mode déclaratif reste sans iframe ; le mode web est la seule iframe admise (§11, H3). |

---

## 2. Principes et invariants

| # | Invariant | Origine |
|---|---|---|
| I1 | Le Core ne porte aucun métier : il sert des assets, gère des sessions et un pont, valide et audite. Le contenu de la vue est le métier du plugin. | ARCH-001 |
| I2 | Le plugin n'accède au Core que par le SDK en mode serveur, et par le pont en mode web. Le pont est un proxy borné, jamais un accès direct. | ARCH-002 |
| I3 | Aucune communication directe plugin ↔ plugin : le pont d'une vue ne voit que les services de son propre plugin. | ARCH-003 |
| I4 | Découverte ≠ autorisation : le pont liste ses capacités possibles, chaque appel est vérifié au moment de l'appel, sans cache. | ARCH-004, PERM-003 |
| I5 | Un seul serveur HTTP, possédé par le Core : les assets de plugin sont servis par le Core, jamais par un serveur du plugin. | DEC-V07 / GLOB-002 |
| I6 | Aucun code du plugin dans le contexte du Host ; seul le navigateur exécute le code web, dans l'iframe. | décision 2026-12-18, WEB-010 |
| I7 | Refus par défaut : toute méthode du pont non déclarée au manifeste est refusée ; toute ressource hors des bornes est refusée. | API-AUTH-001, BRIDGE-005 |
| I8 | L'honnêteté prime : ce qui n'est pas garanti est écrit comme tel. | ARCH-007 / P8 |
| I9 | L'UI n'est jamais une frontière de sécurité : le pont et le service d'assets revalident côté Core. | CUI-004, CUI-1701 |
| I10 | Les données d'un plugin sont isolées : le ticket d'assets ne donne accès qu'aux assets d'une vue d'un plugin. | STOR-001, 12 §1 |

**Ce que le mode web ne prétend pas faire** : isoler le plugin côté processus Python (il tourne toujours in-process ou subprocess avec les droits de l'utilisateur), remplacer le système de permissions du Core, garantir une isolation parfaite contre un navigateur compromis, empêcher le plugin de mentir visuellement **dans son cadre**.

---

## 3. Modes de rendu (§5.1)

### 3.1 Modèle à deux modes par vue

Une vue a **un mode unique et explicite**, décidé au manifeste et vérifié à l'enregistrement :

| Mode | `renderer` | Contenu | Rendu |
|---|---|---|---|
| Déclaratif (défaut) | `declarative` | Descriptif `orbit.view/N` publié par le plugin | Host, composants du design system, Shadow DOM (DEC-J02) |
| Web | `web` | Assets statiques HTML/CSS/JS possédés par le plugin | Host monte une iframe sandboxée ; pont `orbit.ui.bridge/1` |

- **WEB-001 (MUST)** : le mode est déclaré par vue au manifeste (`ui.navigation[].renderer`, défaut `declarative`). Il n'existe aucun héritage implicite d'une vue à l'autre, aucun basculement à l'exécution, aucun mode « mixte » dans une même vue.
- **WEB-002 (MUST)** : une vue `web` ne publie **jamais** de descriptif `orbit.view/N` ; une vue `declarative` ne crée **jamais** de session web. Les deux routes correspondantes répondent `VALIDATION_FAILED` (descriptif sur vue web) ou `NOT_FOUND` (session sur vue déclarative) sans ambiguïté.
- **WEB-003 (MUST)** : le mode est vérifié à `ctx.ui.register_view` : le paramètre SDK et le manifeste doivent concorder (MANIFEST-001, CUI-1503). Un écart est un échec d'Initialize.
- **WEB-004 (MUST)** : un `renderer` inconnu rend le manifeste invalide (`InstalledInvalid`, cause lisible) — jamais un repli silencieux vers `declarative`.

### 3.2 Contrat de manifeste

Ajout au bloc `ui.navigation[]` (arch. 05 §2/§3), extension **optionnelle rétrocompatible** du format `apiVersion: 1` (arch. 05 §8, arch. 18 §2) :

```yaml
ui:
  entry: "orbit://plugins/garmin/"
  navigation:
    - id: garmin.dashboard
      label: Dashboard
      icon: layout-dashboard
      route: /plugins/garmin/dashboard
      permission: plugin.garmin.view
      renderer: web                    # défaut : declarative
      web:
        assets: web                    # racine des assets, relative au dossier du plugin
        entry: index.html              # page d'entrée, relative à assets
        bridge: [theme, navigate, notify, dialogs, events, actions, api, config.read, clipboard]
        bridge_version: "1"
        title: Garmin dashboard         # optionnel ; défaut = label
    - id: garmin.history
      label: History
      icon: history
      route: /plugins/garmin/history
      renderer: declarative            # descriptif orbit.view/N
```

| Champ | Requis | Type / contrainte | Sémantique |
|---|---|---|---|
| `renderer` | non (défaut `declarative`) | enum `declarative` \| `web` | Mode de rendu de la vue |
| `web` | oui si `renderer: web` ; interdit sinon | objet fermé | Paramètres du mode web |
| `web.assets` | non (défaut `web`) | chemin relatif, 1..128 car., segments `[A-Za-z0-9._-]+`, pas de `..`, `.`, `\`, NUL, pas de lien symbolique | Racine servie, **sous le dossier du plugin** |
| `web.entry` | oui | chemin relatif sous `assets`, suffixe `.html`, ≤ 1 Mio | Page d'entrée servie pour le chemin vide et pour son nom exact |
| `web.bridge` | non (défaut `[]`) | tableau unique d'enum fermé (§6.5) | Capacités demandées ; toute méthode hors de cette liste et hors méthodes de base est refusée |
| `web.bridge_version` | non (défaut `"1"`) | chaîne `"1"` | Version **majeure** du pont requise ; `"2"` sur un Host `/1` → vue refusée avec cause |
| `web.title` | non | texte ≤ 120, I18N-001 | Nom accessible de l'iframe ; défaut = `label` |

**Règles de validation à l'installation et au chargement (WEB-005, MUST)** :

1. `renderer: web` ⇒ `web` présent, `entry` et `assets` résolus, fichiers existants, aucun lien symbolique dans la racine ni sous elle, quotas respectés (§5.8).
2. `entry` est un fichier régulier de type `text/html`, non vide, ≤ 1 Mio, et référence `__orbit__/bridge.js` exactement une fois (avertissement d'installation sinon, §6.1).
3. `bridge` ne contient que l'enum fermé, sans doublon ; `config.write` exige `config.read` ; `actions` exige que le plugin enregistre au moins une action (sinon avertissement).
4. `assets` est contenu dans le dossier du plugin après résolution, et ne contient aucun dossier de premier niveau nommé `__orbit__` (namespace réservé au runtime, §5.4).
5. Le bloc `web` n'existe que pour une vue `web` ; un champ inconnu fait échouer la validation (`additionalProperties: false`).

### 3.3 Sélection et affichage côté Host

1. Le Host lit la navigation depuis le Core (`GET /api/core/navigation` ou l'événement `ui.navigation.changed`). Chaque entrée porte son `renderer`.
2. À la navigation vers une vue `web` : le Host vérifie la permission de navigation (CUI-317) via `GET /api/core/permissions/check`, puis demande une session web (§5.4), puis monte l'iframe.
3. À la navigation vers une vue `declarative` : le Host suit le chemin existant (descriptif GET, Shadow DOM).
4. Un plugin désactivé : les deux modes affichent l'écran de remplacement CUI-1505, pas l'iframe.
5. Le Host ne monte jamais l'iframe avant d'avoir un ticket valide ; un échec d'émission affiche l'Error Boundary local avec un message localisé et un bouton Retry.

### 3.4 Contrat SDK

`ctx.ui.register_view` (03-02) accepte les champs du manifeste, dont `renderer` et `web` ; le SDK les revalide et les transmet au UiBridge. La signature exacte est le livrable de 15-02. Règles :

- **WEB-006 (MUST)** : aucune méthode de rendu n'est ajoutée au SDK. `ctx.ui` enregistre la vue ; le Host rend.
- Le plugin ne peut pas fournir un chemin d'assets absolu, hors de son dossier, ni un `entry` hors de `assets` (rejet `VALIDATION_FAILED`).
- `ctx.ui.register_action` (15-06) et `ctx.ui.publish_view` (15-07) restent indépendants du mode ; une vue web peut enregistrer des actions, elle ne publie pas de descriptif.
- `ctx.ui.notify.*`, `ctx.ui.search.register` restent inchangés : le pont les réutilise (§6.4).

### 3.5 Ce que le mode web ne change pas

| Contrat existant | Comportement en mode web |
|---|---|
| CUI-1501 : enregistrement en Initialize seulement | Inchangé : la vue web s'enregistre en Initialize ; une session web ne s'ouvre qu'à la navigation, bien après. |
| CUI-1502 : le Core ne connaît que les métadonnées de navigation | Inchangé : le Core connaît `id, label, icon, route, section, permission, renderer` et les capacités du pont ; jamais le contenu de la page. |
| CUI-1503 / MANIFEST-001 : cohérence manifeste ↔ inscriptions | Étendu au bloc `web` (WEB-003). |
| CUI-1504 : sous-menus via composants natifs | Inchangé : la navigation entre vues web reste la navigation du Host. |
| CUI-313 : route sous `/plugins/<plugin-id>/…` | Inchangé : la route de navigation. Les assets vivent sous `/api/plugins/<plugin-id>/ui/…`, qui est aussi préfixé par l'id du plugin. |
| CUI-317 : permission de navigation vérifiée à chaque navigation | Inchangé : vérifiée avant l'émission du ticket et avant `navigate` depuis le pont. |
| CUI-1505 : écran de remplacement à la désactivation | Inchangé pour la navigation ; l'iframe est démontée, la session révoquée, le bandeau affiché. |
| CUI-1508 : Error Boundary par zone | Inchangé : l'iframe entière est une zone confinée ; une erreur de pont n'affecte pas le shell. |
| CUI-1701/1705 : contenu de plugin échappé | Étendu : les chaînes du pont (toasts, dialogues) sont rendues comme texte, jamais HTML. |
| DEC-J02 : Shadow DOM pour le déclaratif | Inchangé pour le déclaratif ; le mode web isole par l'origine opaque de l'iframe (mécanisme distinct, justifié par la décision). |
| Error boundary, breadcrumb, contexte de navigation (UX-004) | Inchangé, portés par le Host autour de l'iframe. |

### 3.6 Ce que le mode web ajoute

1. une **racine d'assets** par vue (`web.assets`) et une **page d'entrée** (`web.entry`) ;
2. une **session web** authentifiée par ticket, à durée bornée (§5) ;
3. un **runtime du pont** servi par le Core (`__orbit__/bridge.js`, `__orbit__/theme.css`) ;
4. un **ensemble déclaré de capacités du pont** (`web.bridge`), refusées par défaut ;
5. un **cycle de vie de session** (ouverture, renouvellement, révocation, fermeture) et des **événements Core** associés (§9.4) ;
6. une **surface d'observabilité** (logs, audit) sans contenu sensible (§9.6).

### 3.7 Exclusivité et interactions avec le descriptif

| Situation | Résultat |
|---|---|
| Vue `web` : `GET …/descriptor` | `VALIDATION_FAILED` (422) avec `details.reason = "view-is-web"` ; aucun descriptif servi |
| Vue `web` : `PUT …/descriptor` | `VALIDATION_FAILED` (422), même raison ; jamais d'écrasement |
| Vue `declarative` : `POST …/web-session` | `NOT_FOUND` (404) sans distinction avec une vue inconnue |
| Vue `web` : `POST …/ui/invoke` (route déclarative) | `VALIDATION_FAILED` : l'invocation web passe par le pont (`action.invoke`) |
| Vue `declarative` : pont | Aucun pont : pas d'iframe |
| Plugin désactivé | Ni descriptif ni session : écran CUI-1505 |

### 3.8 Évolution de l'enum `renderer`

`renderer` est une enum **fermée** en v1 (`declarative`, `web`). Un futur mode (« autre » du besoin initial, par exemple un rendu natif ou un canevas) exigerait une extension documentée : nouvelle valeur, nouveau contrat, nouvelle version mineure du SDK et du manifeste, et validation du commanditaire. Aucune valeur inconnue n'est tolérée : un manifeste qui en porte une est refusé (WEB-004). Cela respecte P5 (générique avant spécialisé) : pas de hook spécial, un contrat de rendu par mode.

---

## 4. Modèle de sécurité et de menace (§5.2)

### 4.1 Modèle de confiance

| Acteur | Confiance | Conséquence |
|---|---|---|
| Host (UI Orbit : shell, navigation, bridge parent) | **De confiance** (code du Core, même dépôt) | Valide tout message reçu, possède le jeton, possède les dialogues et notifications |
| Core (FastAPI, services, registres) | **De confiance** | Autorise, audite, sert les assets, possède le vrai contrôle de permission |
| Contenu web du plugin (HTML/CSS/JS dans l'iframe) | **Non de confiance** | Aucune capacité héritée ; tout ce qu'il dit est une donnée à valider |
| Code Python du plugin (in-process/subprocess) | Non de confiance dans le modèle ARCH-007, mais hors périmètre de l'iframe | Le mode web ne le contient pas ; limite rappelée §4.11 |
| Utilisateur local | Fait confiance à sa machine, pas au plugin | Décide des grants |
| Navigateur | **Autorité** sur l'application du sandbox et de la CSP | Une faille du navigateur casse l'isolation ; non garanti |

**Conséquence de conception** : le pont parent est écrit comme s'il parlait à un attaquant. Le runtime enfant est écrit pour la robustesse et le protocole, pas comme une frontière de sécurité (l'enfant est la partie non fiable).

### 4.2 Attributs exacts de l'iframe

```html
<iframe
  src="<CORE_ORIGIN>/api/plugins/<plugin-id>/ui/web/<ticket>/<entry>"
  sandbox="allow-scripts"
  allow="accelerometer 'none'; autoplay 'none'; camera 'none'; clipboard-read 'none'; clipboard-write 'none'; display-capture 'none'; encrypted-media 'none'; fullscreen 'none'; geolocation 'none'; gyroscope 'none'; hid 'none'; idle-detection 'none'; magnetometer 'none'; microphone 'none'; midi 'none'; payment 'none'; picture-in-picture 'none'; publickey-credentials-get 'none'; screen-wake-lock 'none'; serial 'none'; usb 'none'; web-share 'none'; xr-spatial-tracking 'none'"
  referrerpolicy="no-referrer"
  title="<libellé localisé de la vue>"
  loading="eager">
</iframe>
```

| Flag / attribut | Retenu | Justification |
|---|---|---|
| `allow-scripts` | **oui** | Le mode web sert précisément du JS. Sans lui, aucun runtime, aucun pont. |
| `allow-same-origin` | **non** | Cœur de l'isolation : force l'origine opaque, empêche l'accès au stockage, aux cookies, au DOM et au jeton du Host. Le combiner avec `allow-scripts` permettrait en plus au contenu de retirer son propre sandbox. |
| `allow-forms` | **non** | Aucune soumission de formulaire légitime : les entrées fonctionnent sans ce flag, les dialogues et la configuration passent par le pont. Évite tout canal réseau par formulaire. |
| `allow-top-navigation`, `allow-top-navigation-by-user-activation` | **non** | Le plugin ne pilote jamais la navigation de premier niveau ; `navigate` passe par le pont (routes internes validées). |
| `allow-popups`, `allow-popups-to-escape-sandbox`, `allow-modals`, `allow-downloads`, `allow-pointer-lock`, `allow-presentation`, `allow-orientation-lock`, `allow-storage-access-by-user-activation` | **non** | Aucune capacité nécessaire en v1 ; chacun ouvre un canal (fenêtre, `alert`, téléchargement, accès au stockage) contraire au confinement. |
| `allow` (Permissions Policy) | **tout refusé explicitement** | Même si un futur navigateur accorde par défaut une fonctionnalité, l'iframe la refuse. La lecture du presse-papiers et l'écriture passent par le pont, côté Host. |
| `referrerpolicy="no-referrer"` | **oui** | L'URL contient le ticket : aucun `Referer` ne doit sortir de l'iframe (ni vers le Core, ni ailleurs). |
| `csp` (attribut) | non utilisé | Expérimental, support inégal ; la CSP est un en-tête de la réponse servie (§4.5), plus fiable. |
| `srcdoc` | **jamais** | Interdirait les URLs relatives et mélangerait contenu du plugin et document du Host ; le contenu vient de la route d'assets. |
| `name` | **jamais renseigné** | `window.name` est un canal latent entre navigations ; pas de nom fourni par le Host. |

### 4.3 Conséquences de l'origine opaque

L'iframe est servie par le Core (son URL a l'origine du Core) mais l'attribut `sandbox` sans `allow-same-origin` force **l'origine opaque** (`"null"`) du document :

| Élément | Effet en origine opaque | Traitement de la spécification |
|---|---|---|
| `document.origin`, `location.origin` vus par le script | `"null"` ; `event.origin` des messages enfant → parent vaut `"null"` | Le parent **ne peut pas** valider par `event.origin` ; il valide `event.source` puis passe au canal privé (BRIDGE-002). |
| `localStorage`, `sessionStorage` | Accès refusé (`SecurityError`) | Aucun état persistant dans l'iframe. L'état du plugin est côté Core (config, stockage) accessible par le pont ou l'API du plugin. |
| Cookies, `document.cookie` | Inaccessibles ; aucun cookie du Host n'est lisible | Le ticket dans l'URL est le seul justificatif ; aucun cookie n'est posé ni attendu (§5). |
| `indexedDB`, `CacheStorage`, `serviceWorker` | Indisponibles dans une origine opaque sandboxée | Interdits de fait ; `worker-src 'none'` en plus. |
| Requêtes relatives (`./app.js`) | Résolues contre l'URL du document (origine Core), donc envoyées au Core avec le préfixe de ticket | C'est le mécanisme voulu : les assets se chargent, la CSP limite la source à la base du ticket. |
| `fetch` / XHR vers le Core | Requête **cross-origin** (`Origin: null`) ; soumise à CORS | `connect-src 'none'` : aucun `fetch` n'est autorisé. Les assets passent par des balises (`script`, `link`, `img`, `font`), et le Core pose `Access-Control-Allow-Origin: null` pour les modules ES et les polices (§5.7). Les données passent par le pont. |
| `window.parent` / `window.top` | `WindowProxy` cross-origin : `postMessage` possible, lecture du DOM impossible ; navigation de premier niveau interdite par le sandbox | Seul `postMessage` est utilisé, avec validation côté parent. |
| `document.referrer` | Vide (`no-referrer`) | Aucune fuite du ticket vers l'extérieur. |
| Historique | Session history propre à l'iframe ; pas d'accès à l'historique du Host | Le Host peut fermer l'iframe à tout moment ; le ticket est révoqué. |
| WebSocket | `connect-src 'none'`, origine opaque | Aucune connexion au canal d'administration ni au serveur du plugin. |
| `window.open`, `alert`, `confirm`, `prompt` | Bloqués (pas de `allow-popups`, `allow-modals`) ; retour `null` ou sans effet | Toute interaction passe par le pont. |
| Téléchargement, plein écran, pointeur capturé | Bloqués | Aucun besoin en v1. |
| Formulaire | Entrées utilisables ; soumission bloquée (`allow-forms` absent, `form-action 'none'`) | Le plugin envoie ses valeurs par le pont. |
| Clavier / focus | L'iframe est une zone focusable ; les événements clavier internes ne remontent pas au Host | Le Host garde le contrôle de ses propres superpositions (§8.3). |
| Stockage en mémoire (`Map`, variables) | Disponible, détruit au démontage | État volatil assumé. |

**Point de vigilance** : la CSP `'self'` dans ce document ne désigne **pas** l'origine Core (l'origine est opaque). Toute source autorisée doit donc être écrite en origine/chemin explicites (§4.5). Une CSP qui écrirait `default-src 'self'` donnerait un document sans aucune ressource autorisée (ou pire, une fausse impression de sécurité).

### 4.4 Capacités héritées du Host : aucune

| Capacité du Host | Hérité ? | Pourquoi |
|---|---|---|
| Jeton loopback (mémoire ou `localStorage` `orbit.ui.loopback-token`) | **Non** | Origine opaque : `localStorage` inaccessible, aucun header injecté, aucun cookie. Le jeton n'apparaît jamais dans l'URL de l'iframe (interdit, §5.1). |
| Cookie de session (DEC-T08), si présent | **Non** | Cookies non lisibles ; les requêtes de l'iframe sont sans credentials utiles et le Core ne pose pas de cookie sur les assets. |
| DOM, styles, variables du Host | **Non** | Cross-origin + sandbox ; toute écriture hors de l'iframe impossible. |
| WebSocket `/api/core/events` | **Non** | Pas de jeton, `connect-src 'none'`. |
| `window` du Host, objets JS, état Pinia, routeur Vue | **Non** | Contexte de navigation séparé ; seuls des messages JSON traversent. |
| Confirmations, toasts, modales du Host | **Non, indirectement via le pont** | Le plugin demande, le Host rend. |
| Permissions de l'utilisateur | **Non** | Chaque méthode du pont est contrôlée côté Core, pas dans l'iframe. |

### 4.5 Politique CSP

La CSP est un **en-tête de la réponse HTML servie** par la route d'assets (pas une balise `<meta>` que le plugin pourrait retirer ou modifier).

```
default-src 'none';
script-src <ASSET_BASE>;
style-src <ASSET_BASE> 'unsafe-inline';
img-src <ASSET_BASE> data:;
font-src <ASSET_BASE>;
media-src 'none';
object-src 'none';
frame-src 'none';
child-src 'none';
worker-src 'none';
manifest-src 'none';
connect-src 'none';
form-action 'none';
base-uri 'none';
frame-ancestors <HOST_ORIGINS>;
sandbox allow-scripts;
```

avec :

- `ASSET_BASE = <CORE_ORIGIN>/api/plugins/<plugin-id>/ui/web/<ticket>` (source hôte avec chemin : seuls les assets de **cette** session de **cette** vue sont autorisés) ;
- `CORE_ORIGIN` = origine publique du Core, calculée côté serveur et **validée** contre une liste d'origines configurées (`server.host`/`server.port`, alias loopback, `server.public_origin` optionnel) ; jamais aveuglément l'en-tête `Host` ;
- `HOST_ORIGINS` = `<CORE_ORIGIN>` (UI web) plus les origines du client desktop déclarées par 13-02 (`tauri://localhost`, `http://tauri.localhost`), plus une éventuelle liste `[server] allowed_frame_ancestors` ; jamais `*`.

| Directive | Valeur | Justification |
|---|---|---|
| `default-src 'none'` | tout refusé par défaut | Base la plus stricte. |
| `script-src <ASSET_BASE>` | scripts externes de la session uniquement, pas d'inline | Interdit inline/`eval` (pas de `'unsafe-inline'`, pas de `'unsafe-eval'`) ; empêche de charger le bundle du Host ou les assets d'un autre plugin depuis l'origine Core. |
| `style-src <ASSET_BASE> 'unsafe-inline'` | CSS de la session + styles inline | Les frameworks injectent des styles inline ; confiné à l'iframe, aucune atteinte au Host. Les `--orbit-*` du pont restent en lecture seule par contrat (BRIDGE-009). |
| `img-src <ASSET_BASE> data:` | images de la session + data URI | `data:` pour les images générées (canvas). Pas de `blob:` (origine opaque) ni d'image distante. |
| `font-src <ASSET_BASE>` | polices servies par le Core | Pas de CDN tiers. |
| `connect-src 'none'` | aucun fetch/XHR/WebSocket/beacon | Aucune exfiltration réseau directe ; les données passent par le pont (décision du prompt). |
| `form-action 'none'` | aucune soumission | Double du flag sandbox absent. |
| `base-uri 'none'` | `<base>` interdit | Empêche la réécriture de toutes les URLs relatives. |
| `frame-src`/`child-src`/`worker-src`/`media-src`/`manifest-src 'none'` | aucun sous-contexte | Pas de poupée russe, pas de worker, pas de média. |
| `frame-ancestors <HOST_ORIGINS>` | seul le Host peut encadrer | Le document d'assets n'est pas encadrable ailleurs ; `X-Frame-Options` est **omis** pour ce document (sinon DENY bloquerait le Host). |
| `sandbox allow-scripts` | deuxième verrou | Même si l'attribut d'iframe était mal configuré, le document reste sandboxé à origine opaque ; les drapeaux se cumulent (intersection), jamais ne s'élargissent. |

**Ce que la CSP ne fait pas** : elle ne protège pas le Host contre un contenu qui dessine une fausse UI **dans son cadre** (§4.10 T3) ; elle ne prévient pas un CPU burn du JS du plugin (T6) ; elle dépend du respect de la CSP par le navigateur.

### 4.6 Politique réseau de l'iframe

| Ressource | Autorisée ? | Pourquoi |
|---|---|---|
| Assets de la session (HTML d'entrée, JS, CSS, images, polices, JSON) | Oui, via `<ASSET_BASE>` | Contenu possédé par le plugin, statique, servi par le Core. |
| Images `data:` | Oui | Générées localement (canvas → data URL) ; aucun réseau. |
| Requête vers l'API du Core ou celle d'un autre plugin | **Non** (CSP + pas de jeton) | Le seul chemin est le pont, borné au plugin appelant. |
| CDN, police distante, image distante, analytics, WebSocket distant | **Non** | Aucune source tierce ; pas de fuite réseau. |
| `fetch` de ses propres assets | **Non** en v1 (`connect-src 'none'`) | Conséquence assumée : données statiques embarquées en JS/JSON inline ou servies par l'API du plugin via `api.request`. À réévaluer si le besoin est réel (extension de capacité documentée). |
| Navigation de l'iframe vers une autre page Core | Techniquement possible (auto-navigation), mais la page du Host est `frame-ancestors 'none'` ; l'API sans jeton répond 401 | Pas de rebond utile ; aucune capacité acquise. |

### 4.7 Ce que le plugin fait directement, ce qui doit passer par le pont

| Directement dans l'iframe (sans pont) | Uniquement par le pont |
|---|---|
| Exécuter son JS, construire son DOM, ses styles inline (confinés), Canvas 2D, ses entrées, ses validations locales | Navigation vers une autre vue du plugin (`navigate`) |
| Lire ses propres assets par balises | Thème courant en valeurs JS (`theme.get`), changement de thème (événement) |
| Manuellement, sans API Host : son état mémoire, son routage par fragment (`#/...`) | Notifications toast/push, demandes d'action |
| Calculs, tri, filtrage de ses propres données | Dialogues de confirmation natifs |
| `postMessage` brut vers le parent (toléré mais sans effet) | Abonnement aux événements du plugin |
| Afficher ce qu'il veut **dans son rectangle** | Invocation d'actions de vue (`action.invoke`) |
| | Appels aux routes HTTP du plugin (`api.request`) |
| | Lecture/écriture de la configuration (`config.get`/`config.save`) |
| | Écriture presse-papiers (`clipboard.write`) |
| | Signaler `ui.ready`, `ui.resize` |

### 4.8 Règles de présentation du Host (anti-UI spoofing)

- **WEB-SEC-007 (MUST)** : l'iframe est toujours présentée dans un cadre visible du Host, avec : un en-tête possédant le titre de vue (h1), le nom du plugin et un badge « Plugin content » ; une bordure de 1 px tokenisée ; un fond de surface du Host ; jamais en plein écran, jamais en overlay au-dessus du chrome du Host, jamais redimensionnable au-delà de la zone de contenu (LAYOUT-010).
- **WEB-SEC-008 (MUST)** : la hauteur de l'iframe est contrôlée par le Host, bornée `[120, 4000]` px, mise à jour par `ui.resize` avec un pas minimal de 4 px et au plus 10 fois par seconde ; la largeur est celle de la zone de contenu (le plugin ne la fixe pas).
- **WEB-SEC-009 (MUST)** : les dialogues, toasts et notifications demandés par le pont sont rendus **hors** de l'iframe, par les composants du Host, avec la source `plugin:<id>` visible (CUI-1301, PLUGIN-ISO-005).
- **WEB-SEC-010 (MUST)** : aucun titre, libellé ou message du plugin n'est rendu en HTML ; texte échappé et tronqué (CUI-1705, TYPO-007).
- **Limite honnête** : le plugin peut dessiner, **dans son cadre**, un faux bouton « Supprimer le plugin » ou une fausse bannière. Le cadre et le libellé de source réduisent la confusion ; ils ne l'éliminent pas. Les actions sensibles demandées par le pont sont confirmées par le Host, et aucune action d'administration du Core n'est accessible au pont. C'est le risque résiduel T3.

### 4.9 Matrice de menace iframe ↔ Host

| # | Menace | Vecteur | Atténuation prévue | Risque résiduel assumé |
|---|---|---|---|---|
| T1 | Lire le DOM, le stockage ou le jeton du Host | Script de plugin tentant `parent.document`, `localStorage`, cookies | Origine opaque (sandbox sans `allow-same-origin`) ; jeton jamais dans l'URL ; pont en données ; CSP sans origine Host ; `allow` tout refusé | Une faille du navigateur (SOP/sandbox) casserait l'isolation. Non garanti (WEB-SEC-001/002). |
| T2 | Navigation de premier niveau / phishing plein écran | `top.location = …`, `window.open`, formulaire, `<a target=_top>` | Aucun `allow-top-navigation*`, `allow-popups`, `allow-forms` ; `form-action 'none'` ; cadre visible non plein écran | L'iframe peut afficher une fausse page de connexion **dans son cadre** ; le cadre et le libellé de source restent visibles (T3). |
| T3 | UI spoofing : fausse modale, faux bouton Host, faux toast | HTML/CSS du plugin imitant le chrome du Host | Cadre visible + en-tête Host + badge source ; les vrais dialogues/toasts sont hors iframe ; aucune action d'administration accessible par le pont ; confirmations Host pour les opérations sensibles | Le plugin peut tromper visuellement dans son rectangle. Mitigation humaine (source visible), pas une garantie technique (WEB-SEC-007/009). |
| T4 | Clickjacking : superposer l'iframe au chrome du Host, ou le Host à l'iframe | `position: fixed`, z-index, redimensionnement | L'iframe est un enfant de la zone de contenu, sans portée sur le chrome ; z-index du Host supérieur ; hauteur/largeur contrôlées ; `frame-ancestors` empêche d'encadrer le Host ailleurs | Le plugin peut piéger un clic **à l'intérieur** de son cadre (self-clickjacking) ; les actions sensibles passent par une confirmation Host. |
| T5 | Messages forgés / injection dans le pont | Un autre cadre ou un script tiers poste de faux messages ; un plugin envoie des paramètres malformés | Validation `event.source === iframe.contentWindow` au handshake, canal `MessageChannel` privé ensuite, nonce de session, schéma fermé par méthode, refus des champs inconnus, taille/type validés, aucune évaluation | Un XSS dans le plugin lui-même reste un XSS dans l'iframe (sans effet sur le Host). Le pont ne fait confiance à aucun message. |
| T6 | Déni de service : boucle CPU, messages géants, flood | `while(true)`, 10 000 messages/s, JSON de 50 Mio | Taille max 64 Kio, débit 50 req/s (rafale 100), requêtes en attente 32, timeouts par méthode, 3 violations → fermeture ; handshake borné 10 s ; `ui.resize` limité | Le JS d'une iframe ne peut pas être préempté par le Host : une boucle bloque **le cadre** (voire un thread du navigateur). Le Host ne l'attend jamais ; l'utilisateur peut naviguer ailleurs. Pas de garantie CPU (DEC-V02, arch. 17 §3). |
| T7 | Fuite d'événements d'autres plugins | `events.subscribe` sur un pattern large | Abonnement limité à `event.<plugin-id>.*` / `plugin.<plugin-id>.*`, filtrage Core, payloads filtrés et bornés, sessions séparées, aucun stockage partagé | Les événements publics du plugin appelant peuvent contenir des données qu'il a lui-même publiées ; c'est son périmètre. |
| T8 | Exfiltration réseau | `fetch`, WebSocket, image distante, formulaire, popup, navigation | CSP (`connect-src 'none'`, sources limitées), sandbox, `no-referrer`, `allow` refusé, aucun token | Canaux auxiliaires (timing, taille des messages du pont, contenu affiché à l'utilisateur) non couverts ; le pont `api.request` atteint les routes du plugin, qui peuvent elles-mêmes sortir sur le réseau côté Python (hors périmètre iframe, arch. 17). |
| T9 | Persistance après désactivation | Service worker, cache, storage, iframe gardée en mémoire | Origine opaque sans storage ni SW ; iframe démontée au Stop/désactivation, session révoquée, ticket invalidé ; bfcache sans portée sur la session révoquée (revalidation au retour) | Un snapshot de page restauré par bfcache pourrait afficher du contenu figé ; le pont est mort (port fermé) et l'asset suivant répond 404. |
| T10 | Vol ou abus du ticket d'assets | Ticket lu dans l'URL, l'historique, un log ou le Referer | 256 bits aléatoires, hash au repos, lié à `(plugin, view, session)`, TTL court renouvelable, révocation, `no-store`, `no-referrer`, aucune journalisation du ticket, portée asset-only | Un utilisateur local qui inspecte son navigateur lit le ticket (il est déjà le propriétaire de la machine) ; l'impact reste la lecture des assets statiques de cette vue, jamais l'API. |
| T11 | Fuite du ticket dans les logs / l'historique | Log d'accès Uvicorn qui journalise le chemin complet ; sous-navigation dans l'historique de session | Filtre de rédaction obligatoire (§5.11) ; `no-store` ; TTL ; révocation ; historique de l'iframe détruit au démontage | Les journaux antérieurs au filtre pourraient contenir le ticket ; le TTL et la révocation limitent la fenêtre. À vérifier en 15-03. |
| T12 | Attaquer l'API d'administration via le ticket ou le pont | Utiliser le ticket en `Authorization`, appeler `/api/core/...` via `api.request` ou `navigate` | Le ticket n'authentifie que la route d'assets (`/api/plugins/<id>/ui/web/...`) ; `api.request` est lié au namespace du plugin ; `navigate` est limité aux vues du plugin ; chaque route admin exige le jeton loopback, absent de l'iframe | Aucun connu ; prouvé par les scénarios §5.12. |
| T13 | XSS via une chaîne du pont rendue par le Host | Toast/dialog contenant du HTML | Le Host rend les messages comme texte, tronqués, jamais `v-html` ; clés/structures validées ; tests 15-05. | Aucun connu si la règle est respectée ; dépend de la revue de code du Host. |
| T14 | Dépendance tierce dans les assets | CDN, lib externe chargée à distance | CSP sans origine tierce ; tous les assets viennent du dossier du plugin ; la revue de plugin s'applique à son code. | Le plugin peut embarquer une bibliothèque vulnérable dans ses propres assets : risque du plugin, confiné à son iframe ; signalé par la revue de sécurité du plugin. |

### 4.10 Matrice de refus par défaut du pont

| Méthode | Capacité déclarable | Méthode de base (toujours disponible) | Sans déclaration |
|---|---|---|---|
| `ui.ready` | — | oui | toujours autorisée |
| `ui.resize` | — | oui | toujours autorisée (notice) |
| `theme.get` | — (lecture seule du thème) | oui | toujours autorisée |
| `navigate` | `navigate` | non | `BRIDGE_METHOD_NOT_DECLARED` |
| `notify.toast`, `notify.push` | `notify` | non | refusée |
| `dialog.confirm` | `dialogs` | non | refusée |
| `events.subscribe`, `events.unsubscribe` | `events` | non | refusée |
| `action.invoke` | `actions` | non | refusée |
| `api.request` | `api` | non | refusée |
| `config.get` | `config.read` | non | refusée |
| `config.save` | `config.write` | non | refusée |
| `clipboard.write` | `clipboard` | non | refusée |

Une méthode inconnue est `BRIDGE_METHOD_UNKNOWN` ; une méthode connue mais non déclarée est `BRIDGE_METHOD_NOT_DECLARED` ; une méthode déclarée mais dont la permission sous-jacente manque est `PERMISSION_DENIED`. Les trois sont distinctes pour l'observabilité, toutes refusent.

### 4.11 Limites honnêtes (ARCH-007)

1. **Le navigateur est l'autorité** : l'isolation repose sur l'implémentation du sandbox, de l'origine opaque et de la CSP. Une faille du navigateur (ou une extension malveillante, ou un devtools) dépasse ce modèle.
2. **Le code web du plugin s'exécute réellement** sur la machine de l'utilisateur, dans le navigateur : ce n'est pas de l'« affichage pur ».
3. **Le code Python du plugin reste hors du périmètre de l'iframe** : in-process par défaut, il a accès au processus Orbit (DEC-V02, arch. 17 §1–3). Le mode web ne contient pas le plugin côté serveur ; il contient son **UI**.
4. **Le spoofing visuel dans le cadre** n'est pas techniquement éliminable (T3).
5. **Le CPU/la mémoire du navigateur** ne sont pas préemptibles par le Host (T6) ; les limites du protocole bornent les messages, pas une boucle de calcul.
6. **L'accessibilité du contenu du plugin** dépend du plugin : le Host fournit le cadre, le titre et les thèmes, pas la conformité de l'arbre interne (§8).
7. **L'iframe ne protège pas contre un plugin Python malveillant** qui aurait accès au système de fichiers ou au réseau via son code serveur ; il relève des garanties/subprocess d'arch. 17.
8. **Le mode web n'est pas une sandbox OS** : il n'y a ni seccomp, ni conteneur, ni WASM.

---

## 5. Service des assets et ticket de session (§5.3)

### 5.1 Modèle et non-objectifs

Le ticket est une **capacité de lecture d'assets**, courte, opaque et aléatoire. Il n'est **pas** un jeton d'authentification : il n'ouvre ni l'API d'administration, ni l'API d'un plugin, ni le WebSocket, ni la configuration, ni une action. Il ne remplace pas la session du Host : c'est le Host qui l'obtient avec le jeton loopback et le place dans l'URL de l'iframe.

Pourquoi un ticket : une iframe ne peut pas poser d'en-tête `Authorization` sur les requêtes de ses sous-ressources (scripts, styles, images, polices) ; un cookie serait partagé avec l'origine Core et lisible par le Host, contraire à l'isolation ; le jeton loopback dans l'URL est **interdit** (il n'apparaît jamais dans l'URL de l'iframe). Le ticket est la seule solution qui isole la capacité de lecture d'assets sans exposer le jeton.

### 5.2 Génération, stockage et liaison

- **WEB-SESSION-001 (MUST)** : ticket = 32 octets issus d'un CSPRNG (`secrets.token_bytes(32)`) encodés en base64url sans padding → 43 caractères `[A-Za-z0-9_-]`. Entropie ≥ 256 bits. Jamais dérivé d'un `plugin_id`, d'un compteur ou d'un horodatage.
- Le Core ne conserve **que** le hash SHA-256 du ticket, en mémoire, avec `hmac.compare_digest` à la vérification. Le ticket en clair n'est jamais persisté, jamais loggé, jamais audité.
- **Liaison** : `(plugin_id, view_id, session_id, principal="user", created_at, expires_at, last_renewed_at, last_asset_at)`.
- `session_id` : `ws_` + 32 hexadécimaux (16 octets aléatoires), **non secret**, connu du Host et de l'iframe (il peut apparaître dans les logs sans risque).
- **Durée de vie** : TTL de 15 minutes, renouvelable par le **Host** (authentifié loopback) tant que la vue est affichée ; maximum absolu 8 heures ; expiration d'inactivité 30 minutes sans requête d'asset ni renouvellement. À l'expiration, les requêtes d'assets retournent 404 uniforme et le pont est fermé avec `BRIDGE_SESSION_CLOSED`.
- **Révocation** : à la fermeture de la vue (démontage), au Stop/désactivation/désinstallation du plugin, au redémarrage du plugin (Stop), au redémarrage du Core (sessions en mémoire perdues), sur violation de protocole, sur décision de l'utilisateur (fermer la vue). Immédiate : la prochaine requête répond 404.
- **WEB-SESSION-002 (MUST)** : un ticket n'est valide que pour le `plugin_id` et la `view_id` de sa session. Un ticket utilisé sous un autre `plugin_id` dans l'URL (ou pour une autre vue) est rejeté comme inconnu (404), même s'il existe.
- **WEB-SESSION-004 (MUST)** : nombre borné de sessions simultanées : 4 par vue, 16 par plugin, 64 par Core. Au-delà : `POST …/web-session` répond 429 `RATE_LIMITED` avec `Retry-After: 1` et `details.reason = "session-limit"` ; jamais d'éviction silencieuse d'une session active.

### 5.3 Machine à états d'une session web

| État | Entrée | Sortie | Effet |
|---|---|---|---|
| `requested` | `POST …/web-session` accepté | `active` (réponse 201) | Génération du ticket + hash, audit |
| `active` | Réponse au Host | `renewed`, `expired`, `revoked`, `closed` | Asset GET autorisé (200/304), pont ouvert après handshake |
| `renewed` | `POST …/renew` par le Host | `active` | Nouvelle `expires_at` (TTL glissant, plafond absolu) |
| `expired` | TTL dépassé | terminal | 404 des assets, pont fermé, événement `closed(reason=expired)` |
| `revoked` | Stop/désactivation/désinstallation/violation | terminal | 404, pont fermé, iframe démontée ou écran CUI-1505 |
| `closed` | Départ de la vue (`DELETE` ou démontage) | terminal | 404, pont fermé proprement |

Transitions interdites : pas de retour de `expired`/`revoked`/`closed` vers `active` (un nouveau montage crée une nouvelle session). Pas de partage d'une session entre deux iframes.

### 5.4 Routes

Toutes les routes vivent sous `/api/plugins/{plugin_id}/ui/…` (jamais `/api/core/…`) et suivent le format d'erreur commun d'arch. 10 §9.

| Méthode | Chemin | Auth | Corps / réponse | Rôle |
|---|---|---|---|---|
| POST | `/api/plugins/{plugin_id}/ui/views/{view_id}/web-session` | Jeton loopback (`user`), permission de navigation CUI-317 | `{}` → `201 {session_id, ticket, expires_at, renew_after_seconds, entry_path, bridge_version}` | Ouvre une session web pour une vue web active |
| POST | `/api/plugins/{plugin_id}/ui/views/{view_id}/web-session/{session_id}/renew` | Jeton loopback | `{}` → `200 {expires_at}` | Renouvelle tant que la vue est affichée |
| DELETE | `/api/plugins/{plugin_id}/ui/views/{view_id}/web-session/{session_id}` | Jeton loopback | → `204` | Ferme proprement (départ de la vue) |
| GET/HEAD | `/api/plugins/{plugin_id}/ui/web/{ticket}/{asset_path}` | **Ticket seul** (pas de jeton) | Assets, voir §5.6–5.7 | Sert les assets de la session |
| GET/HEAD | `/api/plugins/{plugin_id}/ui/web/{ticket}/__orbit__/bridge.js` | Ticket | Runtime du pont, `text/javascript` | Runtime enfant |
| GET/HEAD | `/api/plugins/{plugin_id}/ui/web/{ticket}/__orbit__/theme.css` | Ticket | Feuille de tokens sémantiques du thème courant | Thème |
| GET/HEAD | `/api/plugins/{plugin_id}/ui/web/{ticket}/__orbit__/fonts.css` | Ticket | Déclarations `@font-face` du design system | Polices |

Détails de création :

- `plugin_id` et `view_id` doivent exister, appartenir au même plugin, être `renderer: web`, et le plugin doit être `ACTIVE` ou `PAUSED` (sinon `409 PLUGIN_INACTIVE` ou `404 NOT_FOUND`, sans ambiguïté pour un appelant authentifié) ;
- la permission de navigation de la vue est évaluée **sans cache** pour le principal `user` ; refus → `403 PERMISSION_DENIED` (CUI-317) ;
- l'émission est auditée (`session_id`, `plugin_id`, `view_id`, jamais le ticket) ;
- la réponse porte `Cache-Control: no-store` ;
- le corps ne contient jamais le jeton loopback, ni un hash exploitable, ni une origine secrète.

Réponses d'erreur de la route d'assets : **404 uniforme** (§5.9) pour ticket inconnu, mal formé, expiré, révoqué, plugin inconnu/inactif, vue inconnue, asset inexistant, traversée, lien symbolique, type non autorisé. Le corps est un texte court `Not found.` (ou le format JSON commun sans distinction) avec les en-têtes de sécurité ; aucune variation de statut, de taille ou de message qui distinguerait la cause.

### 5.5 Résolution de `asset_path` (algorithme normatif)

**WEB-ASSET-001 (MUST)** : la résolution suit exactement ces étapes, dans cet ordre, et toute étape en échec → 404.

1. Longueur totale de l'URL ≤ 1024 octets ; `asset_path` ≤ 512 caractères.
2. `asset_path` brut : refuser NUL, caractères de contrôle (`\x00-\x1F\x7F`), `\`, `:` (lecteur Windows), toute séquence non ASCII.
3. Décoder **une seule fois** en pourcentage (`urllib.parse.unquote(..., errors="strict")`). Refuser si le résultat contient encore `%` (ambiguïté de double encodage), un octet non UTF-8, ou un caractère hors de `[A-Za-z0-9._~/-]`.
4. Refuser un chemin absolu (`/...`), un segment vide interne (`//`), un segment `.` ou `..`, un segment terminé par `.` ou espace, un nom de périphérique réservé (`CON`, `PRN`, `AUX`, `NUL`, `COM1..9`, `LPT1..9`, insensible à la casse).
5. Si `asset_path` est vide → servir `web.entry` exactement. Si `asset_path` finit par `/` → servir `<dir>/index.html` **seulement** si ce fichier existe comme fichier régulier ; jamais de listing.
6. Si le premier segment est `__orbit__` → résoudre dans l'espace du runtime (whitelist exacte : `bridge.js`, `theme.css`, `fonts.css`), jamais sur disque, et jamais un autre nom.
7. Résoudre la racine : `root = (plugin_dir / web.assets).resolve(strict=True)` ; vérifier que `root` est un répertoire, sous `plugin_dir.resolve()`, sans lien symbolique sur le chemin de la racine.
8. Parcourir les segments avec `os.open(segment, O_RDONLY | O_NOFOLLOW, dir_fd=parent_fd)` : interdit tout lien symbolique **à chaque composant** (pas seulement final) et élimine la course TOCTOU. Un répertoire intermédiaire est `O_DIRECTORY` ; le dernier composant doit être un fichier régulier (`fstat` : `S_ISREG`, pas de FIFO/périphérique/socket).
9. Vérifier que le descripteur final est sous la racine (`/proc/self/fd` ou `os.path.commonpath` sur le chemin réel) ; fermer tous les descripteurs.
10. Profondeur ≤ 16 segments ; nom de fichier ≤ 255 octets.
11. Type MIME déduit **uniquement de l'extension** du nom réel (§5.6) ; extension inconnue → 404.
12. Lire le fichier par le descripteur (pas par le chemin) pour éviter le remplacement après vérification ; taille réelle ≤ 5 Mio et ≤ quota restant.

**WEB-ASSET-002 (MUST)** : aucun lien symbolique, dur (hardlink vers un fichier hors racine impossible à distinguer par chemin mais la racine est vérifiée ; les hardlinks hors racine restent un risque local de l'opérateur), point de montage ou `..` ne peut faire sortir du dossier. Toute tentative est journalisée (sans ticket) comme refus.

### 5.6 Liste blanche MIME

| Extension | `Content-Type` | Autorisé |
|---|---|---|
| `.html` | `text/html; charset=utf-8` | **Entrée uniquement** (et `index.html` de sous-dossier) ; jamais un fragment injecté au Host |
| `.js`, `.mjs` | `text/javascript; charset=utf-8` | Oui |
| `.css` | `text/css; charset=utf-8` | Oui |
| `.json` | `application/json; charset=utf-8` | Oui (statique, chargé par balise ou par le plugin) |
| `.txt` | `text/plain; charset=utf-8` | Oui |
| `.png` | `image/png` | Oui |
| `.jpg`, `.jpeg` | `image/jpeg` | Oui |
| `.gif` | `image/gif` | Oui |
| `.webp` | `image/webp` | Oui |
| `.avif` | `image/avif` | Oui |
| `.svg` | `image/svg+xml` | Oui (confiné à l'iframe ; jamais inliné au Host) |
| `.woff2` | `font/woff2` | Oui |
| `.ico` | `image/x-icon` | Oui |
| `.wasm`, `.xml`, `.pdf`, `.zip`, `.mp4`, `.woff`/`.ttf`, `.map`, tout autre | — | **Non** (404) |

- **WEB-ASSET-003 (MUST)** : `Content-Type` déduit de l'extension seule, jamais du contenu ni d'un champ fourni par le plugin ; `X-Content-Type-Options: nosniff` sur toutes les réponses ; `Content-Disposition: inline`.
- Aucun `.map` source map servi (évite d'exposer des chemins internes) ; le plugin peut les exclure de son dossier.

### 5.7 En-têtes de réponse

| En-tête | Document HTML (entrée) | Sous-ressource |
|---|---|---|
| `Content-Type` | `text/html; charset=utf-8` | Selon §5.6 |
| `Content-Security-Policy` | Politique complète §4.5 | Politique complète §4.5 également (elle ne s'applique qu'à un chargement en tant que document : défense en profondeur si l'iframe s'auto-navigue vers un SVG/JS servi sans CSP) |
| `X-Content-Type-Options` | `nosniff` | `nosniff` |
| `Referrer-Policy` | `no-referrer` | `no-referrer` |
| `Cache-Control` | `no-store` | `no-store` |
| `ETag` | Optionnel (hash du contenu), permet `If-None-Match` → 304 sans stockage | Optionnel, même règle |
| `Access-Control-Allow-Origin` | `null` | `null` (modules ES et polices) |
| `Vary` | `Origin` | `Origin` |
| `Cross-Origin-Resource-Policy` | `cross-origin` | `cross-origin` |
| `Permissions-Policy` | Tout refusé (§4.2) | Tout refusé |
| `X-Frame-Options` | **Omis** (sinon DENY bloquerait le Host) | Omis |
| `Content-Disposition` | `inline` | `inline` |
| `Accept-Ranges` | Omis (pas de Range) | Omis |

**WEB-ASSET-004 (MUST)** : `no-store` systématique, aucun listing de répertoire, aucun index généré, aucune redirection vers un slash final (un chemin de répertoire sans `index.html` est 404). Justification : l'URL porte un secret de session ; elle ne doit jamais entrer dans un cache disque ou partagé. L'ETag permet une revalidation en mémoire sans stockage.

`Access-Control-Allow-Origin: null` avec `Vary: Origin` est assumé : les modules ES et les polices sont des requêtes CORS, et l'origine de l'iframe est opaque. Aucun `Access-Control-Allow-Credentials` n'est envoyé, aucun cookie n'est lu, et le ticket est la seule capacité ; une origine opaque tierce qui ne connaît pas le ticket ne peut rien lire. C'est un usage documenté, à ne pas généraliser aux routes d'API.

### 5.8 Quotas

| Ressource | Limite | Vérification |
|---|---|---|
| Taille totale des assets d'une vue | 20 Mio | Installation + chargement |
| Nombre de fichiers | 2 000 | Installation |
| Taille d'un fichier | 5 Mio | Installation + service |
| Taille de la page d'entrée | 1 Mio | Installation |
| Profondeur | 16 | Service |
| Longueur de chemin | 512 caractères | Service |
| Débit d'assets par ticket | 200 requêtes/s, rafale 400 | Service (token bucket) ; excès → 429 `RATE_LIMITED` avec `Retry-After` |
| Octets servis par session | 100 Mio | Service ; excès → session fermée (reason `quota`) |
| Sessions simultanées | 4/vue, 16/plugin, 64/Core | Création |

Les quotas protègent la stabilité, pas la sécurité (arch. 12 §8) ; ils n'autorisent rien.

### 5.9 Sémantique d'erreur

- Ticket inconnu, mal formé, expiré, révoqué, plugin inactif, vue inconnue, asset absent, tentative de traversée, symlink, MIME non autorisé : **404 uniforme**, corps constant, en-têtes identiques, aucune indication de la cause, aucun temps de réponse dépendant de l'existence du ticket au-delà du hash constant-time.
- Tentatives répétées de tickets invalides : rate limit par adresse cliente (30 échecs/min → 429), sans journaliser le ticket.
- Erreurs serveur internes (disque illisible) : 404 également pour ne pas exposer d'état ; l'incident est journalisé côté Core.
- Le Host ne distingue pas « ticket expiré » de « plugin arrêté » : il réagit en démontant l'iframe et en affichant l'écran CUI-1505 ou une Error Boundary avec Retry.

### 5.10 Plugin arrêté, en pause, désactivé

| État du plugin | Assets | Pont | Iframe |
|---|---|---|---|
| `ACTIVE` | 200 | Ouvert | Montée |
| `PAUSED` | 200 (la vue reste consultable, cohérent avec le descriptif qui reste publié en pause) | Ouvert, méthodes dépendant d'un service indisponible → `CAPABILITY_UNAVAILABLE` | Montée |
| `STOPPING`, `STOPPED`, `DISABLED`, `FAILED`, `UNINSTALLED`… | 404 (sessions révoquées au Stop) | Fermé (`BRIDGE_SESSION_CLOSED`) | Démontée ; CUI-1505 si l'utilisateur est dans la vue |
| Redémarrage (hot reload DEC-V26) | 404 pendant l'arrêt, nouveaux assets après réactivation | Fermé, puis nouvelle session au rechargement de la vue | Écran « plugin redémarré » avec Reload, ou CUI-1505 si désactivé |

### 5.11 Journalisation et rédaction du ticket

**WEB-ASSET-006 (MUST)** : le ticket n'apparaît **jamais** dans un log, une erreur, une trace, un audit, un événement ou une métrique.

- Le log d'accès HTTP d'Uvicorn journalise l'URL complète : un **filtre de rédaction** doit remplacer le segment de ticket par `[redacted]` (motif `(/ui/web/)[A-Za-z0-9_-]{43}(/|$)`) avant émission. Ce filtre est un livrable de 15-03, testé (log avec ticket → aucun ticket).
- Les logs du service d'assets portent : `plugin_id`, `view_id`, `session_id`, chemin **relatif nettoyé** (après résolution, jamais la requête brute), statut, octets, latence. Pas de ticket, pas de query, pas d'`Origin` complet.
- Les refus sont journalisés avec la cause interne (traversée, symlink, MIME, ticket inconnu) **côté serveur seulement** ; la réponse reste uniforme.

### 5.12 Preuve que le ticket n'ouvre pas l'API d'administration

Scénarios contractuels (à tester en 15-03 avec un vrai Core) :

| Scénario | Attendu |
|---|---|
| `GET /api/core/plugins` avec `Authorization: Bearer <ticket>` | 401 `UNAUTHENTICATED` |
| `GET /api/core/plugins?token=<ticket>` | 401 |
| `GET /api/plugins/<autre-plugin>/ui/web/<ticket>/index.html` | 404 (liaison plugin) |
| `GET /api/plugins/<plugin>/ui/views/<autre-vue>/web-session` avec le ticket en bearer | 401 |
| `POST /api/plugins/<plugin>/ui/invoke` avec le ticket en bearer | 401 |
| `POST …/web-session` avec le ticket en bearer | 401 |
| `GET /api/plugins/<plugin>/v1/<route>` avec le ticket en bearer | 401 (jeton de clé/loopback requis) |
| WebSocket `/api/core/events?token=<ticket>` | 401, fermé |
| `GET` asset avec le **jeton loopback** à la place du ticket | 404 (le jeton n'est pas un ticket) |
| `GET` asset avec ticket valide d'une autre session du même plugin | 200 si même vue (le ticket est la capacité de la session) ; 404 si autre vue |
| Ticket expiré/après `DELETE` | 404 |

Le test « jeton loopback à la place du ticket → 404 » prouve la séparation des deux secrets dans les deux sens.

---

## 6. Pont `orbit.ui.bridge/1` (§5.4)

### 6.1 Rôles et runtime

- **Parent** : code du Host (UI Vue), de confiance ; possède la session (ticket), le routeur, les services (notification, dialogues, thème, API), et valide tout.
- **Enfant** : `__orbit__/bridge.js`, runtime fourni par le Core (pas par le plugin), chargé par la page d'entrée du plugin dans l'iframe. Il expose `window.orbit` (§6.8) et parle le protocole. Il est écrit sans framework, sans dépendance, en JS largement compatible (`ES2019`), IIFE, non module (chargé par `<script src>` classique).
- **WEB-SESSION-005 (MUST)** : la page d'entrée doit charger `./__orbit__/bridge.js` une seule fois, en premier script de `<head>`. Le Core sert ce fichier depuis son propre paquet, jamais depuis le dossier du plugin (namespace réservé). L'absence du script est un avertissement d'installation ; au runtime, sans `ui.ready` sous 10 s, le Host affiche l'Error Boundary locale « Cette vue n'a pas pu se connecter à Orbit » avec Retry (CUI-1508).
- Le runtime n'est **pas** une frontière de sécurité : il peut être contourné ou réécrit par le plugin. Toutes les garanties sont dans la validation faite par le parent et le Core.

### 6.2 Handshake

```mermaid
sequenceDiagram
    participant H as Host (parent)
    participant F as Iframe (runtime enfant)
    H->>F: iframe.src = ASSET_BASE/entry#orbit=<nonce>
    F->>H: postMessage({orbit:"orbit.ui.bridge/1", kind:"hello", nonce}, "*")
    Note over H: event.source === iframe.contentWindow<br/>nonce identique, schéma valide
    H->>F: postMessage({orbit:"orbit.ui.bridge/1", kind:"accept", nonce}, "*", [port2])
    Note over F: event.source === window.parent, nonce identique<br/>port = event.ports[0]
    F->>H: port: {orbit, id, method:"ui.ready", params:{bridge_version:"1"}}
    H->>F: port: {orbit, id, ok:true, result:{session_id, plugin_id, view_id, theme, locale, capabilities, limits}}
    Note over H,F: tous les échanges suivants sur le port uniquement
    F->>H: port: {orbit, kind:"notice", method:"ui.resize", params:{height:640}}
    H->>F: port: {orbit, kind:"notice", method:"theme.changed", params:{theme:{...}}}
```

Règles :

- **BRIDGE-001 (MUST)** : version protocole `orbit.ui.bridge/1` portée par chaque message (`orbit`).
- **BRIDGE-002 (MUST)** : le parent ne traite que les messages dont `event.source === iframe.contentWindow` (le `contentWindow` de **cette** iframe, pas un autre cadre) et dont `data.orbit` et le schéma sont valides. L'`event.origin` vaut `"null"` et n'est **pas** un critère d'acceptation (documenté). Après l'`accept`, tout message reçu sur `window` est ignoré : seul le `MessagePort` est écouté.
- Le `nonce` (128 bits, `crypto.getRandomValues`, transmis dans le fragment d'URL, jamais envoyé au serveur, jamais loggé) corrèle le hello à la session ; un hello avec un nonce erroné est ignoré.
- Un second `hello` est ignoré. Un `accept` sans hello préalable est impossible côté enfant (il n'a pas de port).
- **Handshake timeout** : 10 s sans `ui.ready` → fermeture du port (s'il existe), iframe démontée, état d'erreur local. Le runtime peut être rechargé par Retry (nouvelle session, nouveau ticket).
- À chaque navigation de l'iframe (`load`), le handshake est réinitialisé : nouveau nonce, nouveau port, l'ancien port est fermé.
- Le `nonce` ne doit pas apparaître dans les logs ; il est dans le fragment, non transmis au serveur, mais le Host le garde en mémoire.

### 6.3 Enveloppe et classes de messages

Enveloppe commune (JSON, UTF-8, ≤ 64 Kio sérialisé) :

```jsonc
{
  "orbit": "orbit.ui.bridge/1",   // constante
  "id": "1f0d…",                  // requête : présent, 8..64 chars [A-Za-z0-9_-], unique par session
  "method": "theme.get",          // requête/notice
  "params": { }                   // objet, schéma par méthode
}
```

Réponses :

```jsonc
{ "orbit": "orbit.ui.bridge/1", "id": "1f0d…", "ok": true, "result": { } }
{ "orbit": "orbit.ui.bridge/1", "id": "1f0d…", "ok": false,
  "error": { "code": "PERMISSION_DENIED", "message": "Not permitted.",
             "retryable": false, "details": { } } }
```

Notices (sans réponse) :

```jsonc
{ "orbit": "orbit.ui.bridge/1", "kind": "notice", "method": "theme.changed", "params": { } }
{ "orbit": "orbit.ui.bridge/1", "kind": "notice", "method": "event", "params": { "subscription_id": "sub_1", "type": "event.garmin.run.completed", "data": { } } }
{ "orbit": "orbit.ui.bridge/1", "kind": "notice", "method": "close", "params": { "reason": "host-unmount" } }
```

Règles :

- **BRIDGE-003 (MUST)** : schéma fermé par méthode (`additionalProperties: false`), types stricts, champs inconnus rejetés, chaînes bornées, aucune valeur interprétée (`eval`, template, sélecteur, URL arbitraire).
- `id` unique par session (le parent rejette un doublon en attente), réponse corrélée une seule fois, réponses orphelines ignorées.
- Une requête sans réponse après timeout produit côté enfant un rejet `BRIDGE_TIMEOUT` ; côté parent l'entrée en attente est libérée.
- **BRIDGE-004 (MUST)** : taille maximale 65 536 octets (JSON sérialisé UTF-8) dans les deux sens ; au-delà, message ignoré et violation comptabilisée (3 → fermeture `BRIDGE_MESSAGE_TOO_LARGE`).
- **BRIDGE-005 (MUST)** : débit maximal 50 requêtes/s et rafale 100 par session ; au-delà `BRIDGE_RATE_LIMITED`, puis fermeture après 3 violations en 10 s.
- **BRIDGE-006 (MUST)** : au plus 32 requêtes en attente par session ; la 33e est refusée `BRIDGE_RATE_LIMITED`.
- **BRIDGE-007 (MUST)** : fermeture propre : `close` (notice), fermeture du port, suppression des listeners, démontage de l'iframe ; côté enfant, `window.onunload` ne peut pas être utilisé seul (le port peut être fermé sans unload).
- Aucun message ne transporte de HTML, de fonction, de `Blob`, d'`ArrayBuffer` ou d'objet non JSON. Les seuls types sont string, number borné, boolean, null, array borné, objet borné.

### 6.4 Méthodes v1 et contrats exacts

Notation : `params` / `result` en tableau de champs ; `perm` = permission sous-jacente ; `cap` = capacité à déclarer au manifeste ; `audit` = oui/non.

#### `ui.ready` (enfant → parent, requête)

| Champ | Type | Contrainte |
|---|---|---|
| `params.bridge_version` | string | `"1"` |

`result` : `{session_id, plugin_id, view_id, bridge_version, locale, theme: ThemeSnapshot, capabilities: string[], limits: {max_message_bytes, max_requests_per_second, max_pending_requests}}`.
Erreurs : `BRIDGE_VERSION_UNSUPPORTED`, `BRIDGE_SESSION_CLOSED`.
`cap` : aucune (base). `perm` : aucune. `audit` : non. `timeout` : 10 s (handshake).

#### `ui.resize` (enfant → parent, notice)

`params : {height: integer}` — 120..4000, clampé par le Host, pas minimal 4 px, ≥ 100 ms entre deux prises en compte, 10/s max. Pas de réponse. `cap`/`perm` : aucune. Largeur ignorée (le Host la possède).

#### `theme.get` (enfant → parent, requête)

`params : {}`. `result : ThemeSnapshot` (§7.3) : `{mode: "dark", density: "compact"|"default"|"comfortable", reduced_motion: boolean, contrast: "normal"|"more", tokens: [{name, css_var, value}]}`.
Erreurs : `BRIDGE_TIMEOUT`, `BRIDGE_SESSION_CLOSED`.
`cap` : aucune (lecture seule du thème, nécessaire à PLUGIN-API-004). `perm` : aucune. `audit` : non. `timeout` : 2 s.

#### `navigate` (enfant → parent, requête)

`params : {view_id: string, query?: object<string,string> (≤ 8 clés, valeurs ≤ 128)}`.
`result : {navigated: true}`.
`view_id` doit être une vue **enregistrée du même plugin**, au format `<plugin-id>.<view-id>` ; une route `/plugins/<id>/...` peut être acceptée en alias si elle correspond exactement à une vue enregistrée (résolution stricte, pas de pattern libre).
`perm` : permission de navigation de la vue cible (CUI-317), évaluée sans cache pour `user`. `cap` : `navigate`. `audit` : oui si refus seulement (navigation normale = log). `timeout` : 5 s.
Erreurs : `PERMISSION_DENIED`, `NOT_FOUND` (vue inconnue ou autre plugin), `BRIDGE_INVALID_PARAMS`, `BRIDGE_METHOD_NOT_DECLARED`, `BRIDGE_TIMEOUT`.

#### `notify.toast` (requête)

`params : {level: "info"|"success"|"warning"|"error", message: string (1..512), duration_ms?: integer (2000..15000)}`.
`result : {shown: true}`.
`perm` : aucune au-delà de la déclaration ; le NotificationCenter applique ses quotas et son anti-spam. `cap` : `notify`. `audit` : non. `timeout` : 5 s.
Le message est du texte brut rendu par le Host (CUI-1705), source `plugin:<id>` injectée.

#### `notify.push` (requête)

`params : {title: string (1..120), body: string (0..2048), category?: enum du NotificationCenter, level?: "info"|"success"|"warning"|"error"}`.
`result : {notification_id: string}`.
`cap` : `notify`. `perm` : aucune ; `source` est **toujours** `plugin:<id>`, jamais fournie par le plugin (CUI-1301, G7). `audit` : non. `timeout` : 5 s.

#### `dialog.confirm` (requête)

`params : {title: string (1..120), message: string (1..2000), confirm_label: string (1..40), cancel_label?: string (1..40), danger?: boolean}`.
`result : {confirmed: boolean}`.
`cap` : `dialogs`. `perm` : aucune. `audit` : non (sauf si l'action consécutive l'est). `timeout` : aucun timeout automatique (décision humaine) ; la fermeture de session résout `{confirmed:false}` avec `BRIDGE_SESSION_CLOSED` côté enfant. Le dialogue est rendu par le Host (PLUGIN-API-006), jamais par le plugin.

#### `events.subscribe` (requête)

`params : {pattern: string}` avec `pattern` ∈ `^event\.<plugin-id>\.[A-Za-z0-9_-]*\.\*$` ou `^plugin\.<plugin-id>\.[A-Za-z0-9_-]*\.\*$` (namespace du plugin uniquement, un seul `*` final, ≤ 128 caractères).
`result : {subscription_id: string}`.
`cap` : `events`. `perm` : abonnement du plugin à son propre espace d'événements (autorisé par défaut, 12 §3) ; les événements d'autrui sont refusés par construction. `audit` : non. `timeout` : 5 s. Maximum 8 abonnements.
Livraison : notice `event` avec `{subscription_id, type, data}` ; `data` filtré (clés `token`, `secret`, `password`, `authorization`, `cookie`, `api_key` → `"[redacted]"`, récursivement), JSON pur, ≤ 16 Kio, tronqué signalé, débit ≤ 64 événements/s par session (au-delà : événements abandonnés + notice `events.dropped {count}`).

#### `events.unsubscribe` (requête)

`params : {subscription_id: string}` → `result : {unsubscribed: true}`. Erreurs : `NOT_FOUND` (abonnement inconnu), `BRIDGE_INVALID_PARAMS`. `cap` : `events`. `timeout` : 5 s.

#### `action.invoke` (requête)

`params : {action: string (1..64), args?: object (≤ 16 clés, JSON borné ≤ 16 Kio)}`.
`result : {status: "ok"|"error", payload?: jsonValue (≤ 64 Kio)}`.
`cap` : `actions`. `perm` : la permission déclarée par l'action enregistrée (15-06), vérifiée sans cache par le Core ; identité plugin injectée comme pour toute action SDK. `audit` : oui. `timeout` : 30 s.
Erreurs : `NOT_FOUND` (action inconnue), `PERMISSION_DENIED`, `PLUGIN_ERROR`, `TIMEOUT`, `BRIDGE_TIMEOUT`, `BRIDGE_METHOD_NOT_DECLARED`.

#### `api.request` (requête)

`params : {method: "GET"|"POST"|"PUT"|"PATCH"|"DELETE", path: string, query?: object<string,string> (≤ 16), body?: jsonValue (≤ 64 Kio), headers?: object (≤ 8, liste blanche: content-type, accept, if-none-match, x-requested-with)}`.
`path` : `/` + segments `[A-Za-z0-9._~/-]{0,512}`, pas de `..`, pas de `//`, pas d'URL absolue, pas de `%` après décodage ; il est résolu sous `/api/plugins/<plugin-id>/<api-name>/v<major>/` par l'ApiGateway. Jamais `/api/core/...`, jamais un autre plugin.
`result : {status: integer, headers: {content-type: string}, body: jsonValue | null, truncated: boolean}` (body ≤ 256 Kio ; non JSON → `body:null`, `truncated:true`, `content-type` conservé).
`cap` : `api`. `perm` : autorisation de la route par l'ApiGateway pour le principal `user` (même pipeline que l'appel direct du Host ; l'iframe ne gagne rien que le Host n'ait déjà). `audit` : oui (principal `user`, objet route, `via=ui-bridge`, `plugin_id`, `view_id`, `session_id`, décision, latence). `timeout` : 30 s.
Erreurs : `NOT_FOUND` (route inexistante ou autre plugin), `PERMISSION_DENIED`, `VALIDATION_FAILED`, `PLUGIN_ERROR`, `TIMEOUT`, `BRIDGE_TIMEOUT`, `BRIDGE_METHOD_NOT_DECLARED`.
Interdits : streaming, WebSocket, upload binaire, redirection automatique (les 3xx sont rendus tels quels avec un `Location` **réécrit en chemin interne** ou refusés), en-têtes `Host`, `Cookie`, `Authorization`, `Origin`, `Referer` (ignorés s'ils sont fournis).

#### `config.get` (requête)

`params : {keys?: string[] (≤ 32, chemins pointés ≤ 8 segments)}`.
`result : {config: object (≤ 64 Kio), revision: string (sha256 hex 64)}` ; les valeurs sensibles sont masquées `"***"` (schéma `writeOnly`/`format=password` et clés `password|secret|token|api_key|private_key`, insensible à la casse, récursivement).
`cap` : `config.read`. `perm` : lecture de sa propre configuration (`ctx.config`, autorisée par défaut). `audit` : non (lecture). `timeout` : 5 s.

#### `config.save` (requête)

`params : {patch: object (≤ 32 Kio, ≤ 32 clés), if_revision: string (64 hex)}`.
`result : {saved: true, revision: string, config: object (redacted)}`.
Validation par le schéma du manifeste (CFG-001), écriture atomique (fichier temporaire + `fsync` + `rename`), revalidation à chaud (CFG-002), événement `plugin.<id>.config.changed`. Si `if_revision` ne correspond pas à la révision courante : erreur `VALIDATION_FAILED` `details.reason="conflict"` (le Host peut la mapper en 409). Taille du fichier résultant ≤ 1 Mio.
`cap` : `config.write`. `perm` : grant `config:write:<plugin-id>` accordé au principal `plugin:<id>` **par décision humaine** (jamais par le plugin, PERM-002) ; refus par défaut. `audit` : oui. `timeout` : 10 s.
Erreurs : `PERMISSION_DENIED`, `VALIDATION_FAILED`, `CAPABILITY_UNAVAILABLE` (si 15-10 n'est pas implémenté), `BRIDGE_TIMEOUT`, `BRIDGE_METHOD_NOT_DECLARED`.
Dépendance : 15-10 (et IPC si le plugin est en subprocess).

#### `clipboard.write` (requête)

`params : {text: string (1..4096)}`.
`result : {written: boolean}`.
`cap` : `clipboard`. `perm` : aucune ; la Permissions Policy de l'iframe refuse l'écriture directe, le Host écrit pour elle. `audit` : non. `timeout` : 2 s.
Si le navigateur exige une activation utilisateur dans le contexte du Host et qu'elle manque : `PERMISSION_DENIED` `details.reason="user-activation-required"` ; le plugin peut d'abord ouvrir `dialog.confirm` (dont le clic fournit l'activation) puis réessayer. Le texte n'est jamais loggé.

### 6.5 Déclaration des capacités et mapping des permissions

| Capacité du manifeste | Méthodes couvertes | Permission / service sous-jacent | Qui vérifie |
|---|---|---|---|
| (base) | `ui.ready`, `ui.resize`, `theme.get` | Thème en lecture seule, signaux de protocole | Host |
| `navigate` | `navigate` | Permission de navigation de la vue cible (CUI-317) | Core (`/api/core/permissions/check`) + Host |
| `notify` | `notify.toast`, `notify.push` | NotificationCenter (source injectée `plugin:<id>`) | Core |
| `dialogs` | `dialog.confirm` | Dialogue natif du Host | Host |
| `events` | `events.subscribe`, `events.unsubscribe` | Abonnement à son propre namespace d'événements | Core |
| `actions` | `action.invoke` | Permission de l'action enregistrée (15-06) | Core |
| `api` | `api.request` | Autorisation de la route du plugin par l'ApiGateway (principal `user`) | Core |
| `config.read` | `config.get` | Lecture de sa propre config | Core |
| `config.write` | `config.save` | Grant explicite `config:write:<plugin-id>` (défaut refus) | Core |
| `clipboard` | `clipboard.write` | Presse-papiers, écriture côté Host | Host (et navigateur) |

- **BRIDGE-008 (MUST)** : il n'existe **pas** de second système de permissions. Chaque méthode réutilise le service sous-jacent et sa décision ; le pont ne fait qu'ajouter une enveloppe, des bornes et l'attribution.
- **BRIDGE-009 (MUST)** : le thème est en lecture seule (PLUGIN-API-002/004) : `theme.get` ne renvoie que des valeurs ; aucune méthode n'accepte un token, une densité ou un mode à modifier.
- **Capacités découvertes ≠ accordées** : `ui.ready` renvoie la liste des capacités **déclarées et actives** ; chaque appel est revalidé (ARCH-004), une révocation est effective au prochain appel.

### 6.6 Limites, quotas et timeouts

| Paramètre | Valeur |
|---|---|
| Taille maximale d'un message (chaque sens) | 65 536 octets |
| Requêtes en attente par session | 32 |
| Débit de requêtes | 50/s, rafale 100 |
| Violations avant fermeture | 3 en 10 s |
| Handshake | 10 s |
| `ui.resize` | 10/s, pas 4 px, hauteur 120..4000 |
| Abonnements d'événements | 8 par session |
| Débit d'événements | 64/s par session |
| Payload d'événement | 16 Kio |
| `action.invoke` | 30 s |
| `api.request` | 30 s |
| `config.save` | 10 s |
| autres méthodes | 5 s (2 s pour `theme.get`, 2 s pour `clipboard.write`) |
| `dialog.confirm` | pas de timeout automatique |
| Sessions web | 4/vue, 16/plugin, 64/Core ; TTL 15 min, max absolu 8 h, inactivité 30 min |

Les valeurs sont des défauts de v1, configurables dans une section `[plugin_ui]` du fichier de configuration du Core **à la baisse** seulement par le Host ? Non : elles sont fixées par la spécification, ajustables par configuration Core avec validation de bornes (décision d'implémentation 15-03/15-04). Les valeurs ci-dessus sont le contrat par défaut.

### 6.7 Erreurs canoniques

| Code | Sens | Retryable | Origine |
|---|---|---|---|
| `BRIDGE_VERSION_UNSUPPORTED` | Version majeure du pont non supportée par le Host | non | Host |
| `BRIDGE_NOT_READY` | Appel avant la fin du handshake (file bornée épuisée ou 5 s) | oui | Runtime |
| `BRIDGE_METHOD_UNKNOWN` | Méthode absente du contrat v1 | non | Host |
| `BRIDGE_METHOD_NOT_DECLARED` | Méthode connue mais absente de `web.bridge` du manifeste | non | Host |
| `BRIDGE_INVALID_PARAMS` | Schéma de `params` invalide | non | Host |
| `BRIDGE_MESSAGE_TOO_LARGE` | Message > 64 Kio | non | Host (violation) |
| `BRIDGE_RATE_LIMITED` | Débit ou requêtes en attente dépassés | oui (après backoff) | Host |
| `BRIDGE_TIMEOUT` | Pas de réponse au timeout de la méthode | oui | Runtime / Host |
| `BRIDGE_SESSION_CLOSED` | Session révoquée, expirée, iframe démontée, plugin arrêté | non | Host |
| `BRIDGE_PROTOCOL_VIOLATION` | Enveloppe invalide, id dupliqué, message hors séquence | non | Host |
| `PERMISSION_DENIED` | Permission sous-jacente absente ou révoquée | non | Core |
| `CAPABILITY_UNAVAILABLE` | Service pas encore implémenté / plugin en pause | oui plus tard | Core |
| `NOT_FOUND` | Vue, action, abonnement, route inconnus | non | Core / Host |
| `VALIDATION_FAILED` | Config invalide, conflit de révision, paramètres refusés par le service | non | Core |
| `PLUGIN_ERROR` | Exception du handler du plugin (sans stack ni chemin) | oui | Core |
| `TIMEOUT` | Timeout du service sous-jacent | oui | Core |
| `RATE_LIMITED` | Quota du service sous-jacent | oui | Core |
| `INTERNAL` | Erreur Core inattendue (sans détail sensible) | non | Core |

Format : `{code, message (court, non sensible, localisable à terme), retryable, details?}`. Jamais de stack trace, de chemin système, de jeton, de ticket ou de contenu de configuration (API-ERR-002).

### 6.8 Surface JS exposée au plugin (`window.orbit`)

```ts
interface OrbitBridge {
  readonly version: "1";
  readonly ready: Promise<ReadyInfo>;
  theme: { get(): Promise<ThemeSnapshot>; onChange(fn: (t: ThemeSnapshot) => void): () => void };
  navigate(viewId: string, query?: Record<string, string>): Promise<{ navigated: true }>;
  notify: {
    toast(opts: { level: "info"|"success"|"warning"|"error"; message: string; duration_ms?: number }): Promise<{ shown: true }>;
    push(opts: { title: string; body: string; category?: string; level?: string }): Promise<{ notification_id: string }>;
  };
  dialog: { confirm(opts: { title: string; message: string; confirm_label: string; cancel_label?: string; danger?: boolean }): Promise<{ confirmed: boolean }> };
  events: {
    subscribe(pattern: string, fn: (e: { subscription_id: string; type: string; data: unknown }) => void): Promise<{ subscription_id: string }>;
    unsubscribe(id: string): Promise<{ unsubscribed: true }>;
  };
  actions: { invoke(name: string, args?: Record<string, unknown>): Promise<{ status: "ok"|"error"; payload?: unknown }> };
  api: { request(opts: { method: string; path: string; query?: Record<string,string>; body?: unknown; headers?: Record<string,string> }): Promise<{ status: number; headers: Record<string,string>; body: unknown; truncated: boolean }> };
  config: { get(keys?: string[]): Promise<{ config: Record<string, unknown>; revision: string }>;
            save(patch: Record<string, unknown>, ifRevision: string): Promise<{ saved: true; revision: string; config: Record<string, unknown> }> };
  clipboard: { write(text: string): Promise<{ written: boolean }> };
  resize(height: number): void;
}
```

- Le runtime ajoute `window.orbit` **avant** d'émettre `ui.ready` ; il ne remplace aucune globale existante (si `window.orbit` existe déjà, le runtime échoue et signale `BRIDGE_PROTOCOL_VIOLATION` au parent).
- Toutes les méthodes asynchrones retournent des `Promise` qui rejettent avec `OrbitBridgeError {code, message, details?}`.
- Les appels avant `ready` sont mis en file (≤ 32, 5 s max) puis rejetés `BRIDGE_NOT_READY`.
- `theme.onChange` et les abonnements d'événements sont des callbacks locaux à l'iframe ; leur désabonnement est retourné.
- `resize` est une notification sans réponse ; le runtime peut l'appeler automatiquement sur `ResizeObserver` (throttlé).
- Le runtime ne fournit **aucune** API de navigation de premier niveau, de stockage, de fetch direct, d'ouverture de fenêtre, de presse-papiers direct, de notification navigateur (`Notification`), de géolocalisation ou de fichier.

### 6.9 Cycle de vie d'une session de pont

| Étape | Parent | Enfant |
|---|---|---|
| Montage | Crée la session (ticket), le nonce, l'iframe | Charge `bridge.js` |
| Handshake | Valide source/nonce, transfère le port | Reçoit le port, envoie `ui.ready` |
| Prêt | Répond avec thème, capacités, limites | Résout `orbit.ready`, file les appels |
| Actif | Traite les requêtes, applique timeouts/quotas, notifie les événements de thème | Appelle, reçoit, rend |
| Thème changé | Notice `theme.changed` | Met à jour les variables et notifie `onChange` |
| Vue quittée | Notice `close`, ferme le port, `DELETE` session, démonte l'iframe | Rejette les appels en attente `BRIDGE_SESSION_CLOSED` |
| Plugin arrêté | Révoque les sessions, démonte, écran CUI-1505 | Port fermé |
| Violation | Ferme le port, démonte, erreur locale, audit | Rejette tout |
| Expiration | 404 assets, ferme le pont | Idem |

### 6.10 Négociation de version

- Le manifeste déclare `web.bridge_version` (majeure requise). Le Host connaît les majeures qu'il implémente (v1 : `"1"`).
- Si la vue requiert une majeure inconnue : vue refusée au chargement (`InstalledInvalid`, cause lisible, PLUGIN-API-003) ou Error Boundary si la vue a été enregistrée avant une mise à jour du Host ; jamais de rendu dégradé silencieux.
- Dans une majeure, les ajouts de méthodes sont **négociés** par la liste `capabilities` de `ui.ready` et la liste des méthodes connues du runtime ; un plugin qui appelle une méthode absente reçoit `BRIDGE_METHOD_UNKNOWN` et doit se dégrader explicitement.

### 6.11 Ce que le pont ne fait jamais

- Transporter du code, du HTML exécutable, une URL `javascript:`, un sélecteur ou une expression.
- Exposer le jeton loopback, un cookie, le DOM du Host, son routeur, son état, ses WebSocket.
- Donner accès à un autre plugin (routes, événements, config, assets, actions).
- Contourner une permission : chaque méthode retombe sur le service et sa décision.
- Rendre une modale, un toast ou une notification depuis l'iframe : c'est le Host qui rend.
- Promettre un timeout sur un dialogue humain, ou masquer un timeout : les timeouts sont documentés et renvoyés.

---

## 7. Thème (§7)

### 7.1 Sources de vérité

Le thème vient du Host (tokens sémantiques du design system, mode Dark Hybrid par défaut, UI-DEC-V09), de la densité (préférence UI LAYOUT-014) et des préférences système/navigateur (mouvement réduit, contraste). Le plugin ne possède jamais ces valeurs (PLUGIN-API-002).

### 7.2 Artefacts servis

1. `__orbit__/theme.css` : `:root { --orbit-...: <valeur>; }` pour tous les tokens sémantiques exposés, plus `color-scheme: dark`, la famille typographique et les `@font-face` vers `__orbit__/fonts.css`.
2. `__orbit__/fonts.css` : polices du design system servies par le Core sous des alias stables (les noms de fichiers hashés du build UI ne sont pas exposés au plugin).
3. `theme.get` : même information en JSON, pour les usages JS (canvas de graphique, calculs de couleur).
4. `theme.changed` : notice de mise à jour à chaud.

### 7.3 Contrat `ThemeSnapshot`

```jsonc
{
  "mode": "dark",
  "density": "default",
  "reduced_motion": false,
  "contrast": "normal",
  "tokens": [
    { "name": "surface.primary", "css_var": "--orbit-surface-primary", "value": "#141414" }
  ]
}
```

- Seuls les tokens **sémantiques** sont exposés (jamais les primitives, component-api §2 « tokens »), au plus 256 entrées, chaque `value` ≤ 128 caractères, `name` et `css_var` conformes au pipeline TOKEN-003.
- **BRIDGE-010 (MUST)** : aucun champ du snapshot n'est modifiable par le plugin ; le runtime applique les valeurs au `:root` de l'iframe. Si le plugin les écrase, il ne modifie que son propre document (confinement) mais viole le contrat (PLUGIN-ISO-002), constaté en revue, non puni techniquement : limite honnête.
- **PLUGIN-API-004 (MUST)** : le plugin consomme `var(--orbit-...)` au rendu, jamais une valeur figée à la compilation ; un changement de thème/densité est propagé sans rechargement (notice + réapplication).

### 7.4 Mise à jour à chaud

Le Host observe les changements (préférences, densité, `prefers-reduced-motion`, contraste) et envoie `theme.changed`. Le runtime :

1. met à jour `document.documentElement.dataset.theme`, `.dataset.density`, `.dataset.reducedMotion`, `.dataset.contrast` ;
2. remplace le contenu d'un `<style id="orbit-theme-values">` (déclarations `--orbit-*`) ;
3. notifie les abonnés `theme.onChange`.

Aucune iframe n'est rechargée, aucun état perdu. Si la notice n'est pas acquittée (port fermé), le Host cesse d'envoyer et marque la session comme déconnectée.

### 7.5 Lecture seule et risque résiduel

PLUGIN-ISO-002 interdit au plugin de redéfinir `--orbit-*`. Dans l'iframe, cette mutation est techniquement possible (c'est le document du plugin) mais **confinée** : elle ne peut pas atteindre le Host, car l'origine est opaque. La règle reste un MUST de contrat, vérifiée en revue de code et par le test CSS de 15-11 (scan des `--orbit-*` en écriture dans les assets), pas par une garantie d'exécution.

---

## 8. Accessibilité (§8)

### 8.1 Répartition des responsabilités

| Responsabilité | Host | Plugin | Vérification |
|---|---|---|---|
| Nom accessible de l'iframe | `title` = libellé localisé de la vue (A11Y-009) | Fournit un libellé utile au manifeste | Test DOM 15-04 |
| Structure de page | h1 de la vue, breadcrumb, landmark `main` autour de l'iframe | Structure interne cohérente (h2+ recommandés, landmarks internes) | Revue + axe dans la frame |
| Focus | Focus entre dans l'iframe par Tab ; restitution au déclencheur au démontage (A11Y-006) | Ordre de tabulation logique, focus visible, pas de piège | Test clavier 15-11 |
| Clavier | Aucune interception globale ; Escape du Host ne dépend pas de l'iframe | Escape en cascade interne, activation Enter/Space | Test clavier |
| Mouvement réduit | Transmet `reduced_motion` (bridge) et applique ANIM-002 à son cadre | Respecte `prefers-reduced-motion` et le flag du pont (CUI-1810, A11Y-014) | Test CSS/JS |
| Contraste | Fournit les tokens AA (table §2.11) | Utilise les tokens, ne fabrique pas de paires non vérifiées | Scan de couleurs en revue |
| Annonces asynchrones | Annonce l'ouverture/fermeture de vue | `aria-live` internes à bon escient (A11Y-010) | Revue |
| Responsive | Impose la largeur, la hauteur est bornée | Contenu à 1024 px minimum, pas de scroll horizontal inutile (V-21) | Test 3 régimes |
| Erreurs | Error Boundary du Host | États d'interface internes (V-11) | Revue |

- **A11Y-WEB-001 (MUST)** : l'iframe a toujours un `title` non vide et unique dans la page ; le conteneur est identifié par le titre de vue.
- **A11Y-WEB-002 (MUST)** : la conformité WCAG 2.2 AA du **contenu** de l'iframe est la responsabilité du plugin, documentée et vérifiable (déclaration au manifeste optionnelle `web.a11y: {wcag: "2.2-AA", reviewed: true}`, sans valeur de garantie) ; le Host garantit le cadre, le nom, le thème et la restitution du focus.
- **A11Y-WEB-003 (MUST)** : le plugin ne crée aucun piège de focus (sauf modale interne correctement gérée avec Escape et restitution) ; il ne capture pas Tab de manière cyclique sans échappatoire.
- **A11Y-WEB-004 (MUST)** : `prefers-reduced-motion` est respecté nativement dans l'iframe **et** le flag du pont prime s'il est plus restrictif (préférence Host).

### 8.2 Focus et clavier en détail

1. Tab depuis le Host entre dans l'iframe (premier élément focusable interne).
2. Shift+Tab ressort de l'iframe vers l'élément précédent du Host (comportement natif du navigateur).
3. Le Host n'impose pas de `focus trap` autour de l'iframe (ce serait contraire à A11Y-006 pour une zone de contenu non modale).
4. Les dialogues du Host (`dialog.confirm`) sont hors iframe, capturent le focus, et le restituent à l'iframe à la fermeture (`iframe.contentWindow.focus()`).
5. Escape dans l'iframe ne ferme pas les superpositions du Host (les événements clavier ne traversent pas l'origine) ; le Host ne place jamais de superposition ouverte au-dessus de l'iframe sans que l'utilisateur l'ait ouverte depuis le Host. Limite documentée : un plugin ne peut pas « Escape » une modale du Host ; il doit utiliser le bouton Annuler du dialogue.
6. Le breadcrumb et la navigation restent accessibles au clavier à tout moment.

### 8.3 Vérifiabilité WCAG 2.2 AA

| Méthode | Outil | Portée |
|---|---|---|
| Scan automatisé de l'iframe | axe-core injecté dans le frame par Playwright (15-11, E2E réel avec ticket) | Violations structurelles (labels, rôles, contrastes mesurables, landmarks) |
| Test clavier manuel | Checklist A11Y-004..008 | Tab, Shift+Tab, Enter/Space, Escape, focus visible |
| Lecteur d'écran | NVDA/Orca/VoiceOver sur la vue de référence | Nom de l'iframe, ordre, annonces |
| Mouvement réduit | Émulation `prefers-reduced-motion` + flag du pont | Aucune animation porteuse d'information |
| Zoom 200 % / 400 % | Navigateur | Pas de perte de contenu (WCAG 1.4.10 esprit, régime compact) |
| Contraste | Table de tokens + scan des couleurs littérales dans les assets | A11Y-001/002 |

Le scan axe **ne peut pas** garantir la conformité complète ; il détecte une partie des violations. Le rapport de validation de 15-11 doit lister les limites.

### 8.4 Limites connues

- Le Host ne peut pas inspecter l'arbre interne de l'iframe en origine opaque (pas d'axe sans injection par le biais du test).
- Un plugin peut livrer un contenu inaccessible sans que le Host puisse le corriger ; la revue de plugin (V-32..V-37) et le test axe de la vue de référence sont les garde-fous.
- Le focus entre iframe et Host dépend du navigateur et de son support du sandbox ; testé sur les navigateurs cibles de 13-01.

---

## 9. Versionnage et cycle de vie (§5.5)

### 9.1 Familles de versions

| Famille | Chaîne | Propriétaire | Rôle en mode web |
|---|---|---|---|
| `orbit.ui` (contrat SDK/design) | SemVer `1.x.y` | Core/SDK | Contrat de `ctx.ui`, du thème et des services du Host ; la vue web étend ce contrat |
| `orbit.view/N` | majeure dans la chaîne (`/1`) | Core + plugin | Inchangé ; ne concerne pas les vues web |
| `orbit.ui.bridge/1` | majeure dans la chaîne | Core Host + runtime | Protocole du pont ; ajouts négociés, rupture = `/2` |
| `apiVersion` du manifeste | entier | Core | Ajout de `renderer`/`web` optionnels en v1 (rétrocompatible) |
| Version du plugin | SemVer | Plugin | Ses assets évoluent avec lui |

### 9.2 Règles MAJOR/MINOR et justification

- **`orbit.ui` : MINOR** (`COMPAT-WEB-001`). Ajout d'un mode de rendu et de méthodes de pont : un plugin déclaratif existant n'est pas affecté, aucun retrait, aucun changement de sémantique de `ctx.ui` existant. La valeur exacte (ex. 1.2.0) est fixée en 15-02 selon l'état courant.
- **`orbit.ui.bridge` : nouvelle majeure 1** (`COMPAT-WEB-002`). Toute modification cassante (retrait de méthode, changement de sémantique, d'enveloppe ou d'erreur) exige `/2` ; un ajout de méthode reste `/1` et est négocié.
- **`orbit.view/N` : inchangé**. Le mode web ne passe pas par un descriptif ; `orbit.view/2` (15-08) est une évolution du mode déclaratif, indépendante.
- **Manifeste : `apiVersion: 1` inchangé**. Champs `web.*` optionnels et fermés, lus par le Core v1 ; un ancien Core refuserait un champ inconnu (`additionalProperties: false`, arch. 05 §4) → le plugin déclare `orbit.min` en conséquence.
- **SDK : MINOR** pour `register_view(renderer=..., web=...)`, `register_action` (15-06) et `publish_view` (15-07) ; `sdk.min` du plugin doit refléter le besoin.
- **COMPAT-002 appliqué** : compatibilité vérifiée au chargement (manifeste, `sdk.min`, `web.bridge_version`), jamais à l'exécution ; un plugin compatible au chargement le reste jusqu'au redémarrage.

### 9.3 Vérifications de compatibilité

| Moment | Vérification | Refus |
|---|---|---|
| Installation | Schéma manifeste, `renderer` connu, `web.*` cohérent, quotas, symlinks | `InstalledInvalid` cause « UI web invalid » |
| Chargement | `orbit.min/max`, `sdk.min`, `web.bridge_version` supportée | Plugin non chargé, cause lisible (PLUGIN-API-003) |
| Initialize | `register_view` concorde avec le manifeste (WEB-003) | Échec d'Initialize |
| Navigation | Permission CUI-317, plugin actif | Masquée / Not authorized / CUI-1505 |
| Appel du pont | Capacité déclarée, schéma, permission sous-jacente | Erreur canonique, jamais un repli silencieux |

### 9.4 Cycle de vie d'une session web et événements Core

| Événement | Déclencheur | Effet |
|---|---|---|
| Ouverture | Navigation vers une vue web autorisée | `POST …/web-session` 201 ; événement `plugin.<id>.ui.web_session.opened` (payload : `session_id`, `view_id`, `expires_at`) |
| Renouvellement | Host toutes les 5 min tant que la vue est visible | `POST …/renew` ; pas d'événement (bruit) |
| Fermeture | Départ de la vue (`DELETE`) | 204 ; `plugin.<id>.ui.web_session.closed` `reason=navigated-away` |
| Révocation | Stop/désactivation/désinstallation/redémarrage du plugin | `closed` `reason=plugin-stopped` ; iframe démontée, CUI-1505 |
| Expiration | TTL/inactivité/plafond | `closed` `reason=expired` |
| Violation | 3 violations de protocole | `closed` `reason=protocol-violation` |
| Arrêt du Core | Shutdown | Toutes les sessions perdues (mémoire) ; aucun état persisté |
| Redémarrage du plugin pendant la session | Stop puis start | Session révoquée au Stop ; à la réactivation, la vue propose « Recharger » (nouvelle session) ou l'écran CUI-1505 |

Les événements sont émis sur l'EventBus avec la source du plugin ; ils ne contiennent ni ticket, ni contenu, ni thème. Le Host les utilise pour l'état de la vue et l'observabilité.

### 9.5 Comportement si le plugin redémarre pendant la session

1. `on_stop` → UiBridge retire les vues → sessions révoquées, ponts fermés, iframe démontée ou bandeau.
2. `on_start` → vues ré-enregistrées.
3. Le Host, s'il est dans la vue, affiche l'état « Le plugin a redémarré » avec Reload (ou CUI-1505 si désactivé) ; aucun état de l'ancienne iframe n'est conservé.
4. Toute action en attente du pont est rejetée `BRIDGE_SESSION_CLOSED`.

### 9.6 Observabilité

| Élément | Champs | Interdits |
|---|---|---|
| Log session | `plugin_id`, `view_id`, `session_id`, `event` (`opened`/`closed`/`expired`/`revoked`), `reason`, `duration_ms` | ticket, nonce, contenu, thème |
| Log assets | `plugin_id`, `view_id`, `session_id`, chemin relatif nettoyé, `status`, `bytes`, `latency_ms`, cause interne de refus | ticket, URL brute, query |
| Log pont | `plugin_id`, `view_id`, `session_id`, `method`, `outcome`, `latency_ms`, `code` | params, payload, texte du presse-papiers, config |
| Audit méthodes sensibles (`api.request`, `config.save`, `action.invoke`) | principal `user`, `object` (route/action/plugin:config), `action`, `result`, `request_id`, `details: {plugin_id, view_id, session_id, method, decision, latency_ms}` | corps, valeurs, ticket |
| Métriques | Compteurs de sessions, refus, violations, octets servis (si un système de métriques existe) | Pas de label à cardinalité libre (view_id borné, plugin_id borné) |

Une entrée d'audit est append-only et distincte des logs (PERM-007). L'iframe n'écrit jamais dans l'audit directement : c'est le Core qui journalise les décisions prises sur les appels du pont.

---

## 10. Évolution déclarative et besoins Garmin (§5.6)

### 10.1 Inventaire de `next_step.md` §3.3 et §3.4

| Besoin Garmin | §-source | État actuel | Réponse de la chaîne |
|---|---|---|---|
| Graphiques de tendance (sommeil, FC, charge, poids) | 3.3 | Aucun nœud `Chart` ; `Metric Card` exclue en v1 | 15-08 (schéma), 15-09 (rendu) + proposition de composant DS (H13) ; alternative web view |
| KPI avec tendance/statut | 3.3 | `Metric Card` existe au catalogue (`cards.md`) mais est exclue du descripteur v1 | 15-08/15-09 |
| Tableaux activités/sommeil/conseils | 3.3 | `Table` OK | Déjà couvert |
| Constats timeline, plan de la semaine | 3.3 | `Timeline` ≤ 12 OK | Déjà couvert ; agrandir si besoin |
| Bouton « Lancer l'analyse » avec état | 3.1 | `invoke` répond `CAPABILITY_UNAVAILABLE` | 15-06 (registre d'actions + dispatch + états) |
| Publication/rafraîchissement de la vue | 3.2 | Pas de méthode SDK | 15-07 (`publish_view`, révisions, reprise) |
| Configuration éditable (prompt, modèle, effort) | 3.4 | `Form Layout` lecture seule, pas de `ctx.config.save` | 15-10 (config), 15-08/15-09 (formulaires éditables) |

### 10.2 Propositions de nœuds déclaratifs

| Nœud | Cas d'usage Garmin | Coût | Alternative web view | Recommandation |
|---|---|---|---|---|
| `Chart` (`line`, `bar`, `sparkline`) | Séries de sommeil, FC de repos, charge, poids ; seuils colorés par état | **M** : schéma (série ≤ 200 points, ≤ 6 séries, unité, axe, seuils), composant DS inexistant à créer, rendu SVG accessible (table alternative texte obligatoire), tests de contraste et de clavier | Oui : le plugin web peut dessiner son graphique (Canvas/SVG) avec ses propres couleurs métier déclarées | **Oui en v2** : c'est le manque visuel principal ; garder le repli texte en attendant |
| `Metric Card` (rendue) | Sommeil, HRV, charge, FTP, poids avec delta et sparkline | **S** : composant existant au catalogue ; mapping du nœud + variante | Oui, mais coût inutile pour un composant existant | **Oui en v2** : meilleur rapport coût/valeur |
| `Tabs` | Regrouper dashboard / historique / config dans une vue, ou sections de la vue | **S** : composant de navigation existant (`navigation.md`), variants à mapper ; attention a11y (rôles, flèches) | Oui (onglets HTML dans l'iframe) | **Oui**, après Chart/Metric |
| `Columns` | Disposer KPI et graphiques sur 2 colonnes | **S** : primitive de layout (grille responsive bornée 1..4 colonnes) | Oui (CSS grid) | **Oui** |
| `Input`, `Select`, `Toggle`, `Textarea` (formulaires éditables) | Édition du prompt, du modèle, de l'effort | **L** : dépend du dispatch d'action, de la validation, du schéma, du `config.save`, de l'UX (dirty state, confirmation, erreurs par champ) | Oui : formulaire HTML natif dans l'iframe + `config.save` du pont | **Oui si 15-10 aboutit** ; sinon web view |
| `Markdown` borné | Conseils formatés, plan de la semaine | **M** : sous-ensemble strict (titres, listes, gras/italique, code inline, tableaux ?), aucun HTML, liens internes seulement validés, rendu texte échappé | Oui (le plugin rend son Markdown) | **Oui, optionnel** ; le web view couvre le besoin riche |

Détails de contrat proposés (à raffiner en 15-08) :

- `Chart` : `{id, type:"Chart", variant:"line"|"bar"|"sparkline", series:[{label: localizedText, unit?: string, points: valueSource[] | binding, state?: stateEnum}], x_labels?: textSource[], threshold?: number, a11y: {name_key, description_key, table_fallback: boolean}}` ; max 6 séries, 200 points par série, 2000 points au total ; le rendu doit fournir une alternative tabulaire (A11Y-003 : jamais la couleur seule).
- `Metric Card` : `{id, type:"Metric Card", label, value: valueSource, unit?, delta?: {value, direction:"up"|"down"|"flat"}, sparkline?: valueSource[], status?: stateEnum}`.
- `Tabs` : `{id, type:"Tabs", items:[{id, label, children: node[]}]}` 2..8 onglets, un seul actif, ARIA `tablist/tab/tabpanel`.
- `Columns` : `{id, type:"Columns", columns: 1..4, children: node[]}`.
- Formulaire éditable : `{id, type:"Form Layout", variant, editable: true, fields:[{key, label, control, value, required?, help?, error_key?}], submit: {action: identifier, confirm?: confirm}}` ; la soumission envoie les valeurs au handler de vue (15-06) ; aucune écriture directe à la config depuis le descriptif (c'est le handler qui décide).
- `Markdown` : `{id, type:"Markdown", text: textSource}` avec sous-ensemble documenté, rendu en texte structuré (aucun HTML brut), liens internes seulement (validation type CUI-1317).

### 10.3 Écarts secondaires de `next_step.md` et couverture par la chaîne

| Écart | Prompt de la chaîne | Comment |
|---|---|---|
| 3.1 bouton qui ne déclenche rien | **15-06** | Registre d'actions, `ctx.ui.register_action`, dispatch `/ui/invoke`, permission, timeout, audit, états loading |
| 3.2 publication du descripteur par le plugin | **15-07** | `ctx.ui.publish_view`, révisions Core, payloads bornés, reprise après redémarrage |
| 3.3 graphiques | **15-08 / 15-09** (+ web view 15-02..15-05) | `Chart`, `Metric Card`, `Tabs`, `Columns` |
| 3.4 configuration éditable | **15-10** | `ctx.config.save`, route admin, formulaire généré du schéma, permission |
| 4 : `Card`/`Metric Card` absents | 15-08/15-09 | Idem |
| 4 : aucun point d'extension de composant | 15-02..15-05 (web view) + processus PLUGIN-003 (DS) | Le web view est l'échappatoire documentée ; le DS reste la voie recommandée |
| 4 : inscriptions non restaurées après redémarrage | **15-07** | Reprise des inscriptions publiées |
| 4 : GET incrémente la révision | **15-07** | Découpler lecture et révision |
| 4 : `partial` présenté comme `failed` | **15-08** | Statut canonique `partial`/`unknown` si pertinent |
| 4 : payloads purgés à chaque révision | **15-07** | Durée de vie des payloads précisée |

**Conclusion 10.3** : chaque écart de `next_step.md` est couvert par un prompt nommé, sauf « point d'extension de composant », qui est couvert par le mode web (15-02..15-05) et par le processus d'évolution du design system, pas par un nouveau mécanisme du Core. C'est conforme à ARCH-001/005 : le Core ne gagne pas de hook spécifique.

### 10.4 Matrice de choix pour Garmin

| Vue Garmin | Mode recommandé | Raison |
|---|---|---|
| Tableau de bord (KPI + graphiques + bouton + config) | **Web** à court terme ; **déclaratif enrichi** si Chart/Metric/Tabs et formulaires aboutissent | Le web couvre tout dès maintenant ; le déclaratif reste plus intégré et accessible par construction |
| Historique (table + relance) | **Déclaratif** | `Table` + action 15-06 suffisent |
| Configuration de l'agent | **Web** (formulaire riche) ou déclaratif si 15-10 + formulaire éditable | Dépend du résultat de 15-10 |
| Conseils/constats | **Déclaratif** | `Text`, `Timeline`, `Markdown` borné |
| Graphiques détaillés interactifs (zoom, tooltip riche) | **Web** | Au-delà du catalogue v1/v2 |

### 10.5 Recommandation pour le besoin « écran web ou autre »

Le mode web est la réponse générique : il permet au plugin Garmin (et à tout plugin) de livrer son écran complet sans faire grossir indéfiniment le catalogue du design system. Le mode déclaratif reste le défaut pour les vues simples et le chemin d'accessibilité par construction. La chaîne peut livrer d'abord le mode web (15-02..15-05) pour débloquer le plugin, puis enrichir le déclaratif (15-06..15-10) sans casser l'existant.

---

## 11. Propositions de correction documentaire (§5.7)

### 11.1 Section H

La section **H. Phase 15 (2026-12-18)** est ajoutée à `prompts/reports/documentation-corrections.md`, statut **PROPOSÉES non appliquées**, avec 17 entrées (H1..H17). Chaque entrée indique le fichier/localisation, le constat, la proposition et la nature. Résumé :

| # | Domaine |
|---|---|
| H1 | DEC-T10 (journal des décisions, technology/10 §1) |
| H2 | TQ-09 (technology/11) |
| H3 | technology/04 §4 (frontend, « sans iframe ») |
| H4 | technology/09 §4 + DEC-T15 (CSP des fichiers statiques) |
| H5 | ui/15-plugin-ui-integration §1/§2/§6 |
| H6 | design-system/plugins/integration.md §4 |
| H7 | design-system/plugins/isolation.md §1 |
| H8 | architecture/05 §2/§3 (manifeste `ui`) |
| H9 | architecture/07 §3.10 (`ctx.ui`) |
| H10 | architecture/10 §4/§8 (routes d'assets et ticket) |
| H11 | architecture/15 §2.3 (`ctx.config.save`) |
| H12 | architecture/17 (modèle sandbox iframe) |
| H13 | ui/14-settings §3/§5/§7 (config plugin) |
| H14 | design-system/components (Chart manquant ; Metric Card existante mais exclue) |
| H15 | ui/17-security-and-permissions §5 (contenu web) |
| H16 | ui/18-responsive-and-accessibility (iframe a11y) |
| H17 | design-system/plugins/component-api.md + validation checklist (pont/iframe) |

### 11.2 Proposition DEC-J08 (à enregistrer par l'orchestrateur après validation)

Texte exact à insérer dans la section 2 de `prompts/reports/decisions-journal.md` :

| ID | Décision | Statut | Justification | Impact sur la feuille de route |
|---|---|---|---|---|
| DEC-J08 | **Mode web des vues de plugins (2026-12-18)** : le rendu déclaratif (`orbit.view/N`) reste le défaut ; une vue peut être déclarée `renderer: web` au manifeste, avec assets statiques possédés par le plugin servis par le Core, montée dans une **iframe sandboxée à origine opaque** (`allow-scripts` seul, sans `allow-same-origin`, sans navigation de premier niveau, sans popups/modales/téléchargements), et reliée au Host par le pont `orbit.ui.bridge/1` (`postMessage` + `MessageChannel`, validation de `event.source`, refus par défaut, permissions des services sous-jacents réutilisées). Le Host n'exécute jamais le code du plugin dans son contexte. L'accès aux assets est authentifié par un **ticket de session** court, opaque, lié à `(plugin_id, view_id)`, révocable, qui n'ouvre que la lecture des assets. DEC-T10 est précisée, pas annulée. | VALIDATED (commanditaire, 2026-12-18) | Besoin réel d'écrans riches (graphiques, formulaires, pages métier) au-delà du catalogue fermé ; l'isolation par origine opaque empêche l'accès au DOM, au stockage et au jeton du Host ; le mode déclaratif reste le défaut et n'est pas modifié. | 15-02..15-05 implémentent le mode web ; 15-06..15-10 enrichissent le déclaratif ; 15-11 valide les deux modes. La spécification est `prompts/reports/15-01-plugin-web-ui-spec.md`. |

### 11.3 Ce que la validation humaine doit trancher

1. La formulation exacte de DEC-T10 après précision (H1) et de TQ-09 (H2).
2. L'ajout du mode web au manifeste v1 (H8) plutôt qu'un `apiVersion: 2`.
3. La place du composant `Chart` dans le catalogue DS (H14) et son schéma v2 (15-08).
4. L'application de la CSP `frame-ancestors` aux origines Tauri (H4) et la configuration des origines autorisées.
5. La politique `config:write` (grant explicite) (H11, H13).
6. L'enregistrement de DEC-J08 (§11.2).

---

## 12. Auto-vérification (§8 du prompt)

### 12.1 Complétude 5.1 → 5.7

| Tâche du prompt | Traitée | Section |
|---|---|---|
| 5.1 (1) deux modes par vue, explicite, vérifié | ✅ | §3.1, §3.2 |
| 5.1 (2) ce que web ne change pas (CUI-1501/1504/1505, CUI-313/317, Error Boundary) | ✅ | §3.5 |
| 5.1 (3) ce que web ajoute (assets, entrée, capacités, cycle de vie) | ✅ | §3.6 |
| 5.2 (4) confinement retenu et justifié (flags sandbox, origine opaque, CSP, stockage, requêtes relatives, aucune capacité héritée) | ✅ | §4.2–§4.4 |
| 5.2 (5) matrice de menace (≥ 9) avec atténuation et risque résiduel | ✅ (14 menaces) | §4.9 |
| 5.2 (6) politique réseau de l'iframe et justification | ✅ | §4.5, §4.6 |
| 5.2 (7) direct vs pont | ✅ | §4.7 |
| 5.3 (8) ticket ≥ 256 bits, route d'émission, liaison, expiration, sessions bornées, révocation | ✅ | §5.2–§5.4 |
| 5.3 (9) routes, résolution de chemin, MIME, en-têtes, quotas, absence de listing, plugin arrêté | ✅ | §5.4–§5.8, §5.10 |
| 5.3 (10) preuve que le ticket n'ouvre pas l'admin + sémantique 404 | ✅ | §5.12, §5.9 |
| 5.4 (11) protocole : version, handshake MessageChannel, source, enveloppe, id, ok/error, erreurs, timeouts, taille, débit, fermeture | ✅ | §6.2, §6.3, §6.6, §6.7 |
| 5.4 (12) méthodes v1 avec contrats, permissions, refus par défaut, pas de second système | ✅ | §6.4, §6.5, §4.10 |
| 5.4 (13) thème (tokens, data-theme/density, hot update, PLUGIN-API-004, pas de mutation) | ✅ | §7 |
| 5.4 (14) accessibilité (title, focus, clavier, pas de piège, responsabilité WCAG vérifiable, reduced motion) | ✅ | §8 |
| 5.5 (15) versions et compatibilité (orbit.ui, orbit.view/N, bridge/1, COMPAT-001..005, PLUGIN-API-003), MAJOR/MINOR justifié | ✅ | §9.1–§9.3 |
| 5.5 (16) cycle de vie d'une session (création, destruction, Stop, révocation, changement de plugin, redémarrage, événements) | ✅ | §5.3, §9.4, §9.5 |
| 5.5 (17) observabilité (logs, audit des méthodes sensibles, métadonnées sans contenu sensible) | ✅ | §9.6 |
| 5.6 (18) recensement du déclaratif pour §3.3/§3.4 + répartition + cas d'usage, coût, alternative | ✅ | §10.1, §10.2 |
| 5.6 (19) écarts §3.1/§3.2/§3.4 couverts par des prompts nommés | ✅ | §10.3 |
| 5.7 (20) section H avec au moins une entrée par domaine listé | ✅ | §11.1 + fichier |
| 5.7 (21) proposition DEC-J08 avec format exact, sans l'écrire | ✅ | §11.2 |

### 12.2 Traçabilité « exigence → contrat » pour 15-02..15-11

| Prompt | Ce qu'il doit implémenter | Contrats du présent rapport | Critères à reprendre |
|---|---|---|---|
| 15-02 Manifeste et SDK d'une vue web | `renderer`, bloc `web`, validation, `register_view`, capacité `orbit.ui` | §3.2, §3.4, §6.5, §9.1–9.3, annexe A | WEB-001..006, BRIDGE-005, COMPAT-WEB-001 |
| 15-03 Ticket et service des assets | Route d'émission, renouvellement, fermeture, service statique, résolution de chemin, MIME, en-têtes, quotas, rédaction des logs, runtime et thème servis | §5 intégral, §7.2 | WEB-SESSION-001..004, WEB-ASSET-001..006 |
| 15-04 Hôte UI sandboxé et pont parent | Iframe et attributs, handshake, port, validation, enveloppe, limites, cycle de vie, thème, erreurs | §4.2, §4.5, §6.1–6.3, §6.6, §6.9, §7 | WEB-SEC-001..010, BRIDGE-001..007 |
| 15-05 Services du pont et permissions | Méthodes, permissions sous-jacentes, notifications, dialogues, événements, API, config, presse-papiers | §6.4, §6.5, §4.10 | BRIDGE-008, BRIDGE-009 |
| 15-06 Registre d'actions de vue | `register_action`, dispatch `invoke`, permission, timeout, audit, IPC | §6.4 (`action.invoke`), §9.6, §10.3 | BRIDGE-008 |
| 15-07 Publication de vue par le SDK | `publish_view`, révisions, payloads, reprise | §3.5, §9.4, §10.3 | WEB-002, COMPAT-002 |
| 15-08 `orbit.view/2` : schéma et validation | Chart, Metric Card, Tabs, Columns, Markdown, formulaires éditables | §10.2 | COMPAT-001, A11Y-WEB-002 |
| 15-09 Rendu UI de `orbit.view/2` | Types, revalidation Host, `DsChart`, `DsTabs`, `DsMarkdown`, mapping | §10.2 | A11Y-003, V-01..V-37 |
| 15-10 Configuration éditable | `ctx.config.save`, routes admin, formulaire, permission | §6.4 (`config.get`/`config.save`), §7.5, §10.2 | BRIDGE-008, CFG-001/002 |
| 15-11 Plugin de référence et validation | Plugin `ui-lab` (v2 + web), E2E, isolation, doc dev, validation | §4.9, §8.3, §12.5 | T1..T14, A11Y-WEB-001..004 |

### 12.3 Revue de cohérence contre `view-descriptor-spec.md`

| Point | `view-descriptor-spec.md` | Présent rapport | Verdict |
|---|---|---|---|
| Identifiant de vue | `<plugin-id>.<view-id>`, 192 max | Identique | Cohérent |
| Enregistrement/navigation | `register_view`, CUI-1501, permission CUI-317 | Identique | Cohérent |
| Contenu | Descriptif JSON fermé, rendu par le Host, Shadow DOM | Mode déclaratif inchangé ; mode web distinct | Cohérent, non contradictoire |
| Isolation | Shadow DOM (DEC-J02), aucune mutation du Host | Déclaratif : Shadow DOM. Web : iframe à origine opaque | Deux mécanismes par mode, justifié par la décision du 2026-12-18 |
| Actions | `invoke` via `/ui/invoke`, `ui_service`, `navigate` | Web : `action.invoke` par le pont → même registre (15-06) ; `navigate` → routeur Host | Cohérent (même modèle, autre transport) |
| Erreurs | Error Boundary CUI-1508, `Error State` | Identique + erreurs de pont canoniques | Cohérent |
| Données | `state` / `payloads` | Web : état interne du plugin ; `payloads` sans objet | Cohérent (le web ne publie pas de descriptif) |
| Révisions | Croissantes par vue | Sans objet pour le web | Cohérent |
| i18n | Clés du catalogue du plugin | Web : catalogue du plugin + `locale` du pont | Cohérent |
| Désactivation | CUI-1505, retrait | Identique | Cohérent |
| Thème | Tokens hérités du Host | Web : tokens injectés par le pont, lecture seule | Cohérent avec PLUGIN-API-004 |

**Aucune contradiction non expliquée** : les deux modes partagent le modèle de navigation, d'actions, d'erreurs et de permissions ; ils diffèrent sur le mécanisme d'isolation, ce qui est précisément l'objet de la décision du 2026-12-18.

### 12.4 Revue de cohérence contre `arch. 17`

| Affirmation du rapport | Garantie réelle ? | Statut honnête |
|---|---|---|
| L'iframe n'a pas accès au DOM, au stockage ni au jeton du Host | Oui, par le sandbox et l'origine opaque (application par le navigateur) | Garantie du modèle navigateur, pas une sandbox OS |
| Le pont ne valide que des données JSON | Oui, par conception et tests | Vérifiable |
| Le ticket n'ouvre que les assets | Oui, par la portée de la route et les tests §5.12 | Vérifiable |
| Le plugin web ne peut pas sortir sur le réseau | Oui par CSP, sauf canaux auxiliaires | Limite documentée |
| Le code du plugin côté Python est contenu | **Non** : in-process, droits de l'utilisateur (DEC-V02) | Rappelé en §4.11 ; aucun surplus de garantie |
| Le plugin ne peut pas spoof l'UI dans son cadre | **Non** | Risque résiduel T3 documenté |
| Le CPU du navigateur est protégé | **Non** | Risque résiduel T6 documenté |
| Une faille du navigateur est couverte | **Non** | §4.11 point 1 |

Le rapport ne revendique aucune protection que 17 ne garantirait pas ; il ajoute une couche navigateur au modèle UI, sans la présenter comme une sandbox du processus Python.

### 12.5 Plan de tests pour l'implémentation (à exécuter en 15-02..15-11)

| Niveau | Cas | Prompt |
|---|---|---|
| Unitaire | %-décodage unique, `..`, `\`, NUL, double encodage, nom réservé, profondeur, extension inconnue, symlink (chaque composant), TOCTOU par descripteur | 15-03 |
| Unitaire | Ticket : génération 256 bits, hash au repos, comparaison constante, liaison plugin/vue, expiration, renouvellement, révocation, plafonds | 15-03 |
| Unitaire | Pont : schémas par méthode, champs inconnus, tailles, ids dupliqués, timeouts, débit, 3 violations, fermeture | 15-04 |
| Unitaire | Manifeste : `renderer` inconnu, `web` sans entry, entry hors assets, symlink, capacité inconnue, doublon, `config.write` sans `config.read` | 15-02 |
| Contrat | Chaque méthode v1 : succès, refus de capacité, permission manquante, params invalides, timeout, service indisponible | 15-05 |
| Sécurité | Les 14 menaces T1..T14 : au moins un test par ligne applicable (DOM parent inaccessible, top navigation bloquée, message forgé ignoré, ticket sur /api/core → 401, etc.) | 15-04/15-05/15-11 |
| Cycle de vie | Stop/désactivation pendant la vue, redémarrage du plugin, expiration, départ de vue, arrêt du Core | 15-03/15-04/15-11 |
| E2E réel | Core + UI réels : navigation, session, bridge, thème, notification, confirm, config, api.request, action invoke, désactivation → CUI-1505 | 15-11 |
| Accessibilité | axe dans l'iframe, clavier, focus return, reduced motion, contraste | 15-11 |
| Non-régression | Plugin déclaratif inchangé (descriptif, Shadow DOM, aucune iframe), test statique « aucun eval/import/innerHTML de contenu plugin dans le Host » | 15-04/15-11 |

### 12.6 Auto-vérification des critères d'acceptation (§9)

| AC | Couvert | Preuve |
|---|---|---|
| AC1 deux modes sans ambiguïté | ✅ | §3.1, §3.5, §3.6 |
| AC2 ≥ 9 menaces avec atténuation et risque résiduel | ✅ | §4.9 (14) |
| AC3 protocole complet | ✅ | §6.2–§6.8 |
| AC4 ticket spécifié | ✅ | §5.2–§5.4, §5.12 |
| AC5 service d'assets (traversée, symlinks, MIME, CSP, cache, quotas, arrêté) | ✅ | §5.5–§5.10 |
| AC6 thème et accessibilité | ✅ | §7, §8 |
| AC7 versions et compatibilité justifiées | ✅ | §9.1–§9.3 |
| AC8 chaque écart de next_step.md couvert par un prompt nommé | ✅ | §10.1–§10.3 |
| AC9 section H avec au moins une entrée par domaine | ✅ | §11.1 et fichier |
| AC10 documentation intacte, aucun code modifié | ✅ | Vérifié : `git status --short documentation/` vide ; aucun fichier de code touché (voir compte rendu) |

---

## 13. Points ouverts et risques

### 13.1 Décisions nécessitant une intervention humaine

1. **Enregistrer DEC-J08** (§11.2) après validation.
2. **Valider/appliquer la section H** (17 propositions) selon DEC-J05.
3. **Arbitrer H8** : `web.*` en `apiVersion: 1` (proposé, rétrocompatible) ou en `apiVersion: 2`.
4. **Arbitrer H14** : créer le composant `Chart` du design system et son schéma `orbit.view/2`, ou couvrir les graphiques par le mode web seulement.
5. **Arbitrer la politique de `config:write`** : grant explicite (proposé) ou autorisation implicite de la vue web de sa propre config.
6. **Arbitrer les origines `frame-ancestors`** pour le desktop Tauri (liste par défaut vs configuration).
7. **Arbitrer `connect-src 'none'`** : conserver (proposé) ou autoriser un `fetch` des assets propres à la vue.

### 13.2 Risques identifiés

| Risque | Gravité | Mitigation |
|---|---|---|
| Le mode web devient le mode par défaut de fait, au détriment de l'intégration DS et de l'accessibilité | Moyenne | Le manifeste exige `renderer: web` explicite ; la revue recommande le déclaratif pour les vues simples ; 15-11 exige axe et la conformité du plugin de référence |
| Ticket fuité via les logs d'accès | Moyenne | Filtre obligatoire §5.11 testé en 15-03 ; TTL et révocation |
| Le pont devient un second système de permissions | Élevée | BRIDGE-008 : réutilisation stricte, revue en 15-05, tests de refus par défaut |
| Le runtime est fourni par le plugin et contourne les garanties | Moyenne | Le runtime est servi par le Core depuis `__orbit__` réservé ; le parent valide tout ; le plugin ne peut pas modifier le fichier servi |
| Une vue web accessible via une URL sans ticket | Élevée | 404 uniforme, pas de service hors ticket, tests §5.12 |
| Complexité excessive pour un projet « raisonnable » (P6) | Moyenne | Le pont v1 est minimal (12 méthodes), pas de framework, pas de dépendance, pas de WebSocket ; le déclaratif reste le défaut |
| Le contenu du plugin en écran quasi plein écran trompe l'utilisateur | Moyenne | Cadre visible, en-tête Host, badge source, pas de plein écran, confirmations Host |
| Accessibilité non vérifiable automatiquement | Moyenne | Déclaration du plugin, axe par Playwright, tests manuels, documentation des limites |
| `Access-Control-Allow-Origin: null` mal compris et généralisé | Moyenne | Limité à la route d'assets, sans credentials, ticket secret ; commentaire et test de non-régression |

### 13.3 Hors périmètre (assumé)

- Un système de composants web partagés entre plugins.
- Un stockage persistant dans l'iframe (volontairement absent).
- Un support des workers, WebAssembly, médias, téléchargements, popups.
- Un rendu natif autre que le web (« ou autre ») : l'enum est prête, le contrat devrait être spécifié séparément.
- La signature des assets de plugin (DEC-V22 couvre le plugin entier ; pas de signature par asset en v1).
- L'audit de sécurité complet de l'implémentation (fait en 11-02 et à refaire en 15-11 pour la nouvelle surface).

---

## 14. Annexes

### Annexe A — Exemple de manifeste complet

```yaml
apiVersion: 1
id: garmin
name: Garmin
version: 0.4.0
description: Analyse sportive et sommeil.
orbit:
  min: "1.0.0"
sdk:
  min: "1.10.0"
entry:
  module: plugin
  factory: create_plugin
ui:
  entry: "orbit://plugins/garmin/"
  navigation:
    - id: garmin.dashboard
      label: Dashboard
      icon: layout-dashboard
      route: /plugins/garmin/dashboard
      permission: plugin.garmin.view
      renderer: web
      web:
        assets: web
        entry: index.html
        bridge: [navigate, notify, dialogs, events, actions, api, config.read, config.write, clipboard]
        bridge_version: "1"
        title: Garmin dashboard
    - id: garmin.history
      label: History
      icon: history
      route: /plugins/garmin/history
      renderer: declarative
  notifications:
    - id: garmin.analysis-done
      targets: ["/plugins/garmin/dashboard"]
config:
  schema: schemas/config.schema.json
  defaults:
    model: "local"
    effort: "medium"
```

### Annexe B — Squelette minimal d'entrée web

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Garmin dashboard</title>
  <link rel="stylesheet" href="./__orbit__/theme.css">
  <script src="./__orbit__/bridge.js"></script>
  <link rel="stylesheet" href="./styles.css">
</head>
<body>
  <main id="app" aria-labelledby="app-title">
    <h2 id="app-title">Dashboard</h2>
    <div id="content"></div>
  </main>
  <script src="./app.js"></script>
</body>
</html>
```

Règles : aucun script inline, aucun `<base>`, aucune URL absolue, aucun code du Host importé, `lang` renseigné, `viewport` standard, structure sémantique, chargement de `bridge.js` avant les scripts applicatifs.

### Annexe C — Exemples de messages

Hello (enfant → parent) :

```json
{ "orbit": "orbit.ui.bridge/1", "kind": "hello", "nonce": "8f2c…" }
```

Accept (parent → enfant, avec transfert de port) :

```json
{ "orbit": "orbit.ui.bridge/1", "kind": "accept", "nonce": "8f2c…" }
```

Requête :

```json
{ "orbit": "orbit.ui.bridge/1", "id": "req_7a1", "method": "theme.get", "params": {} }
```

Réponse :

```json
{ "orbit": "orbit.ui.bridge/1", "id": "req_7a1", "ok": true,
  "result": { "mode": "dark", "density": "default", "reduced_motion": false,
              "contrast": "normal",
              "tokens": [ { "name": "surface.primary", "css_var": "--orbit-surface-primary", "value": "#141414" } ] } }
```

Erreur :

```json
{ "orbit": "orbit.ui.bridge/1", "id": "req_7a2", "ok": false,
  "error": { "code": "PERMISSION_DENIED", "message": "Not permitted.", "retryable": false } }
```

Notice d'événement :

```json
{ "orbit": "orbit.ui.bridge/1", "kind": "notice", "method": "event",
  "params": { "subscription_id": "sub_1", "type": "event.garmin.run.completed", "data": { "run_id": "42" } } }
```

### Annexe D — Récapitulatif des codes d'erreur

Voir §6.7. Codes HTTP : 400 malformé, 401 non authentifié, 403 permission refusée, 404 inconnu/expiré/révoqué (uniforme pour les assets), 409 conflit ou plugin inactif à la création, 422 validation, 429 quota, 500 interne.

### Annexe E — Registre des identifiants locaux

| ID | Règle |
|---|---|
| WEB-001 | Un mode de rendu unique et explicite par vue, vérifié au manifeste. |
| WEB-002 | Exclusivité : vue web sans descriptif, vue déclarative sans session web. |
| WEB-003 | Concordance SDK ↔ manifeste à l'Initialize. |
| WEB-004 | `renderer` inconnu = manifeste invalide, jamais de repli. |
| WEB-005 | Validation complète du bloc `web` (entry, assets, bridge, symlinks, quotas). |
| WEB-006 | Aucune méthode de rendu ajoutée au SDK. |
| WEB-010 | Le Host n'exécute jamais le code du plugin dans son contexte (aucun eval/import/innerHTML). |
| WEB-SEC-001 | Sandbox sans `allow-same-origin`, top-navigation, popups, modals, downloads. |
| WEB-SEC-002 | Aucune capacité du Host héritée par l'iframe. |
| WEB-SEC-003 | CSP explicite par document (origine et chemin du ticket, pas `'self'`). |
| WEB-SEC-004 | Aucune ressource réseau tierce dans l'iframe. |
| WEB-SEC-005 | Handshake validé par `event.source`, canal privé ensuite. |
| WEB-SEC-006 | Limites de taille, de débit et de requêtes en attente. |
| WEB-SEC-007 | Iframe toujours cadrée et étiquetée par le Host. |
| WEB-SEC-008 | Hauteur/largeur contrôlées par le Host. |
| WEB-SEC-009 | Dialogues, toasts et notifications rendus hors iframe par le Host. |
| WEB-SEC-010 | Contenu du plugin rendu comme texte, jamais HTML. |
| WEB-ASSET-001 | Résolution normative du chemin (décodage unique, refus `..`/`\`/NUL, allowlist). |
| WEB-ASSET-002 | Aucun lien symbolique, race TOCTOU fermée par descripteur. |
| WEB-ASSET-003 | MIME par extension, allowlist, `nosniff`, `inline`. |
| WEB-ASSET-004 | `no-store`, aucun listing, aucun index généré. |
| WEB-ASSET-005 | Quotas de taille, de nombre, de débit et d'octets par session. |
| WEB-ASSET-006 | Ticket jamais journalisé ; filtre de rédaction des access logs. |
| WEB-SESSION-001 | Ticket 256 bits, hash au repos, comparaison constante. |
| WEB-SESSION-002 | Ticket lié à `(plugin_id, view_id)` ; TTL, plafond, inactivité, révocation. |
| WEB-SESSION-003 | Ticket asset-only ; 404 uniforme. |
| WEB-SESSION-004 | Sessions simultanées bornées. |
| WEB-SESSION-005 | Page d'entrée chargeant `bridge.js` servi par le Core. |
| BRIDGE-001 | Version `orbit.ui.bridge/1` sur chaque message. |
| BRIDGE-002 | Validation de source puis `MessageChannel` ; messages window ignorés ensuite. |
| BRIDGE-003 | Enveloppe fermée, id de corrélation, aucune évaluation. |
| BRIDGE-004 | Taille maximale 64 Kio et comptage des violations. |
| BRIDGE-005 | Débit maximal et rafale. |
| BRIDGE-006 | Plafond de requêtes en attente. |
| BRIDGE-007 | Fermeture propre, listeners retirés, iframe démontée. |
| BRIDGE-008 | Réutilisation des permissions des services sous-jacents (pas de second système). |
| BRIDGE-009 | Thème en lecture seule. |
| BRIDGE-010 | Tokens injectés, jamais mutables par le plugin (contrat). |
| BRIDGE-011 | Négociation de version majeure, dégradation explicite seulement. |
| BRIDGE-012 | Aucun code/HTML/URL exécutable dans le pont. |
| A11Y-WEB-001 | `title` de l'iframe non vide et unique ; focus restitué. |
| A11Y-WEB-002 | Responsabilité WCAG 2.2 AA du contenu plugin documentée et vérifiable. |
| A11Y-WEB-003 | Pas de piège de focus non géré. |
| A11Y-WEB-004 | Respect du mouvement réduit natif et du flag du pont. |
| COMPAT-WEB-001 | Mode web = incrément MINOR d'`orbit.ui`. |
| COMPAT-WEB-002 | Version majeure du pont dans la chaîne ; rupture = `/2`. |

Ces identifiants sont locaux au rapport ; leur promotion dans les registres documentaires est proposée en section H (H5, H8, H12, H17).

---

## 15. Compte rendu (§12 du gabarit)

### 15.1 Statut proposé

**VALIDATED (proposé)** : la spécification couvre les sept axes de tâches, les dix critères d'acceptation sont adressés, et les livrables existent. La validation finale appartient à l'orchestrateur et au commanditaire (revue de la section H et enregistrement de DEC-J08).

### 15.2 Résumé

Le mode hybride est spécifié : deux modes par vue (`declarative` par défaut, `web` opt-in), une iframe sandboxée à origine opaque pour le mode web, un pont `orbit.ui.bridge/1` versionné avec 12 méthodes aux contrats fermés, un ticket de session asset-only de 256 bits, un service d'assets confiné (décodage unique, symlinks refusés, MIME allowlist, no-store, quotas), un modèle de menace de 14 lignes, des contrats de thème et d'accessibilité, une politique de versions justifiée, et un plan d'évolution déclarative couvrant les besoins Garmin.

### 15.3 Fichiers

| Fichier | Action |
|---|---|
| `prompts/reports/15-01-plugin-web-ui-spec.md` | créé (ce document) |
| `prompts/reports/documentation-corrections.md` | modifié : section H ajoutée (H1..H17), aucune autre section touchée |

Aucun fichier de code, aucune documentation de référence, aucun prompt, aucun `next_step.md`, aucun `decisions-journal.md` modifié.

### 15.4 Décisions prises dans ce rapport

1. Le mode web est déclaré par vue au manifeste, exclusif avec le descriptif, sans basculement à l'exécution.
2. Le sandbox est `allow-scripts` seul ; `allow-same-origin`, `allow-forms`, top-navigation, popups, modals et downloads sont exclus.
3. La CSP est un en-tête de document avec origine et chemin du ticket explicites (jamais `'self'`), `connect-src 'none'`, `frame-ancestors` limité aux origines du Host.
4. Le ticket est un secret de 256 bits, haché au repos, lié à `(plugin_id, view_id, session_id)`, TTL 15 min renouvelable par le Host, plafond 8 h, inactivité 30 min, révocable.
5. Le pont passe par un `MessageChannel` après un hello validé par `event.source` et un nonce.
6. Les méthodes de base sont `ui.ready`, `ui.resize` et `theme.get` ; toutes les autres exigent une déclaration de capacité.
7. Le pont réutilise les permissions des services sous-jacents (aucun second système), avec `api.request` attribué au principal `user` (comme un appel direct du Host), `action.invoke` à la permission de l'action, `config.save` à un grant explicite.
8. Le mode web incrémente `orbit.ui` en MINOR et crée `orbit.ui.bridge/1` ; `orbit.view/N` est inchangé.
9. Section H : 17 propositions ; DEC-J08 proposé.

### 15.5 Points ouverts

Voir §13.1 (7 arbitrages humains : DEC-J08, section H, apiVersion, Chart, config:write, frame-ancestors Tauri, connect-src).

### 15.6 Risques

Voir §13.2. Les plus significatifs : dérive vers le web par défaut, fuite du ticket dans les logs si le filtre n'est pas implémenté, transformation du pont en second système de permissions, surcomplexité.

### 15.7 Limites de ce rapport

- C'est une conception : aucun test d'implémentation n'a été exécuté, aucun code n'a été écrit ; les contrats sont vérifiables en 15-02..15-11.
- Les valeurs numériques sont des défauts de v1, ajustables en configuration Core avec validation de bornes.
- La conformité WCAG du contenu d'un plugin ne peut pas être garantie par le Host ; elle est documentée et vérifiable.
- Le mode web ne contient pas le code Python du plugin (DEC-V02).
- `documentation/` n'a pas été modifiée ; les divergences sont dans la section H.

---

## 16. Arbitrages de validation (orchestrateur, 2026-12-18)

Le commanditaire a décidé l'architecture le 2026-12-18 ; l'orchestrateur tranche les points ouverts du §13.1 avant d'engager l'implémentation. Cette section est ajoutée à la validation ; les sections 1–15 restent le travail de l'agent 15-01.

| # | Question (§13.1) | Arbitrage | Motif |
|---|---|---|---|
| 1 | Enregistrer DEC-J08 | **Enregistré** dans `prompts/reports/decisions-journal.md` §5 | Décision explicite du commanditaire. |
| 2 | Section H | **Reste PROPOSÉE**, non appliquée | DEC-J05 : l'application attend la validation du commanditaire ; `documentation/` reste intacte. |
| 3 | `apiVersion` de `web.*` | **`apiVersion: 1`**, champs optionnels additifs | Rétrocompatible (arch. 05 §8) ; aucune rupture pour les manifestes existants. |
| 4 | Composant `Chart` | **Oui** : nœud `Chart` dans `orbit.view/2` et composant DS proposé (H14) ; le mode web reste disponible pour les graphiques complexes | Besoin réel (§3.3 de `next_step.md`) ; le déclaratif est le mode par défaut recommandé et doit rester utile. |
| 5 | Politique `config:write` | **Grant explicite** `config:write:<plugin-id>` | Moindre privilège, cohérent avec ARCH-004 (aucune autorisation implicite). |
| 6 | Origines `frame-ancestors` | **Origines du Host** : origine du Core + origines Tauri déclarées par configuration | Le client desktop (13-02) est un client supporté ; la liste reste bornée et configurable. |
| 7 | `connect-src` | **`'none'`** en v1 | Tout accès réseau passe par le pont ; les assets du document sont chargés par le document lui-même, pas par `fetch`. |

Précisions :
- La surface du pont v1 compte **14 entrées nommées** au §6.4 (dont `ui.ready`, `ui.resize` et `events.unsubscribe`) : les mentions « 12 méthodes » (§13.2, §15.2) sont un décompte approximatif, le contrat du §6.4 fait foi.
- `api.request` agit au nom du principal `user` (le Host agit pour l'utilisateur) et est auditée avec `via=ui-bridge`.
