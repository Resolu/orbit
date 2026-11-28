# 05 — Client desktop

## 1. Choix : Tauri 2 (VALIDATED — DEC-T03)

**Rôle** : client de contrôle **local**, installé sur la machine hébergeant le Core. Fenêtre native, interface dédiée, aucune logique métier.

**Intérêt de Tauri 2** :

- Frontend **webview système** (pas de Chromium embarqué) : binaires et mémoire nettement plus légers qu'Electron.
- Le frontend est le **même code Vue 3** que l'UI web ([04](04-frontend.md)) : une seule codebase d'interface, deux modes de livraison (assets embarqués pour le desktop, servis par le Core pour le web — DEC-T04).
- Côté natif en **Rust** strictement limité au shell : fenêtrage, menus, accès fichiers/OS minimal pour les capacités hôte. Aucune logique Orbit en Rust.
- Cohérent avec la formulation d'OQ-02 (« shell desktop Tauri ou Electron ») : Tauri **précise** cette option, il ne la contredit pas.

**Limites** :

- Webviews hétérogènes selon l'OS (WebKit macOS, WebView2 Windows, WebKitGTK Linux) : comportements CSS/JS à qualifier — risque principal, à couvrir par la checklist du design system.
- Le côté Rust ajoute une chaîne de build native (outillage Rust) par rapport à un client pure web.
- **Alternative** : Electron (webview Chromium homogène, écosystème plus vaste) — écarté en recommandation pour le poids ; à réévaluer si les écarts de webview se révélement coûteux. Alternative écartée également : un client Python natif (Qt) — dupliquerait l'interface dans un second framework UI.

## 2. Frontière avec le Core (contraintes)

- Le client desktop **ne contient pas le moteur** d'Orbit : pas de Core embarqué, pas de plugin. Il ne connaît que les interfaces publiques ([01 §3 P1-P2](01-technology-overview.md)).
- Il **n'embarque pas le cycle de vie interne du Core** : il observe l'état via l'API et l'agit via les endpoints d'administration (`/api/core/plugins/...`).
- Le Core **ne dépend jamais du client desktop** : fonctionnement headless garanti (principe P4) ; installer le desktop n'est jamais requis pour opérer Orbit ([09](09-build-and-deployment.md)).

## 3. Connexion au Core local

- Connexion **loopback** (`127.0.0.1`, port de la configuration `[server]`, 15§2.1) avec le **même jeton local** que l'UI web (OQ-05, DEC-V23 — VALIDATED). Le desktop est un principal comme les autres ; ses autorisations sont vérifiées côté serveur (CUI-004).
- Même API, même canal d'événements, mêmes conventions de reconnexion ([07](07-client-server-communication.md)). Avantage propre au local : détection fiable de l'absence de Core (port refusé → bandeau offline ERR-004 avec action de lancement, cf. §4).

## 4. Capacités hôte (fonctionnalités spécifiques à la machine)

Le client desktop peut offrir, parce qu'il tourne sur la machine hôte, ce qu'un client distant ne peut pas faire :

| Capacité | Mécanisme envisagé | Statut |
|---|---|---|
| Démarrer / arrêter le Core | Le desktop lance le Core comme processus enfant (sidecar Tauri) avec suivi de l'état du processus et arrêt propre ; l'API ne peut évidemment pas être utilisée quand le Core est arrêté | **VALIDATED — DEC-T11** |
| Ouvrir le home Orbit, diag local | Accès fichiers via les capacités Tauri, hors API | PROPOSED |
| Indicateur système / lancement au login | Fonctions Tauri standard | PROPOSED, post-v1 |

**Règle** : toute action agissant *sur* un Core en marche passe par l'API commune (DEC-T02). Seules les actions possibles quand le Core est arrêté (le démarrer) ou strictement locales (ouvrir un fichier) relèvent des capacités hôte du shell — d'où la justification technique exigée par DEC-T02.

## 5. Livraison

Assets du frontend embarqués dans le binaire Tauri ; mise à jour de l'application desktop **manuelle en v1** (téléchargement + réinstallation) ; l'auto-update (canal, signature des binaires) est reporté post-v1 (DEC-T16). Principes de build : [09](09-build-and-deployment.md).
