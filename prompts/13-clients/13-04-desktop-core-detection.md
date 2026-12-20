# PROMPT 13-04 — Desktop : découverte robuste du Core et détection d'un Core déjà joignable

| | |
|---|---|
| **Identifiant** | 13-04 |
| **Phase** | 13 — Clients optionnels et déploiement |
| **Ordre** | Post-13-02 (ajout validé sur demande du commanditaire, 2026-12-19) |
| **Prérequis** | 13-02 VALIDATED ou infrastructure desktop 13-02 livrée (code Tauri + UI) · 04-04 VALIDATED · 13-01 VALIDATED |
| **Statut** | À faire |

## 1. Rappel du contexte projet

Le client desktop Orbit (Tauri 2, DEC-T03) est un shell optionnel autour de l'UI web partagée. Il démarre/arrête le Core local via un sidecar (`orbit start/stop`, DEC-T11) et lit la configuration/token locaux (`ORBIT_HOME`). Le Core reste headless (P4) et toute action sur un Core en marche passe par l'API commune (DEC-T02). Le démarrage échoue actuellement quand `orbit` n'est pas sur le `PATH` ; de plus, le bouton Start est piloté par le seul processus enfant géré par la session desktop, pas par la disponibilité réelle du Core.

## 2. Objectif

Rendre le démarrage desktop robuste (résolution du binaire Core par défaut + chemins stables) et améliorer l'UX : si un Core est déjà joignable sur l'endpoint configuré, ne pas proposer Start ; ne proposer Stop que pour un Core démarré par cette session desktop.

## 3. Prérequis à vérifier

- Le code desktop existe : `desktop/src-tauri/src/core_process.rs`, `ui/src/components/DesktopCoreControl.vue`, `ui/src/services/desktop-host.ts`.
- 04-04 VALIDATED : endpoint de santé `/api/core/health` disponible.
- 13-01 VALIDATED : bootstrap/runtime API de l'UI en place.
- La modification ne doit pas exiger une toolchain Rust pour les tests frontend ; les tests Rust sont requis si la toolchain est disponible, sinon la compilation Tauri reste BLOCKED (comme 13-02) mais les changements doivent être couverts par tests unitaires Rust (`cargo test`) quand possible / tests UI.

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `docs/DESKTOP.md` — comportement actuel documenté.
- `desktop/src-tauri/src/core_process.rs` — résolution binaire et sidecar.
- `desktop/src-tauri/src/paths.rs` — résolution `ORBIT_HOME`.
- `desktop/src-tauri/src/connection.rs` — endpoint Core.
- `ui/src/components/DesktopCoreControl.vue` — barre hôte.
- `ui/src/services/desktop-host.ts` — pont IPC.
- `ui/src/services/health.ts` / `ui/src/services/api-base.ts` — endpoint de santé et base API.
- `documentation/technology/05-desktop-client.md` (lecture seule).
- `documentation/technology/07-client-server-communication.md` (lecture seule).

## 5. Tâches à réaliser

### 5.1 Résolution robuste du binaire Core (Rust)

