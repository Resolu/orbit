# prompts/13-clients/ — Phase 13 : clients optionnels et déploiement

Objectif : implémenter les clients optionnels (desktop) et l'infrastructure de build/déploiement, après la validation globale du Core.

- `13-01-build-and-deployment.md` — Infrastructure de build pour le Core, l'UI web, et préparation des assets pour le client desktop.
- `13-02-desktop-client.md` — Client desktop Tauri 2, partageant le code frontend avec l'UI web.
- `13-03-core-linux-package.md` — Paquet Linux `.deb` du Core (`orbit` installé à un chemin stable).
- `13-04-desktop-core-detection.md` — Desktop : résolution robuste du binaire Core + détection d'un Core déjà joignable.
