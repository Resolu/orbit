# 02 — Layout global

Le cadre de l'application est celui du design system : **LAYOUT-010 (MUST)** — header global de 48 px + sidebar 240/56 px + zone de contenu, fourni par le shell, jamais substituable par une vue ou un plugin. Ce document décrit le **contenu du cadre** pour Orbit Core, et les comportements transverses communs à toutes les pages.

## 1. Anatomie du cadre

```text
┌────────────────────────────────────────────────────────────────────────────────┐
│ Header global (48 px)                                                          │
│ ┌───────────────────────────────┬───────────────────────────────────────────┐  │
│ │ Gauche : breadcrumb ou titre  │ Droite : [Recherche ⌘K] [État système]    │  │
│ │ de vue                        │         [Activités (si tâches)] [🔔 n]    │  │
│ └───────────────────────────────┴───────────────────────────────────────────┘  │
├──────────────┬─────────────────────────────────────────────────────────────────┤
│ Sidebar      │ Zone de contenu                                                 │
│ (240 / 56)   │ ┌ Header de vue (DASH-001) : titre | filtres | actions ────────┐│
│              │ ├ (optionnel) Tabs / nav secondaire / barre de filtres ────────┤│
│              │ ├ Contenu principal — scroll indépendant (LAYOUT-017) ─────────┤│
│              │ └ (optionnel) Side panel droit 320/480 px (LAYOUT-011) ────────┘│
└──────────────┴─────────────────────────────────────────────────────────────────┘
```

## 2. Header global

| Zone | Contenu | Comportement |
|---|---|---|
| Gauche | Breadcrumb (CRUMB-*) ou titre de vue quand la page est de niveau 1 | Reflecte toujours la vue courante ; raccourci `g` + touche pour retour rapide (KEYB-002) |
| Droite 1 | Déclencheur de recherche globale « Search ⌘K » (SEARCH-001, DASH-001) | Visible en permanence ; focus au clavier depuis n'importe où |
| Droite 2 | **Indicateur d'état du système** (Connection Status + Status Indicator global, CONN-001) | Cliquer navigue vers Monitoring ; résumé en tooltip : « 2 plugins in error · API ok · MCP ok » |
| Droite 3 | **Panneau d'activités** (icône `list-todo` + badge du nombre d'opérations longues actives) | Apparaît seulement quand une opération ≥ 30 s est en cours (ASYNC-006) ; panneau latéral de niveau 3 |
| Droite 4 | **Cloche de notifications** + badge non lues (NOTIF-001) | Ouvre le panneau de notifications (13 §2) |