1. Faire évoluer `core_binary()` / la résolution de commande dans `desktop/src-tauri/src/core_process.rs` :
   - ordre de résolution :
     1. `ORBIT_CORE_BIN` si défini et non vide (comportement actuel, priorité maximale) ;
     2. `orbit` résolu via le `PATH` ;
     3. chemins absolus connus existants (candidats raisonnables selon l'OS), au minimum Linux : `/usr/bin/orbit`, `/usr/local/bin/orbit`, `/opt/orbit/bin/orbit`, `$HOME/.local/bin/orbit` ;
   - ne sélectionner un candidat de chemin que s'il existe et est exécutable (ou au moins un fichier existant ; sur Unix vérifier le bit exécutable) ;
   - conserver `orbit` comme commande par défaut si rien n'est trouvé, mais le message d'erreur doit lister les chemins tentés et rappeler `ORBIT_CORE_BIN`.

2. Utiliser la même résolution pour `start_core` et `stop_core`.

3. Ajouter des tests Rust unitaires (`#[cfg(test)]`) pour la logique de sélection (avec répertoires temporaires / variables d'env), sans dépendre d'un vrai Core.

4. Ne pas introduire de logique métier Orbit en Rust (ARCH-001).

### 5.2 Détection d'un Core déjà joignable (UI)

5. Dans la barre desktop (`DesktopCoreControl.vue`) distinguer trois états :
   - **géré par cette session** (`core_status.running === true`) : afficher « running (managed) », afficher Stop, ne pas afficher Start ;
   - **joignable mais non géré** (sonde HTTP succès sur l'endpoint Core configuré, ex. `GET /api/core/health` ou `/version`) : afficher « running (external/available) », **ne pas afficher Start**, ne pas afficher Stop destructif (ou afficher une action neutre désactivée/explicative) ;
   - **non joignable** : afficher Stop/Start selon l'état local, avec Start visible.

6. La sonde doit utiliser l'endpoint/config déjà résolus par le frontend (`coreApiBase()` / `healthEndpoint()`), inclure le token si nécessaire, et traiter les erreurs réseau comme « non joignable » (pas de crash).
7. Le polling existant doit rafraîchir cet état (processus + joignabilité) sans spammer ; conserver un intervalle raisonnable.
8. Au succès de Start (sidecar), conserver le comportement actuel (refresh + compatibilité).
9. Ne pas arrêter automatiquement un Core externe. Le bouton Stop ne doit agir que sur le sidecar géré par la session.

### 5.3 API/IPC (si nécessaire)

10. Si l'implémentation frontend suffit (recommandé), ne pas ajouter de commande Tauri inutile. Si une commande Tauri est ajoutée (ex. résolution binaire exposée pour diagnostic), la typer dans `desktop-host.ts` et la documenter.

### 5.4 Documentation et messages

11. Mettre à jour `docs/DESKTOP.md` :
   - résolution du binaire (`ORBIT_CORE_BIN` > PATH > chemins connus) ;
   - comportement quand un Core externe est déjà en cours ;
   - note sur les sessions graphiques (`~/.bashrc` insuffisant) et solutions propres (lien `~/.local/bin/orbit`, `ORBIT_CORE_BIN` dans le lanceur).
12. Mettre à jour les chaînes i18n (`ui/src/i18n/en.ts` et locales concernées si présentes) pour le nouvel état (« Core already running », « managed by this app » / « external »).

## 6. Contraintes techniques

- **DEC-T02** : toute action sur un Core en marche passe par l'API commune ; le sidecar ne fait que start/stop local.
- **P4/ARCH-001** : pas de logique métier Orbit en Rust.
- Ne pas exposer de token/secret dans les messages UI.
- Le comportement web (non desktop) ne doit pas changer.
- Pas de régression du mode desktop existant (démarrage sidecar, compatibilité, open home/logs/plugins).
- Ne pas modifier `documentation/`.

## 7. Fichiers et composants concernés

```text
desktop/src-tauri/src/core_process.rs   (résolution binaire + tests)
desktop/src-tauri/src/lib.rs             (si nouvelle commande)
ui/src/components/DesktopCoreControl.vue (états start/stop/reachable)
ui/src/services/desktop-host.ts          (si nouvelle commande/typage)
ui/src/services/health.ts                (réutilisation sonde, si utile)
ui/src/i18n/en.ts                        (chaînes)
docs/DESKTOP.md                          (doc)
ui/tests/desktop-core-control.spec.ts    (mise à jour)
desktop/src-tauri/src/*.rs tests         (unitaires)
```

## 8. Tests attendus

- UI (Vitest) : Start caché quand le Core est joignable mais non géré ; Start visible quand non joignable ; Stop visible seulement quand géré par la session ; erreur de sonde => état non joignable sans crash.
- Rust : tests unitaires de résolution du binaire (env var prioritaire, PATH/fallback, chemins connus, message d'erreur listant les candidats).
- `cd ui && npm run test -- --run` vert (au moins la suite desktop ciblée ; idéalement suite UI).
- `cd ui && npm run typecheck` et `npm run lint` verts.
- `scripts/run-tests.sh lint` vert.
- Build/`cargo test` desktop si toolchain Rust disponible ; sinon signaler BLOCKED compilation comme 13-02 (ne pas prétendre un build).

## 9. Critères d'acceptation

1. Le desktop trouve `orbit` via `ORBIT_CORE_BIN`, puis PATH, puis chemins stables connus.
2. Le message d'erreur de démarrage reste actionnable et cite les candidats/`ORBIT_CORE_BIN`.
3. Quand un Core est déjà joignable sur l'endpoint configuré, le bouton Start n'est pas affiché.
4. Stop n'est proposé que pour un Core démarré par la session desktop.
5. Aucun changement de comportement en mode web.
6. Tests UI/Rust ajoutés ou mis à jour passent dans les environnements disponibles.
7. `docs/DESKTOP.md` est à jour.
8. Aucune modification de `documentation/`.

## 10. Validation humaine

Le compte rendu doit contenir : statut, fichiers, logique d'état (tableau managed/reachable -> UI), tests exécutés avec résultats exacts, résultat `cargo test`/build si disponible, captures/logs si possible.

- **VALIDATED** : AC 1–8 vérifiés.
- **PARTIAL** : UI couverte mais compilation Tauri non rejouée faute d'environnement (à signaler explicitement).
- **BLOCKED** : impossibilité de sonder l'endpoint de façon fiable avec l'auth existante.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/`.
- Le Core Python (sauf nécessité explicite impossible ici).
- Les contrats API existants.
- Le comportement web non desktop.

## 12. Livrables et points de vigilance

- Livrables : code Rust + UI + tests + doc listés en section 7.
- Vigilance : ne pas confondre « joignable » et « géré par le client » (un Core systemd/manuel ne doit pas être stoppé par le bouton Stop du sidecar).
- Vigilance : la sonde santé est authentifiée ; réutiliser le mécanisme de token desktop existant.
- Vigilance : au démarrage sidecar, l'API peut mettre quelques secondes à répondre — garder un état transitoire propre.
- Vigilance : sur macOS/Windows les chemins par défaut diffèrent ; ne pas casser Linux, documenter les limites.
