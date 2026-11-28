# 14 — Paramètres

Page `/settings` : configuration générale d'Orbit Core (`config/orbit.toml`, arch. 15 §2). Structure en catégories, navigation secondaire (LAYOUT-012). **Les paramètres propres à un plugin vivent dans la configuration du plugin** (détail du plugin, 05 §3.2) — jamais ici.

## 1. Wireframe

```text
┌ Breadcrumb : Paramètres / Général ───────────────────────────────────────────┐
│ Paramètres                                                                   │
├───────────────┬──────────────────────────────────────────────────────────────┤
│ Nav secondaire│  <Catégorie active : formulaire généré du schéma>            │
│ (200 px)      │                                                              │
│ ● Général     │  ┌ Section : Serveur ─────────────────────────────────────┐  │
│ ○ Plugins     │  │ Host  [127.0.0.1]   Port [8420]                        │  │
│ ○ Système     │  │ (INPUT-001, mono pour valeurs techniques, INPUT-003)   │  │
│ ○ Notifications│ └────────────────────────────────────────────────────────┘  │
│ ○ Logs        │  ┌ Section : Comportement ────────────────────────────────┐  │
│ ○ Monitoring  │  │ Auto-activation des plugins   [⬤ on]  (TOGGLE-001)     │  │
│ ○ Interface   │  │ Stop timeout [20 s]  (SLIDER-001)                      │  │
│ ○ Stockage    │  └────────────────────────────────────────────────────────┘  │
│               │                          [Reset]          [Save] (FORM-001+) │
└───────────────┴──────────────────────────────────────────────────────────────┘
```

## 2. Catégories

| Catégorie | Contenu | Renvoi |
|---|---|---|
| **Général** | Identité de l'instance (nom), serveur (host/port), langue de l'interface (I18N-001), fuseau de référence (TIME-003) | — |
| **Gestion des plugins** | Répertoire des plugins (lecture, chemin mono), `auto_activate` global + overrides par plugin (lien vers le détail de chaque plugin), timeouts de cycle de vie par défaut (arch. 06 §4) | 05 |
| **Système** | Politique de santé par défaut (HeartMonitor : heartbeat, tolérance, on_failure, backoff, max échecs — arch. 16 §3), quotas (arch. 12 §8), mode développeur si OQ-08 | 11 |
| **Notifications** | Voir 13 §6 : par plugin, toasts par niveau, priorité minimale, son, demandes d'action | 13 |
| **Logs** | Niveau global et par plugin, rétention/rotation, rétention de l'audit (PERM-007) | 12 |
| **Monitoring** | Intervalle de relevé, seuils d'alerte, politique d'alerte (toast/notification) | 11 |
| **Interface** | Densité (compact/default/comfortable, LAYOUT-014), état sidebar par défaut, polling par défaut des dashboards (DASH-005) — pas de contrôle de thème en v1 (UI-DEC-V09) | 02 |
| **Stockage** | Emplacements (`data/`, `cache/`), taille utilisée par plugin (lien détail plugin), politique de purge des `tmp/` (STOR-004), sauvegarde globale (15 §4) | 05 |

- **CUI-1401 (MUST)** — Chaque catégorie est un formulaire **généré du schéma de configuration** (arch. 15 §2.2) : même générateur que la configuration des plugins. Validation inline (FORM-003), valeurs invalides bloquent la sauvegarde ; sauvegarde = validation + écriture + notification si changement à chaud (CFG-002 : config invalide à chaud → ancienne config conservée + toast erreur).
- **CUI-1402 (MUST)** — Protection du travail non sauvegardé (UX-012, FORM-005) : changement de catégorie ou de vue avec modifications non sauvegardées → confirmation.
- **CUI-1403 (MUST)** — Chaque réglage porte une description courte + la valeur par défaut + un lien « Learn more » vers la doc d'architecture concernée quand elle existe.
- **CUI-1404 (SHOULD)** — Les réglages sensibles (ports, quotas, politique de santé) affichent un badge « affects the whole system » ; la réinitialisation d'une catégorie est confirmée (CONFIRM-001).

## 3. Paramètres par plugin

- **CUI-1405 (MUST)** — Aucun réglage de plugin n'apparaît ici. La catégorie « Gestion des plugins » liste les plugins avec un lien direct vers leur onglet Configuration (05 §3.2) — un seul générateur de formulaires, deux emplacements (arch. 15 §2.3 : écriture UI par le Core, lecture plugin par SDK).

## 4. États

| État | Rendu |
|---|---|
| Loading | Skeletons de formulaires |
| Error | Error State + Retry ; valeurs en cache affichées avec badge stale (EMPTY-007) |
| Success | Toast « Settings saved » + valeurs persistées (STATE-004) |
| Conflit (CUI-209) | Modale « Recharger / Écraser » |

## 5. Permissions

- **CUI-1406 (PROPOSED)** — Page réservée à l'administration locale en v1 (OQ-10) ; avec l'auth OQ-05, chaque catégorie devient une permission vérifiée côté Core ; les champs non autorisés sont rendus read-only avec badge (EMPTY-006), pas masqués.

## 6. Responsive

- Compact : nav secondaire → tabs (NAV-001) ; formulaires une colonne (FORM-006) ; modales plein écran.

## 7. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-1401 | Formulaires générés du schéma, validation inline, CFG-002 à chaud | MUST |
| CUI-1402 | Protection du travail non sauvegardé | MUST |
| CUI-1403 | Description + défaut + lien doc par réglage | MUST |
| CUI-1404 | Badge « affects the whole system » ; reset confirmé | SHOULD |
| CUI-1405 | Aucun réglage de plugin ici — lien vers la config du plugin | MUST |
| CUI-1406 | Paramètres permissionnés côté Core ; non autorisé = read-only visible | PROPOSED |