- **CUI-201 (MUST)** — Le header ne contient jamais d'action destructive et jamais plus de 7 contrôles (UX-013).
- **CUI-202 (MUST)** — L'indicateur d'état du système est toujours visible, même en chargement initial (AGENT-002) : état `unknown` + libellé tant que le premier relevé n'est pas reçu.
- **CUI-203 (VALIDATED — UI-DEC-V09/V10)** — Aucun sélecteur de thème ni de compte utilisateur dans le header en v1 (thème : aucun contrôle en v1, UI-DEC-V09 ; comptes : pas d'écran de connexion en v1, UI-DEC-V10). Un contrôle de **densité** (compact/default/comfortable, LAYOUT-014) est proposé dans Paramètres > Interface.

### 2.1 Bandeaux transverses

Sous le header, une seule bande à la fois, en cas de besoin :

| Bandeau | Condition | Rendu |
|---|---|---|
| Offline (ERR-004) | Perte de communication avec le Core API | `color.feedback.warning.*`, icône `wifi-off`, « Offline — showing cached data », données en cache consultables, actions distantes désactivées avec tooltip |
| Démarrage d'Orbit | Plugins encore en cours de démarrage (arch. 02 §4.1 : Orbit répondant avant plugins actifs) | Bandeau info « Orbit est démarré — N plugins en cours d'activation » ; disparaît sans animation globale (DASH-008) |
| Mode dégradé MCP/API | Une des deux interfaces est indisponible | Bandeau warning avec lien vers la page concernée (09/10) |

## 3. Sidebar

Conforme à SIDEBAR-001 à SIDEBAR-006 (largeurs 240/56, items 36 px, groupes collapsibles mémorisés, badges compteur, tooltips en replié). Contenu détaillé dans [03-navigation.md](03-navigation.md). Rappel structurel :

- Sections Core : **Vue générale**, **Écosystème**, **Accès & Interopérabilité**, **Système**.
- Bas de sidebar : **Paramètres** (SIDEBAR-003, variante « bas de sidebar »).
- Section **PLUGINS** entre Système et Paramètres : une sous-section par plugin à vues (15).
- Badges de compteur : demandes d'action en attente sur « Permissions » et sur la cloche (SIDEBAR-004).

## 4. Zone de contenu

- Chaque vue suit l'anatomie standard de LAYOUT-010–018 : header de vue (titre + filtres + actions, DASH-001), contenu principal unique (DASH-004), side panel optionnel.
- **CUI-204 (MUST)** — Le scroll est indépendant par zone (LAYOUT-017) ; les tableaux appliquent TABLE-001 à TABLE-008 (densités, colonnes primary/secondary, virtualisation > 200 lignes).
- **CUI-205 (MUST)** — Toute vue native est validée aux trois régimes compact / regular / wide (LAYOUT-BP-001) ; en dessous de 1024 × 720, l'invite d'agrandissement est affichée (LAYOUT-018).
- **CUI-206 (PROPOSED)** — Aucune page native ne s'ouvre en fenêtre secondaire en v1 (LAYOUT-016) ; les logs consultables en parallèle passent par la possibilité d'ouvrir deux vues en split (voir 12 §5) — sinon la fenêtre secondaire reste une évolution post-v1.

## 5. États et comportements transverses

Toutes les pages implémentent les huit états d'interface (UX-006, EMPTY-001..008, ERR-001..007). Spécialisation Orbit Core :

| Situation | Rendu imposé |
|---|---|
| Chargement initial | Skeleton de structure prévisible (< 2 s, EMPTY-002) ; spinner + message au-delà |
| Chargement partiel | Données disponibles affichées immédiatement + badge d'état + tooltip précis (« 3 of 5 sources responded ») (EMPTY-007, UX-010) |
| Absence de données | Empty State : icône + titre + description + action de sortie (EMPTY-003) ; pour les pages dépendant des plugins, l'action propose d'aller à Plugins (CUI-001) |
| Erreur de communication avec le Core | État offline de la vue : bandeau + cache consultable + Connection Status + backoff 1–60 s (ERR-004, EMPTY-008) |
| Plugin indisponible (page plugin, capacité source) | Zone Error Boundary limitée à la contribution du plugin (ERR-006) : « github-connector is not responding » + actions Recharger / Voir les logs ; le shell reste interactif |
| Plugin désactivé/désinstallé pendant la consultation | Voir 15 §5 : bandeau info + navigation de remplacement, données restées affichées marquées stale (CONN-002) |
| Permission insuffisante | Action désactivée + tooltip explicite (CUI-1701, 17 §2) ; page non autorisée : page d'erreur dédiée « Not authorized » avec lien retour |
| Données obsolètes | Indicateur « Updated Xs ago » passe en warning + bouton refresh actif (DASH-006/007) |
| Action en cours | Classes ASYNC-001 : loading local, progression persistante, badge sur l'objet |
| Action réussie | Toast + état persistant de l'objet mis à jour (STATE-004, ASYNC-008) ; jamais de modale de succès |
| Action échouée | Toast erreur (≥ 8 s, ERR-005) + état persistant + lien logs quand pertinent |

### 5.1 Événements simultanés et données qui changent pendant la consultation

- **CUI-207 (MUST)** — Les mises à jour temps réel arrivent par le flux d'événements de l'EventBus exposé à l'UI (WebSocket, STREAM-*) ; chaque vue déclenche un rafraîchissement ciblé des lignes concernées, jamais un re-render global animé (DASH-008).
- **CUI-208 (MUST)** — Un objet supprimé pendant qu'il est affiché (plugin désinstallé, grant révoquée) : la ligne passe en état `offline`/`revoked` avec bandeau d'explication et action de sortie ; jamais de disparition brutale sans message.
- **CUI-209 (MUST)** — Un formulaire ouvert pendant un changement de configuration concurrent : à la sauvegarde, conflit détecté → modale de décision « Recharger les valeurs / Écraser » (UX-003) ; aucune écrasement silencieux.
- **CUI-210 (SHOULD)** — Les compteurs (badge cloche, badges sidebar) sont agrégés côté Core et débounce > 10 événements/s pour éviter le clignotement (STREAM-002).

## 6. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-201 | Header : pas d'action destructive, ≤ 7 contrôles | MUST |
| CUI-202 | Indicateur d'état du système toujours visible | MUST |
| CUI-203 | Pas de sélecteur de thème ni de compte en v1 ; densité dans Paramètres | PROPOSED |
| CUI-204 | Scroll indépendant, tables conformes TABLE-* | MUST |
| CUI-205 | Validation aux trois régimes ; invite < 1024 px | MUST |
| CUI-206 | Pas de fenêtre secondaire native en v1 | PROPOSED |
| CUI-207 | Temps réel par flux d'événements, refresh ciblé | MUST |
| CUI-208 | Objet supprimé sous les yeux : état explicite, jamais disparition brute | MUST |
| CUI-209 | Conflit de sauvegarde concurrent : décision explicite | MUST |
| CUI-210 | Débounce des compteurs globaux | SHOULD |
