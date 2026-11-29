# PROMPT 02-05 — Détection et pipeline d'installation

| | |
|---|---|
| **Identifiant** | 02-05 |
| **Phase** | 02 — Plugin System |
| **Ordre** | 14 / 51 |
| **Prérequis** | 00-03 VALIDATED · 02-04 VALIDATED · décisions de `prompts/reports/decisions-journal.md` disponibles (OQ-03, OQ-08) |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) où **un plugin = un dossier dans `plugins/`** (DEC-V08) et les changements du répertoire sont détectés automatiquement (DEC-V09) : apparition, disparition, modification, remplacement. Le système de fichiers est la source de vérité de la présence ; la base interne du Core est celle des états. Règles clés : un dossier en cours de copie n'est jamais considéré installé (INSTALL-002, anti-rebond 2 s), un changement de dossier pendant une transition est différé (LC-009), l'installation n'écrit dans le dossier que sous `.orbit/` (INSTALL-003), et aucune exécution de code n'a lieu avant validation complète (INSTALL-001). La gestion des dépendances est une **étape du pipeline**, pas un composant Core (DEC-V05) ; un conflit en environnement partagé bloque l'installation avec un rapport (RT-005).

## 2. Objectif

Implémenter l'`InstallationWatcher` (détection, normalisation, anti-rebond, différment pendant transitions) et le pipeline d'installation complet : validation, dépendances, enregistrement, auto-activation, désinstallation (dossier supprimé) et mise à jour par remplacement.

## 3. Prérequis à vérifier

