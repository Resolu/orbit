# 09 — Construction et déploiement

**Principes uniquement** — aucun développement n'est défini ici ; ce document fixe les invariants de build/deployment que les futures implémentations devront respecter.

## 1. Headless par défaut

- Orbit Core est un **processus Python sans aucune dépendance d'interface graphique** : il s'installe et tourne sur un serveur Linux sans environnement graphique (principe P4, [01](01-technology-overview.md)).
- Mode d'exploitation serveur : processus long supervisé par un mécanisme externe (**systemd** ou watchdog — 16§2 recommande déjà le redémarrage externe après crash natif). Aucun composant du Core n'ouvre de fenêtre, ne dépend d'un display, ni du client desktop.
- Le client desktop n'est **jamais** requis pour installer, démarrer ou opérer le Core ([05 §2](05-desktop-client.md)).

## 2. Configuration d'exploitation

- `config/orbit.toml` (DEC-P06) contient la configuration serveur : `host` (défaut `127.0.0.1`), `port` (défaut `8420`, 15§2.1). L'exposition réseau (LAN) est une modification explicite de cette section, sans TLS en v1 (DEC-T09).
- Le répertoire d'installation est résolu par `ORBIT_HOME`, défaut `~/.orbit` (02§3).

## 3. Artefacts et chaînes de build

| Artefact | Source | Sortie | Statut |
|---|---|---|---|
| Core + SDK | Paquet Python (wheel) | installable via pip dans un environnement dédié | PROPOSED |
| UI web | Build Vite du frontend ([04](04-frontend.md)) | répertoire statique servi par le Core (DEC-T04) | VALIDATED |
| Client desktop | Même code frontend + shell **Tauri 2** ([05](05-desktop-client.md)) | binaires par plateforme (assets embarqués) | PROPOSED |
| Plugins | Dossiers dans `plugins/` (DEC-V08, VALIDATED) ; import zip envisagé (OQ-03) | — | — |
| App Android | Futur ([06](06-android-client.md)) | — | OPEN |

Invariants de build :

- La chaîne de build frontend lit `design-system/tokens/tokens.json` mais **ne le modifie jamais** (TOKEN-003, `04-01` §12).
- Le build desktop embarque le build web à un instant donné ; la version du Core et celle du client évoluent indépendamment (SemVer, DEC-P10) — un client n'est jamais requis d'être à la même version que le Core tant que les API consommées respectent les plages de compatibilité (18).
- Aucun artefact de build n'atterrit dans `documentation/`.

## 4. Déploiement du frontend par le Core

- Le Core sert les fichiers statiques du build web (DEC-T04) : la mise à jour de l'UI web consiste à remplacer le répertoire servi (versionné par hash de contenu, cache headers) — détails CSP/invalidation tranchés : DEC-T15.
- Le client desktop se met à jour **manuellement en v1** (téléchargement + réinstallation) ; l'auto-update est reporté post-v1 (DEC-T16).

## 5. Outillage à ne pas préjuger

Gestionnaire de paquets Python (pip/uv), registre npm, CI/CD : aucune décision dans cette documentation ; ils relèveront des prompts d'implémentation (`prompts/01-foundations/01-01-project-structure.md`) au moment venu.
