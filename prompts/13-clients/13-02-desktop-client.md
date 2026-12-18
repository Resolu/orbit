# PROMPT 13-02 — Client desktop Tauri 2

| | |
|---|---|
| **Identifiant** | 13-02 |
| **Phase** | 13 — Clients optionnels et déploiement |
| **Ordre** | 57 / 57 |
| **Prérequis** | 04-01 VALIDATED · 04-08 VALIDATED · 07-01 VALIDATED · 13-01 VALIDATED · Rust toolchain disponible · décision DEC-T03 VALIDATED |
| **Statut** | BLOCKED (2026-12-11) — toolchain Rust absente de l'environnement ; infrastructure source livrée et testée |

## 1. Rappel du contexte projet

Orbit est un Core Python **headless** (principe P4) : le client desktop est un **client de contrôle local optionnel**, jamais requis pour opérer le Core. Le client desktop utilise **Tauri 2** (DEC-T03, VALIDATED) pour fournir une interface native légère tout en partageant le même code frontend Vue 3 que l'UI web. Ce prompt implémente ce client comme un shell minimal autour de l'UI web, avec des capacités hôte spécifiques.

## 2. Objectif

Implémenter le client desktop Tauri 2 pour Orbit, avec :
- Le même code frontend que l'UI web (assets embarqués)
- Un shell natif en Rust pour le fenêtrage et les capacités hôte
- Une connexion loopback vers le Core local
- Des capacités spécifiques à la machine hôte (démarrage/arrêt du Core, accès fichiers)

## 3. Prérequis à vérifier

