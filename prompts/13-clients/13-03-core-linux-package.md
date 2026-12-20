# PROMPT 13-03 — Paquet Linux du Core (.deb) et chemin d'installation stable

| | |
|---|---|
| **Identifiant** | 13-03 |
| **Phase** | 13 — Clients optionnels et déploiement |
| **Ordre** | Post-13-02 (ajout validé sur demande du commanditaire, 2026-12-19) |
| **Prérequis** | 13-01 VALIDATED · 01-01 VALIDATED |
| **Statut** | À faire |

## 1. Rappel du contexte projet

Orbit est un Core Python **headless** (P4) : il s'installe et tourne sans interface graphique. Le build existant (13-01) produit des wheels `orbit-core` et `orbit-sdk` installables dans un virtualenv (`scripts/build-core.sh`, `scripts/deploy-local.sh`). Le client desktop Tauri (13-02) peut démarrer le Core local via `orbit start` (sidecar, DEC-T11) mais échoue si `orbit` n'est pas sur le `PATH` (`ORBIT_CORE_BIN` est le contournement actuel). Aucun code de ce prompt ne doit ajouter de logique métier au Core (ARCH-001) ni rendre le Core dépendant du client desktop.

## 2. Objectif

Fournir un paquet Linux `.deb` installant la commande `orbit` à un chemin stable, afin qu'une installation locale soit découvrable par le client desktop et par le shell système, sans exposer le `bin/` complet d'un venv de dépôt dans le `PATH` global de l'utilisateur.

## 3. Prérequis à vérifier

- **13-01 VALIDATED** : `scripts/build-core.sh` produit `dist/core/*.whl` et `dist/sdk/*.whl`.
- **01-01 VALIDATED** : structure du paquet Core (`core/pyproject.toml`, entrée CLI `orbit`).
- `dpkg-deb` disponible sur la machine de build (outillage Debian/Ubuntu) ; sinon la génération du `.deb` est BLOCKED mais le script doit échouer proprement avec un message explicite.
- Le dépôt contient `core/pyproject.toml` (source de la version).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `BUILD.md` — build/déploiement existant.
- `docs/DESKTOP.md` — résolution du binaire Core (`ORBIT_CORE_BIN`).
- `documentation/technology/09-build-and-deployment.md` — invariants de build/déploiement (lecture seule, ne pas modifier).
- `scripts/build-core.sh`, `scripts/deploy-local.sh` — flux de build/install existant.
- `core/pyproject.toml`, `sdk/pyproject.toml` — versions et dépendances.
- `desktop/src-tauri/src/core_process.rs` — résolution actuelle du binaire Core.

## 5. Tâches à réaliser

### 5.1 Script de build du paquet

1. Créer `scripts/build-core-deb.sh` (bash, `set -euo pipefail`) :
   - construit d'abord les wheels si absents (ou appelle `scripts/build-core.sh`) ;
   - lit la version depuis `core/pyproject.toml` (source unique, SemVer) ;
   - produit `dist/packages/orbit-core_<version>_all.deb` (ou architecture adaptée) ;
   - supporte `--check` : valide la présence des wheels/outils (`dpkg-deb`, `python3`) et affiche ce qui manque sans produire de paquet ;
   - échoue proprement si `dpkg-deb` est absent (`exit 3` avec message clair, comme `build-desktop.py`).

