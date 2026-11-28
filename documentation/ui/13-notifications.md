# 13 — Système de notifications

Fonctionnalité native majeure du Core (mandat §7) : le Core fournit le **mécanisme générique** de communication Core/plugins → utilisateur humain ; il n'interprète jamais la signification métier d'une notification (CUI-002). Contrat d'émission côté plugin : `orbit.ui.notify` (design system, PLUGIN-API-*) — étendu ici pour les demandes d'action (UI-EVOL-02).

## 1. Modèle d'une notification

```text
Notification
├── id                      # unique, persisté côté Core
├── source                  # "core" ou plugin_id (identité vérifiée, DEC-P08)
├── category                # informative | interactive
├── level                   # info | success | warning | error   (informatives)
├── priority                # low | normal | critical             (UI-DEC-P06, VALIDATED)
├── title, body             # texte fourni par l'émetteur — traité comme donnée (SEC-008)
├── actions[]               # interactives : id, label, style (primary/danger/neutral)
├── request_state           # interactives : pending | accepted | rejected | expired | cancelled
├── expires_at              # optionnel
├── context                 # référence interne optionnelle (page cible validée, 13 §8)
├── read                    # booléen
└── created_at, answered_at, answered_by
```

- **CUI-1301 (MUST)** — L'origine (`source`) est toujours affichée : nom du plugin + icône, ou « Orbit Core » (mandat §7.1). Une notification sans source vérifiable est rejetée à l'émission (identité injectée par le proxy, l'émetteur ne peut pas mentir — SDK-001).
- **CUI-1302 (MUST)** — Le contenu (`title`, `body`) est rendu **en texte pur** (I18N-002) : jamais de HTML/Markdown exécutable, jamais d'URL cliquable non validée par le Core (SEC-008).

## 2. Centre de notifications

Conforme au composant Notification du design system (NOTIF-001..003) :

```text
┌ Panneau (cloche du header, 320 px, z.panel) ────┐  ┌ Page /notifications ────┐
│ Notifications        [Tout marquer lu] [Vider]  │  │ Historique complet      │
│ ── Aujourd'hui ──────────────────────────────── │  │ Filtres : état, source, │
│ ● ci-monitor — Demande d'action      il y a 2 m │  │ catégorie, période      │
│   L'agent souhaite exécuter une commande…       │  │ groupement par jour     │
│   [Refuser] [Autoriser]    (interactive)        │  │ (NOTIF-003), pagination │
│ ○ github-connector — Plugin mis à jour 1.4.3 3 m│  │ recherche (CUI-307)     │
│ ● core — Plugin heavy-ml désactivé automatique… │  │ export (CUI-805)        │
│ ── Hier ─────────────────────────────────────── │  │ export (DATA-009)       │
│ ○ …                                             │  └─────────────────────────┘
│ [Voir tout l'historique →]                      │
└─────────────────────────────────────────────────┘
```

- **CUI-1303 (MUST)** — Non lue : tint accent + dot (NOTIF-001) ; lue : surface primaire. Le badge de la cloche compte uniquement les non lues ; danger si une demande d'action critique est en attente.
- **CUI-1304 (MUST)** — Toute notification affichée dans le panneau ou les toasts **reste consultable dans le centre/historique** après disparition (mandat §7.2, ASYNC-008). « Vider » est confirmé (CONFIRM-001) et ne supprime que la consultation locale ; l'historique persistant conserve la trace (13 §7).
- **CUI-1305 (MUST)** — Filtres du panneau : non lues / toutes ; de la page : catégorie, niveau, priorité, source, état de demande. La page historique est paginée (DATA-002).

## 3. Trois canaux de présentation

| Canal | Usage | Règles |
|---|---|---|
| Toast (TOAST-*) | Annonce instantanée d'un événement informatif | Bas-droit, quota 3, 5 s ; erreur critique persistante. Ne remplace jamais l'état persistant (TOAST-005) |
| Panneau/historique | Tout : informatives et interactives | Persistent, consultables hors urgence |
| Modale dédiée | Demandes d'action `critical` uniquement (UI-DEC-P05) | Niveau 4, focus trap (CONFIRM-003) ; decision obligatoire ou mise en attente explicite — pas de fermeture « muette » |

- **CUI-1306 (MUST)** — La priorité pilote l'affichage (mandat §7.2) :

| Priorité | Toast | Modale | Comportement |
|---|---|---|---|
| `low` | non | non | Centre + badge seulement |
| `normal` | oui (durée standard) | non | Centre + toast |
| `critical` | oui, persistant | oui pour les demandes d'action | Centre + toast persistant + modale à la prochaine interaction ; jamais silenciable définitivement sans réponse (CUI-1308) |

- **CUI-1307 (SHOULD)** — Anti-spam (mandat §7.2) : agrégation par (source, type) — « 12 warnings from ci-monitor in the last minute » en une notification groupée, dépliable ; quota de toasts respecté (TOAST-001) ; les niveaux `low` ne produisent jamais de toast.

## 4. Notifications interactives — demandes d'action humaines

### 4.1 Exemple canonique (mandat §7.4)

```text
┌ Toast / carte de demande (source : AI Agents) ───────────────────────────────┐
│ ⏳ AI Agents — Action request                                                │
│ L'agent souhaite exécuter une commande sur votre système.                    │
│ Commande :                                                                   │
│ ┌──────────────────────────────┐  (Code Block, mono, copiable)               │
│ │ rm -rf ./build               │                                             │
│ └──────────────────────────────┘                                             │
│ Demande expire dans 4 min 30 s                          [Refuser] [Autoriser]│
└──────────────────────────────────────────────────────────────────────────────┘
```

- **CUI-1308 (MUST)** — Les actions sont définies par le plugin émetteur (libellés, style), mais **le Core ne les exécute jamais** : il transmet la réponse (id d'action) au plugin émetteur, qui reste responsable du traitement (mandat §7.4, UI-DEC-V06). Après clic : l'action passe en état « réponse transmise », la demande quitte l'état `pending`, un toast confirme « Response sent to AI Agents » — le résultat effectif reste à la charge du plugin (qui peut notifier à nouveau).
- **CUI-1309 (MUST)** — Une demande ne peut recevoir **qu'une seule** réponse valide : après la première, les boutons sont désactivés avec l'état final affiché (« Accepted 2 m ago »). Toute réponse ultérieure (y compris d'une autre vue ou un double-clic) est rejetée par le Core (idempotence, 13 §5).

### 4.2 Modale critique (UI-DEC-P05)

Pour une demande `critical`, en plus du centre et du toast persistant : modale de niveau 4 présentant la même carte. La modale est **démissionnable sans réponse** (« Décide later ») : la demande reste `pending` dans le centre et sur les pages concernées — il n'existe pas de moyen de faire disparaître une demande critique sans la refuser, l'expirer ou l'annuler.

## 5. Cycle de vie d'une demande (mandat §7.5)

```mermaid
stateDiagram-v2
    [*] --> Pending: plugin émet (via SDK, identité vérifiée)
    Pending --> Accepted: réponse utilisateur (action accept)
    Pending --> Rejected: réponse utilisateur (action refuse)
    Pending --> Expired: expires_at atteint (Core)
    Pending --> Cancelled: annulation par le plugin émetteur
    Accepted --> [*]
    Rejected --> [*]
    Expired --> [*]
    Cancelled --> [*]
```

- **CUI-1310 (MUST)** — Transitions : seuls le **Core** (expiration) et le **plugin émetteur** (annulation) peuvent quitter `Pending` sans réponse humaine ; un autre plugin ne peut jamais modifier une demande qui n'est pas la sienne (mandat §7.5).
- **CUI-1311 (MUST)** — Une demande est **persistée côté Core** (UI-DEC-P07, UI-EVOL-01) : associée à son plugin émetteur, elle reste récupérable après un redémarrage du plugin ou d'Orbit ; l'historique des décisions (`answered_at`, `answered_by`, action choisie) est conservé et consultable depuis le détail de la notification.
- **CUI-1312 (MUST)** — Expiration : la demande passe `expired`, les boutons sont désactivés, le badge de compteur baisse ; le plugin émetteur est notifié de l'expiration (événement) pour gérer son propre mode dégradé.
- **CUI-1313 (SHOULD)** — Une expiration imminente (< 1 min) est signalée par un compte à rebours mono sur la carte ; à expiration, le rendu passe `expired` sans disparition de la carte (CUI-208).

## 6. Politique d'affichage configurable (mandat §7.7)

Catégorie « Paramètres > Notifications » (14 §3) :

| Réglage | Portée |
|---|---|
| Notifications activées/désactivées par plugin | Par source, avec compteur de ce qui est désactivé |
| Toasts par niveau | info / success / warning / error on/off (le centre reçoit toujours tout) |
| Priorité minimale de toast | low / normal / critical (CUI-1306) |
| Son | on/off, par niveau (optionnel, désactivé par défaut) |
| Demandes d'action à attention immédiate | modale on/off — voir CUI-1314 |
| Affichage général | groupement par jour, horodatage relatif (NOTIF-003) |

- **CUI-1314 (MUST)** — Une demande d'action `critical` ne peut pas être désactivée **silencieusement** : si l'utilisateur désactive sa modale, le comportement de remplacement est explicite et signalé dans le réglage lui-même — « Requests will still appear as persistent badge + inline banner on the source plugin pages ». La demande reste toujours joignable via le centre (A11Y-015 : pas de disparition sans trace).

## 7. Persistance et limites

- **CUI-1315 (MUST)** — Rétention configurable (défaut proposé : 30 jours pour les informatives, illimitée jusqu'à purge explicite pour les décisions humaines — traçabilité des décisions, mandat §7.5).
- **CUI-1316 (MUST)** — L'export de l'historique des demandes (audit des décisions humaines) est disponible depuis la page `/notifications` (DATA-009 pour l'export volumineux).

## 8. Navigation depuis une notification (mandat §7.6)

```mermaid
sequenceDiagram
    participant U as Utilisateur
    participant UI as UI (clic notification)
    participant NC as NotificationCenter (Core)
    participant NV as Navigation + permissions

    U->>UI: clic sur la notification
    UI->>NC: resolve_target(notification_id)
    NC->>NC: 1. plugin émetteur identifié (source persistée)
    NC->>NV: 2. plugin actif ? page existe ? permission OK ?
    alt cible valide
        NV->>U: redirection + contexte transmis (query validée)
        NV->>NC: notification marquée lue
    else cible invalide
        NV->>U: écran de remplacement (13 §8.1), notification reste consultable
    end
```

- **CUI-1317 (MUST)** — La cible d'une notification est une **référence interne validée** (`plugin_id` + `view_id` + paramètres bornés déclarés par le plugin), jamais une URL libre (UI-DEC-V07). Le Core résout la référence dans la navigation enregistrée ; toute cible inconnue est traitée comme invalide, jamais suivie.
- **CUI-1318 (MUST)** — Le contexte transmis à la page cible est une liste bornée de paramètres simples (ids, filtres), validés par le Core ; il ne contient jamais de code, de markup ou de commande.

### 8.1 Écrans de remplacement (cible inaccessible)

| Cause | Rendu |
|---|---|
| Plugin désactivé | Page de remplacement : « The plugin that sent this notification is disabled » + [Activer le plugin] (si autorisé) + la notification reste ouverte, marquée lue |
| Plugin désinstallé | « …is no longer installed » + [Voir le détail / les données restantes] |
| Page cible inexistante (nouvelle version) | « The target page no longer exists » + [Aller à la vue racine du plugin] |
| Permission insuffisante | « Not authorized to open this page » (17 §2) |

Dans tous les cas : la notification reste consultable dans le centre (mandat §7.6), marquée lue après interaction, et l'écran de remplacement propose toujours un retour fonctionnel (Dashboard ou détail du plugin).

## 9. États du système de notifications

| État | Rendu |
|---|---|
| Loading | Skeletons du panneau |
| Empty | « No notifications » + description ; le badge disparaît (pas de « 0 » affiché) |
| Error | Bandeau dans le panneau « Notifications unavailable — retry » ; le reste de l'app continue (ERR-006) |
| Partial | « Some sources are unreachable — n notifications may be missing » (EMPTY-007) |

## 10. Responsive

- Compact : le panneau passe en plein écran (NOTIF, composant) ; les cartes de demande passent pleine largeur, boutons empilés en fin de carte ; zones tactiles ≥ 24 px (A11Y-013).

## 11. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-1301 | Origine toujours affichée, identité vérifiée | MUST |
| CUI-1302 | Contenu = texte pur, jamais d'exécution | MUST |
| CUI-1303 | Lu/non lu et badge conformes NOTIF-001 | MUST |
| CUI-1304 | Tout persiste dans le centre après disparition du toast | MUST |
| CUI-1305 | Filtres et historique complet paginé | MUST |
| CUI-1306 | Priorité → canaux d'affichage (3 niveaux) | MUST |
| CUI-1307 | Anti-spam : agrégation et quotas | SHOULD |
| CUI-1308 | Réponse relayée au plugin, jamais exécutée par le Core | MUST |
| CUI-1309 | Une seule réponse valide par demande | MUST |
| CUI-1310 | Transitions réservées : Core (expiration), émetteur (annulation), humain (réponse) | MUST |
| CUI-1311 | Demandes persistées côté Core, traçables, survivent aux redémarrages | MUST |
| CUI-1312 | Expiration : état visible + plugin notifié | MUST |
| CUI-1313 | Compte à rebours d'expiration | SHOULD |
| CUI-1314 | Demandes critiques jamais désactivées silencieusement ; parade explicite | MUST |
| CUI-1315 | Rétention configurable ; décisions humaines conservées jusqu'à purge | MUST |
| CUI-1316 | Export de l'historique des demandes | MUST |
| CUI-1317 | Cible = référence interne validée, jamais une URL libre | MUST |
| CUI-1318 | Contexte transmis borné et validé | MUST |