- **04-01 VALIDATED** : UI Host Vue 3 + TypeScript + Vite fonctionnel.
- **04-08 VALIDATED** : vertical slice Core UI validée.
- **07-01 VALIDATED** : API Gateway fonctionnelle (connexion client/serveur).
- **13-01 VALIDATED** : infrastructure de build UI web en place, assets préparés.
- **Rust toolchain** : Rust 1.70+ et Cargo installés (vérifier avec `rustc --version`).
- `prompts/reports/decisions-journal.md` : **DEC-T03** (Tauri 2) doit être VALIDATED. Sinon, trancher avec le commanditaire avant de continuer.

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/technology/05-desktop-client.md` — **document principal** : choix Tauri 2, frontière avec le Core, connexion loopback, capacités hôte.
- `documentation/technology/09-build-and-deployment.md` — §3 (artefacts), §4 (déploiement frontend par le Core).
- `documentation/technology/10-technology-decisions.md` — DEC-T02 (API commune), DEC-T03 (Tauri 2), DEC-T04 (Core sert les fichiers statiques).
- `documentation/technology/07-client-server-communication.md` — mécanismes de connexion et reconnexion.
- `documentation/technology/01-technology-overview.md` — principe P4 (headless).

## 5. Tâches à réaliser

### 5.1 Structure du projet Tauri

1. **Initialisation Tauri** :
   - Créer un nouveau projet Tauri 2 avec `cargo create-tauri-app` ou manuellement.
   - Structure : `desktop/` (racine Tauri) avec `src-tauri/` (Rust), `src/` (frontend partagé).

2. **Intégration du frontend partagé** :
   - Le code Vue 3 de `ui/` doit être utilisé **sans duplication** (même codebase).
   - Configurer Tauri pour utiliser le build de `ui/dist/` comme source des assets.
   - Ajouter un script pour copier automatiquement `ui/dist/` vers `desktop/dist/` lors du build.

3. **Configuration de base** :
   - `tauri.conf.json` : définir l'identifiant (`com.orbit.desktop`), le nom, la version.
   - Configurer la fenêtre : taille minimale 1024x768 (conforme au design system desktop-only).
   - Configurer les permissions Tauri minimales (accès fichiers pour les capacités hôte).

### 5.2 Connexion au Core local

1. **Connexion loopback** :
   - Le client se connecte à `127.0.0.1:<port>` où `<port>` est lu depuis la configuration du Core.
   - Utiliser le **même jeton local** que l'UI web (OQ-05 option a, PROPOSED).
   - Même canal d'événements, mêmes conventions de reconnexion (technology/07).

2. **Gestion de l'absence du Core** :
   - Détection fiable : port refusé → bandeau offline avec action de lancement (ERR-004, technology/05 §3).
   - Bouton **[Démarrer Orbit]** pour lancer le Core (capacité hôte, voir §5.4).

3. **Même API que l'UI web** :
   - Aucune API spécifique au desktop — tout passe par les endpoints du Core (DEC-T02).
   - Le client desktop est un principal comme les autres (CUI-004).

### 5.3 Fonctionnalités communes avec l'UI web

1. **Partage du code frontend** :
   - Le code Vue 3 est **100% partagé** avec l'UI web.
   - Les différences d'environnement (Tauri vs navigateur) sont gérées par des variables d'environnement.
   - `import.meta.env.MODE` ou `import.meta.env.VITE_APP_MODE` pour détecter Tauri.

2. **Thème et configuration** :
   - Les préférences utilisateur (thème, langue, etc.) sont stockées dans le localStorage du webview.
   - Synchronisation possible avec un fichier local via les capacités Tauri (optionnel, post-v1).

3. **Navigation** :
   - Même routage que l'UI web (Vue Router).
   - Pas de barre d'adresse visible — navigation interne uniquement.

### 5.4 Capacités hôte (spécifiques desktop)

1. **Démarrer / arrêter le Core** (TQ-03, TRANCHÉE — DEC-T11 : sidecar Tauri) :
   - Lancer le Core comme processus enfant via Tauri (sidecar).
     - Utiliser `std::process::Command` pour démarrer `orbit start`.
     - Gérer le PID et permettre l'arrêt via `kill`.
     - Détecter la sortie du processus.
   - **Option 2** : Interagir avec un service système (systemd, launchd, etc.).
     - Détecter si le Core est géré par un service.
     - Utiliser des commandes systemd/launchd pour démarrer/arrêter.
   - **Implémentation v1** : Choisir l'Option 1 (sidecar) comme approche la plus portable.
   - **Documenter** : l'Option 2 peut être ajoutée ultérieurement.

2. **Ouvrir le home Orbit** :
   - Capacité Tauri pour ouvrir le répertoire `ORBIT_HOME` dans le gestionnaire de fichiers.
   - Utiliser `tauri::api::path::open` ou équivalent Tauri 2.

3. **Diagnostic local** :
   - Ouvrir les fichiers de logs (`<orbit-home>/logs/orbit.log`).
   - Ouvrir le répertoire des plugins.
   - Accès fichiers via les capacités Tauri (`tauri::api::fs`).

4. **Indicateur système / lancement au login** (PROPOSED, post-v1) :
   - Implémenter si Tauri 2 le supporte nativement.
   - Sinon, documenter comme amélioration future.

### 5.5 Build et packaging

1. **Build Tauri** :
   - `cargo tauri build` produit des binaires par plateforme (Windows, macOS, Linux).
   - Les assets du frontend sont embarqués dans le binaire.

2. **Versionnage indépendant** :
   - La version du client desktop suit SemVer 2.0.0.
   - Elle peut être différente de celle du Core (technology/09 §3).
   - Vérifier la compatibilité : le client doit fonctionner avec les versions du Core dans une plage définie.

3. **Mise à jour** (TQ-10, TRANCHÉE — DEC-T16 : manuelle en v1) :
   - Mise à jour manuelle en v1 : l'utilisateur télécharge la nouvelle version et la réinstalle.
   - L'auto-update Tauri (canal, signature des binaires) est reporté post-v1.

### 5.6 Intégration avec le Core

1. **Vérification de la compatibilité** :
   - Le client vérifie la version du Core via `/api/core/version`.
   - Afficher un avertissement si la version du Core est incompatible.
   - Utiliser les plages de compatibilité définies dans les manifestes (18).

2. **Gestion des erreurs** :
   - Connexion refusée (Core non démarré) → bandeau offline avec action de lancement.
   - Version incompatible → message clair avec suggestions.
   - Erreurs API → même gestion que l'UI web.

### 5.7 Documentation

1. **Documentation utilisateur** :
   - Installation du client desktop.
   - Configuration (port du Core, etc.).
   - Démarrage/arrêt du Core via le client.
   - Accès aux diagnostics locaux.

2. **Documentation développeurs** :
   - Structure du projet Tauri.
   - Build et packaging.
   - Ajout de nouvelles capacités hôte.

## 6. Contraintes techniques

- **Headless garanti** : le Core ne dépend **jamais** du client desktop (principe P4, technology/05 §2).
- **Frontière claire** : le client ne contient **pas** le moteur d'Orbit (technology/05 §2).
- **Pas de logique métier** : le client est une interface de contrôle, pas un participant actif (ARCH-001).
- **API commune** : toute action sur un Core en marche passe par l'API (DEC-T02).
- **Ne pas modifier `documentation/`** : toute correction nécessaire est signalée.
- **Sécurité** : les capacités Tauri (accès fichiers) sont strictement limitées au nécessaire.

## 7. Fichiers et composants concernés

```text
desktop/src-tauri/Cargo.toml           (dépendances Rust)
desktop/src-tauri/main.rs             (code Rust principal)
desktop/src-tauri/tauri.conf.json    (configuration Tauri)
desktop/src/                          (frontend partagé avec ui/)
desktop/src/main.ts                   (point d'entrée Tauri)
desktop/src-tauri/capabilities/       (capacités hôte Rust)
desktop/package.json                  (dépendances frontend desktop)
scripts/build-desktop.py             (script de build Tauri)
scripts/copy-ui-assets.sh            (copie des assets UI)
docs/DESKTOP.md                       (documentation client desktop)
```

## 8. Tests attendus

- **Build Tauri** : `cargo tauri build` produit un binaire fonctionnel.
- **Lancement** : le client démarre et affiche l'interface.
- **Connexion au Core** : avec Core démarré → connexion réussie, affichage normal.
- **Connexion au Core** : avec Core arrêté → bandeau offline + bouton de lancement.
- **Démarrage du Core** : bouton démarre le Core (sidecar) → connexion réussie.
- **Arrêt du Core** : via le client ou directement → détection et bandeau offline.
- **Capacités hôte** : ouvrir le home Orbit, ouvrir les logs, ouvrir les plugins.
- **Versionnage** : client et Core avec versions compatibles → fonctionnement normal.
- **Versionnage** : client et Core avec versions incompatibles → avertissement.

## 9. Critères d'acceptation

1. Le client desktop Tauri 2 peut être built pour au moins une plateforme (Linux, macOS, Windows).
2. Le client utilise le même code frontend que l'UI web.
3. Le client se connecte au Core local via loopback.
4. Le client gère l'absence du Core avec un bandeau offline et un bouton de lancement.
5. Le client peut démarrer le Core comme processus enfant (sidecar).
6. Les capacités hôte (ouvrir home, logs, plugins) fonctionnent.
7. Le client vérifie la compatibilité avec le Core.
8. La documentation est complète.
9. Aucun fichier de documentation modifié.
10. Le Core reste headless et indépendant du client.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, captures d'écran du client, tests exécutés et résultats, critères d'acceptation avec preuve, risques identifiés, limitations (ex: plateformes non testées).

- **VALIDATED** : client desktop fonctionnel, critères 1–10 vérifiés.
- **PARTIAL** : fonctionnalités partielles, restes listés (ex: auto-update non implémenté).
- **BLOCKED** : dépendances manquantes (Rust non disponible, DEC-T03 non VALIDATED).

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/technology/`, `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Le code du Core Python.
- Les tokens du design system (`tokens.json`).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le client desktop est **optionnel** — Orbit reste pleinement fonctionnel sans lui.
- La dépendance à Rust doit être **clairement documentée** comme optionnelle.
- Les webviews sont hétérogènes selon l'OS — tester sur au moins deux plateformes (ex: Linux + Windows ou macOS) pour valider la compatibilité visuelle.
- Le côté Rust doit être **strictement limité au shell** — aucune logique Orbit en Rust.
- La capacité de démarrage du Core (sidecar) peut nécessiter des permissions étendues sur certains systèmes — documenter les limitations.
- Si Tauri 2 n'est pas stable pour la production, envisager de rester sur Tauri 1 ou d'attendre une version plus mature — documenter la décision.
- La question TQ-03 (démarrage/arrêt du Core) est tranchée (DEC-T11) : implémenter le sidecar Tauri.