2. Layout du paquet (recommandé, équivalent accepté s'il respecte les contraintes) :
   - `/usr/share/orbit/wheels/` : wheels `orbit-core` et `orbit-sdk` (et métadonnées minimales utiles) ;
   - `/usr/lib/orbit/` ou `/opt/orbit/` : emplacement du venv applicatif créé à l'installation ;
   - `/usr/bin/orbit` : lien stable vers le binaire du venv (`/opt/orbit/bin/orbit` ou équivalent) ;
   - métadonnées Debian : `DEBIAN/control` (Package `orbit-core`, Version, Architecture, Depends `python3 (>= 3.12)`, Maintainer/Description sobres), `DEBIAN/postinst`, `DEBIAN/prerm`.

3. `postinst` (root, non interactif) :
   - crée le venv (`python3 -m venv /opt/orbit`) s'il n'existe pas ;
   - installe/upgrade les wheels embarqués avec le `pip` du venv ;
   - ne touche jamais `~/.orbit` ni les données utilisateur (P4, données utilisateur hors paquet) ;
   - échoue avec message clair si Python 3.12+ est absent.

4. `prerm`/`postrm` :
   - supprime uniquement le venv/lien gérés par le paquet ;
   - ne supprime jamais `ORBIT_HOME`, la config, les logs, les plugins ou les données utilisateur.

### 5.2 Contrat de chemin

5. Le paquet doit garantir que `orbit` est résoluble par l'un de ces chemins stables après installation :
   - `/usr/bin/orbit` (prioritaire)
   - `/opt/orbit/bin/orbit` (chemin réel du venv)
   Documenter le chemin canonique dans `BUILD.md`.

6. Le client desktop (13-04) pourra s'appuyer sur ces chemins ; ce prompt ne modifie pas le desktop au-delà de la documentation si nécessaire.

### 5.3 Documentation

7. Mettre à jour `BUILD.md` (section packaging Core Linux) : commande de build, prérequis, installation (`sudo dpkg -i ...`), mise à jour, désinstallation, et rappel que les données `~/.orbit` ne sont pas supprimées.
8. Si pertinent, ajouter une note courte dans `docs/DESKTOP.md` sur le chemin par défaut après installation du paquet.

## 6. Contraintes techniques

- **Aucune logique métier** et aucun changement du comportement runtime du Core (packaging uniquement).
- Ne pas supprimer ni modifier les données utilisateur (`ORBIT_HOME`).
- Le paquet n'installe pas de service systemd/launchd par défaut (hors périmètre ; décision explicite à documenter).
- Pas de dépendance au client desktop.
- Scripts idempotents ; sortie claire ; pas d'installation d'outils système sans confirmation.
- Le build doit rester reproductible autant que possible (version issue du pyproject, pas de valeur aléatoire).
- Ne pas modifier `documentation/`.

## 7. Fichiers et composants concernés

```text
scripts/build-core-deb.sh              (nouveau)
scripts/lib/ ou scripts/deb/           (optionnel : fragments control/postinst/prerm)
dist/packages/orbit-core_<ver>_all.deb (artefact généré, non versionné)
BUILD.md                               (mise à jour)
docs/DESKTOP.md                        (note de chemin, si nécessaire)
tests/unit/test_build_core_deb.py      (validation du script/layout en --check / dry-run)
```

## 8. Tests attendus

- `bash -n scripts/build-core-deb.sh` passe.
- `scripts/build-core-deb.sh --check` retourne 0 quand les prérequis sont présents, ou un message/exit code explicite quand `dpkg-deb` manque.
- Test unitaire Python : le script existe, est exécutable, déclare les chemins stables et le layout attendu (vérification statique, sans exiger `dpkg-deb`).
- Sur une machine avec `dpkg-deb` : le `.deb` est produit, `dpkg-deb --contents` montre `/usr/bin/orbit` et les wheels.
- Installation testée dans un environnement jetable (conteneur/VM) : `orbit --help` fonctionne, `/usr/bin/orbit --help` fonctionne, aucune écriture dans un HOME utilisateur existant.
- `scripts/run-tests.sh lint` reste vert.

## 9. Critères d'acceptation

1. Un script de build `.deb` existe et documente ses prérequis.
2. Le paquet installe `orbit` à un chemin stable (`/usr/bin/orbit` et/ou `/opt/orbit/bin/orbit`).
3. L'installation n'altère pas les données utilisateur Orbit.
4. Le build échoue proprement quand `dpkg-deb`/Python est absent.
5. `BUILD.md` décrit le build/install/upgrade/uninstall.
6. Les tests ajoutés passent ; le lint passe.
7. Aucune modification de `documentation/`.

## 10. Validation humaine

Le compte rendu doit contenir : statut, fichiers, commande(s) exécutées, contenu du paquet (`dpkg-deb --contents`), résultat d'installation testée (ou BLOCKED environnement), limites (distro/Python 3.12, absence de service systemd, signature du paquet non traitée).

- **VALIDATED** : AC 1–7 vérifiés (ou BLOCKED uniquement sur l'exécution réelle du packaging si l'outil manque, avec script/tests statiques verts).
- **PARTIAL** : script présent mais paquet non testé en installation réelle.
- **BLOCKED** : impossibilité de produire un layout cohérent avec les wheels existants.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/`.
- Le comportement runtime du Core, l'API, les contrats SDK.
- Les données utilisateur (`~/.orbit`).
- `prompts/README.md` hors mise à jour de statut faite par l'orchestrateur.

## 12. Livrables et points de vigilance

- Livrables : `scripts/build-core-deb.sh`, éventuels fragments `DEBIAN/*`, tests, mise à jour `BUILD.md` (+ note `docs/DESKTOP.md` si nécessaire).
- Vigilance : les venvs contiennent des chemins absolus ; préférer l'installation des wheels par `postinst` dans un venv créé sur la machine cible, ou vérifier explicitement la relocatabilité.
- Vigilance : ne pas embarquer de secrets/tokens ; n'inclure que les wheels et métadonnées.
- Vigilance : la dépendance `python3 >= 3.12` peut ne pas être satisfaite sur toutes les distros ; le message d'échec doit être explicite.
- Vigilance : la désinstallation ne doit jamais supprimer `ORBIT_HOME`.