- Les prompts **00-03**, **01-06**, **02-01** à **02-04** sont VALIDATED : manifeste/validations, PluginRegistry, PluginLoader et LifecycleManager opérationnels.
- `prompts/reports/decisions-journal.md` : **OQ-03** (format de distribution — v1 : dossier brut ; l'import d'archive n'est pas dans ce prompt) et **OQ-08** (hot-reload — recommandation (a) : reload = stop gracieux → unload → reload complet) portent un statut explicite.

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/08-plugin-installation.md` — **intégralement** : §1 (principe), §2 (détection : watcher, événements normalisés, anti-rebond, LC-009), §3 (pipeline d'installation et règles INSTALL-001..003), §4 (répertoire des plugins, marqueur `.orbit/install-state.json`), §5 (dépendances : vérification env partagé, conflits bloquants, venv), §6 (désinstallation), §7 (mise à jour par remplacement, UPDATE-001..003), §8 (**scénarios d'erreur** — référence des tests), §9 (règles).
- `documentation/architecture/06-plugin-lifecycle.md` — §7 (automatismes : mise à jour de dossier jamais pendant une transition), §2 (états concernés : `UninstalledData`, `InstalledInvalid`).
- `documentation/architecture/09-runtime-and-dependencies.md` — §5 (modèle hybride des dépendances), §9 (RT-005).
- `documentation/architecture/17-security.md` — §6 (risques liés aux dépendances : rapport explicite des paquets, empreinte journalisée).
- `prompts/reports/development-conventions.md` — conventions de tests.

## 5. Tâches à réaliser

1. **`InstallationWatcher`** : surveillance de `<orbit-home>/plugins/` (ou `ORBIT_PLUGINS_DIR`) avec `watchdog` et **repli sur scrutation périodique** (systèmes de fichiers sans événements — montages réseau) ; événements normalisés `dir.appeared`, `dir.disappeared`, `dir.modified`, `dir.replaced` ; le repli est testable (mêmes scénarios sur les deux modes).
2. **Anti-rebond (INSTALL-002)** : un événement n'est traité qu'après stabilisation du dossier (défaut 2 s sans modification, configurable) ; un dossier copié partiellement n'est jamais considéré installé ; le marqueur d'installation `.orbit/install-state.json` (empreinte du dossier, date, version) distingue une modification effective d'un simple accès disque (INSTALL-003 : seule écriture du Core dans le dossier).
3. **Différment pendant transition (LC-009)** : un événement concernant un plugin en transition est différé jusqu'à la fin de la transition (le LifecycleManager de 02-04 expose l'état « transition en cours ») ; les événements différés sont ensuite traités dans l'ordre, avec re-évaluation (un événement obsolète est recalculé).
4. **Pipeline d'installation (arch. 08 §3)** : dossier détecté → validation manifeste (02-01) → unicité d'id (02-02) → compatibilité orbit/sdk → résolution des dépendances → enregistrement (`Installed` ou `InstalledInvalid` avec cause) → si `auto_activate` (défaut activé, surchargeable par plugin, configuration de 01-04) : activate via le LifecycleManager (02-04) ; sinon : en attente d'activation manuelle.
5. **Dépendances en env partagé (arch. 08 §5, RT-005)** : pour les plugins in-process, **vérification** de la présence et des versions des paquets `dependencies.packages` dans l'environnement partagé (introspection, pas d'installation) ; conflit de version avec le Core ou un autre plugin → **installation bloquée avec rapport explicite** (paquet, version requise, version présente, plugin concerné — RT-005) ; l'**installation effective des paquets dans l'env partagé** (action utilisateur d'acceptation, rapport préalable — SEC-005) est **différée à l'arrivée de l'UI d'administration (phase 04)** : livrer ici la vérification et le rapport, avec un point d'extension clairement identifié. L'étape de **création du venv** (mode subprocess) est prévue dans le pipeline comme étape interfaçable mais **non branchée** — elle sera câblée par le prompt 03-05 (RuntimeManager).
6. **Désinstallation (arch. 08 §6)** : suppression du dossier détectée par le watcher OU `uninstall` demandé → si actif : stop + unload via le LifecycleManager → retrait du registre (grants suspendues — la structure des grants arrive en phase 05, prévoir l'ancrage) → **données conservées** (`data/plugins/<id>/` intact, LC-008/DATA-001), état `UninstalledData` ; purge explicite = action séparée via le StorageManager (01-06), hors automatisme.
7. **Mise à jour par remplacement (arch. 08 §7)** : `dir.replaced` (id inchangé, version changée) → re-validation complète → si actif : stop gracieux (délai de grâce configurable) → unload → re-load de la nouvelle version → activate ; **UPDATE-001** : atomicité vue des consommateurs (entre les deux, les capacités apparaissent indisponibles) ; **UPDATE-002** : downgrade autorisé mais journalisé (warning) et visible dans le résumé ; `dir.modified` sans changement effectif de contenu → re-validation simple sans reload.
8. **INSTALL-003** : vérifier par test que le pipeline n'écrit dans le dossier du plugin que sous `.orbit/`.
9. **Intégration** : le watcher s'enregistre dans le registre de services (démarré après le LifecycleManager, conformément à la séquence de démarrage arch. 02 §4.1) ; au démarrage d'Orbit, un **inventaire initial** des dossiers présents est déclenché (même pipeline, sans événement FS).

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est signalée, jamais appliquée.
- **Modifications imprévues** : toute modification d'un composant des phases 01–02 suit la procédure : expliquer, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- **Git** : état vérifié avant modification ; **aucun commit ni push automatique**.
- INSTALL-001 (pas de code avant validation), INSTALL-002 (anti-rebond), INSTALL-003 (écriture sous `.orbit/` uniquement), UPDATE-001/002, LC-008/DATA-001 (données conservées), LC-009 (différment), RT-005 (conflits bloquants avec rapport), DEC-V08/DEC-V09, SEC-005 (rapport d'installation explicite).
- Un seul répertoire de plugins en v1 (arch. 08 §4) : pas de « plugin paths » multiples.
- Ne pas implémenter : l'installation effective de paquets pip avec acceptation utilisateur (phase 04), les venvs (03-05), les grants et leur suspension (05-01), l'UI.

## 7. Fichiers et composants concernés

```text
core/…/plugins/installation/
├── watcher.py       (InstallationWatcher : watchdog + repli scrutation, normalisation)
├── debounce.py      (anti-rebond 2 s, stabilité du dossier, marqueur .orbit/)
├── pipeline.py      (pipeline d'installation : validation → dépendances → registry → activate)
├── dependencies.py  (vérification env partagé, rapport de conflits RT-005, ancre venv)
└── update.py        (remplacement, UPDATE-001/002, downgrade journalisé)
tests/unit/…         (debounce, normalisation, rapport de conflits)
tests/integration/…  (scénarios de arch. 08 §8 sur répertoire plugins temporaire)
```

## 8. Tests attendus

Tests d'intégration reproduisant **le tableau des scénarios de arch. 08 §8** (répertoires temporaires, délais d'anti-rebond réduits par configuration de test) :

- **Dossier copié partiellement** : écritures échelonnées → ignoré pendant l'instabilité (INSTALL-002), puis traité normalement une fois stable.
- **Manifeste corrompu** → `InstalledInvalid` avec cause affichée ; correction du dossier → `Installed`.
- **Deux dossiers, même id** → le premier enregistré gagne, le second rejeté « identifiant en conflit ».
- **Dépendance en conflit avec le Core** (paquet factice déjà présent à une version incompatible) → installation bloquée avec rapport explicite (RT-005).
- **Dossier supprimé pendant que le plugin est actif** → stop (forcé si nécessaire) rapide, retrait du registre, données conservées, `UninstalledData`.
- **Dossier modifié pendant une transition** → événement différé (LC-009), appliqué après la fin de la transition.
- **Remplacement par une version incompatible avec Orbit** → stop de l'ancienne version, `InstalledInvalid` (cause : compatibilité).
- **Mise à jour nominal** : remplacement v1 → v2 actif → UPDATE-001 vérifié (période d'indisponibilité visible, pas de demi-état) ; **downgrade** v2 → v1 → warning journalisé (UPDATE-002).
- **Repli scrutation** : les scénarios ci-dessus rejoués avec l'observateur par scrutation (mêmes résultats).
- **Cas d'échec** : installation qui écrit hors `.orbit/` → détectée par test (INSTALL-003) ; disparition et réapparition rapides du même id → séquence désinstallation/installation cohérente sans état fantôme.

## 9. Critères d'acceptation

1. L'`InstallationWatcher` détecte apparition, disparition, modification et remplacement avec les deux modes d'observation (watchdog et scrutation), testés.
2. L'anti-rebond (2 s, configurable) empêche tout traitement d'un dossier instable (INSTALL-002, testé).
3. Un événement concernant un plugin en transition est différé jusqu'à la fin de la transition (LC-009, testé).
4. Le pipeline complet (08 §3) est opérationnel : validation, unicité, compatibilité, dépendances, registre, auto-activation.
5. Un conflit de dépendance en env partagé bloque l'installation avec un rapport explicite (RT-005, testé) ; l'installation effective de paquets est laissée à la phase 04 avec un point d'extension identifié.
6. La désinstallation conserve les données (`UninstalledData`) et la purge reste une action séparée (LC-008/DATA-001).
7. La mise à jour par remplacement respecte UPDATE-001 (atomicité) et UPDATE-002 (downgrade journalisé).
8. Le Core n'écrit dans les dossiers de plugins que sous `.orbit/` (INSTALL-003, testé).
9. Commande unique verte ; aucune documentation modifiée ; aucun commit ni push.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés/supprimés, composants concernés, tests exécutés et résultats (tableau de arch. 08 §8, scénario par scénario), critères d'acceptation avec preuve, risques identifiés, décisions nécessitant une intervention humaine (ex. ancre de l'étape venv, forme du point d'extension pour l'installation de paquets).

- **VALIDATED** : watcher et pipeline conformes à arch. 08, scénarios d'erreur couverts.
- **PARTIAL** : travail partiel, restes listés.
- **BLOCKED** : prérequis manquant ou décision OQ-03/OQ-08 contestée.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Les composants 01-* et 02-01..02-04 hors points de branchement nécessaires (procédure « modifications imprévues » sinon).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- L'anti-rebond et le différment (LC-009) interagissent : un dossier modifié pendant une transition puis de nouveau modifié après doit produire un seul traitement cohérent, pas deux.
- Le marqueur `.orbit/install-state.json` est la seule écriture du Core dans le dossier : tout autre fichier généré (venv futur inclus) doit rester sous `.orbit/` (INSTALL-003).
- La vérification des dépendances ne doit jamais installer ni modifier l'environnement partagé dans ce prompt : l'installation de paquets est une action utilisateur future (SEC-005, phase 04).
- La disparition du dossier pendant une **transition** (activate en cours) a priorité sur la transition : la table de arch. 06 §6 prévoit l'annulation — à tester.
- Les délais d'anti-rebond doivent être configurables en test (2 s par défaut en production) sinon la suite de tests deviendra insoutenable.
