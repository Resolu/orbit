# 08 — Installation et découverte des plugins

## 1. Principe (VALIDATED — DEC-V08, DEC-V09)

**Un plugin = un dossier dans `plugins/`.** L'installation consiste à copier ou déplacer ce dossier dans le répertoire des plugins (copie manuelle, `git clone`, téléchargement d'archive, drag-and-drop dans l'UI). La désinstallation consiste à arrêter proprement le plugin puis à ne plus charger son dossier. Aucun registre d'installation « hors sol » : le système de fichiers est la source de vérité de la présence, la base interne du Core est la source de vérité des états et autorisations.

```mermaid
sequenceDiagram
    participant FS as Système de fichiers
    participant W as InstallationWatcher
    participant L as PluginLoader
    participant PR as PluginRegistry
    participant LC as LifecycleManager
    participant U as Utilisateur

    Note over FS,U: Installation
    U->>FS: copie du dossier plugins/github-connector/
    FS->>W: événement créé (dossier complet)
    W->>W: anti-rebond (stabilité du dossier)
    W->>L: plugin.dir.appeared
    L->>L: lecture + validation manifeste (05§6)
    L->>PR: enregistrer (état Installed ou InstalledInvalid)
    L->>L: préparer les dépendances (§5)
    alt auto_activate = true (défaut)
        L->>LC: activate
        LC-->>U: plugin actif (notification)
    else auto_activate = false
        LC-->>U: plugin installé, en attente d'activation
    end
```

## 2. Détection automatique

### 2.1 Mécanisme

- **Watcher** sur `plugins/` (bibliothèque type `watchdog`, avec repli sur scrutation périodique pour les systèmes de fichiers ne supportant pas les événements — montages réseau).
- Événements normalisés émis par le watcher : `dir.appeared`, `dir.disappeared`, `dir.modified`, `dir.replaced`.
- **Anti-rebond (debounce)** : un événement n'est traité qu'après stabilisation du dossier (défaut : 2 s sans modification) — évite de traiter une copie à moitié finie (mandat §6 : pas de rechargement brutal pendant une opération en cours).
- **LC-009** : un changement concernant un plugin **en transition** est différé jusqu'à la fin de la transition (06§7).

### 2.2 Cas détectés

| Changement | Traitement |
|---|---|
| Apparition d'un dossier | Pipeline d'installation (§4) |
| Disparition d'un dossier | Désinstallation implicite (§6) |
| Modification du dossier (fichiers, manifeste) | Re-validation ; si le contenu effectif change → reload contrôlé (§7) |
| Remplacement (suppression + création rapide du même id) | Modélisé comme **mise à jour** : diff de version du manifeste (§7) |
| Dossier sans manifeste / partiel | Ignoré tant que non stabilisé ; ensuite `InstalledInvalid` avec cause |

## 3. Pipeline d'installation

```mermaid
flowchart LR
    A["Dossier détecté"] --> B{"manifeste\nvalide ?"}
    B -- non --> Z["InstalledInvalid\n(cause affichée)"]
    B -- oui --> C{"id unique ?"}
    C -- non --> Z
    C -- oui --> D{"compatible\norbit/sdk ?"}
    D -- non --> Z
    D -- oui --> E["Résolution des dépendances (§5)"]
    E -- échec --> Z
    E -- ok --> F["Registry : Installed"]
    F --> G{"auto_activate ?"}
    G -- oui --> H["Activate (06)"]
    G -- non --> I["En attente d'activation manuelle"]
```

Règles d'installation :

- **INSTALL-001 (MUST)** — Aucun code du plugin n'est exécuté avant la fin complète de la validation (05§6) et de la préparation des dépendances.
- **INSTALL-002 (MUST)** — Un dossier en cours de copie (incomplet, instable) n'est jamais considéré comme installé.
- **INSTALL-003 (MUST)** — L'installation n'écrit **jamais** dans le dossier du plugin hormis `.orbit/` (STRUCT-002) et, pour un venv, `.orbit/venv/`.

## 4. Le répertoire des plugins

- Emplacement : `<orbit-home>/plugins/` (02§3), surchargeable par `ORBIT_PLUGINS_DIR`.
- Un seul répertoire en v1 (pas de « plugin paths » multiples) : simplifie le watcher et le raisonnement sur les conflits d'id.
- Marqueur d'installation : `.orbit/install-state.json` (empreinte du dossier, date, version installée) permet de distinguer une **modification** d'un simple accès disque.

## 5. Dépendances à l'installation (sans Dependency Manager dans le Core — DEC-V05)

La gestion technique des dépendances est une **étape du pipeline d'installation**, pilotée par le manifeste ([05](05-plugin-manifest.md) §3), pas un composant Core permanent :

| Mode | Traitement |
|---|---|
| in-process | Les paquets `dependencies.packages` doivent être présents dans l'env partagé. L'installation les vérifie ; si absents et si l'utilisateur l'accepte, ils sont installés **dans l'environnement partagé** via `pip` (action d'installation, pas composant Core). Les conflits de versions avec le Core ou un autre plugin sont détectés ici et **bloquent l'installation** avec un rapport explicite (17§6). |
| subprocess | Un **venv dédié** `.orbit/venv/` est créé et alimenté depuis `requirements.txt`/`dependencies.packages`. Aucun conflit possible avec l'env partagé. La création du venv est idempotente et rejouable. |

L'exécution dans un venv impose le mode subprocess (DEC-V04) : deux versions d'une même bibliothèque ne peuvent pas coexister dans un interpréteur (mandat §3).

## 6. Désinstallation

```mermaid
sequenceDiagram
    participant U as Utilisateur
    participant PM as PluginManager
    participant LC as LifecycleManager
    participant PR as PluginRegistry
    participant SM as StorageManager
    participant FS as plugins/

    U->>PM: uninstall("github-connector", purge_data=false)
    PM->>LC: stop + unload (si actif)
    LC-->>PM: plugin arrêté et déchargé
    PM->>PR: retirer du registre (capabilities, grants suspendues)
    PM->>SM: conserver data/plugins/<id>/ (message explicite)
    PM->>FS: supprimer le dossier du plugin
    PM-->>U: désinstallé — données conservées
```

- La suppression du dossier par le watcher (sans passer par l'UI) déclenche la même logique : arrêt → retrait du registre → données conservées (état `UninstalledData`).
- Les autorisations (grants) du plugin sont **suspendues**, pas supprimées : une réinstallation peut les restaurer après confirmation (12§6).
- La purge des données est une action séparée, explicite, double-confirmation (LC-008, UX-005).

## 7. Mise à jour (remplacement de dossier)

```mermaid
sequenceDiagram
    participant W as Watcher
    participant L as PluginLoader
    participant LC as LifecycleManager

    W->>L: dir.replaced (id inchangé, version changée)
    L->>L: re-validation complète du manifeste
    alt en cours d'activité
        L->>LC: différer jusqu'à fin de transition (LC-009)
    end
    LC->>LC: stop gracieux (délai de grâce configurable)
    LC->>L: unload
    L->>L: re-load de la nouvelle version
    alt version ≤ version installée (downgrade)
        L-->>L: autorisé, warning journalisé
    end
    LC->>LC: activate (les grants d'autorisation sont conservées : même id)
```

- **UPDATE-001 (MUST)** — La mise à jour est atomique du point de vue des consommateurs : les capacités de l'ancienne version sont retirées, la nouvelle version s'enregistre, et entre les deux les consommateurs voient `CapabilityUnavailable`.
- **UPDATE-002 (MUST)** — Un downgrade de version est journalisé et visible dans l'UI.
- **UPDATE-003 (SHOULD)** — Les migrations de données sont de la responsabilité du plugin (hooks de migration déclarés au manifeste en v2 si besoin ; en v1, le plugin gère ses données dans Initialize).

## 8. Scénarios d'erreur

| Scénario | Résultat |
|---|---|
| Dossier copié partiellement (copie en cours) | Ignoré (anti-rebond) puis validé normalement |
| Manifeste corrompu | `InstalledInvalid`, cause affichée, activable après correction du dossier |
| Deux dossiers, même `id` | Le premier enregistré gagne ; le second est rejeté avec cause « identifiant en conflit » |
| Dépendance pip en conflit avec le Core | Installation bloquée, rapport de conflit affiché (17§6) |
| Dossier supprimé pendant que le plugin est actif | Stop forcé rapide, retrait du registre, `UninstalledData` |
| Dossier modifié pendant une transition | Événement différé (LC-009), appliqué après la transition |
| Dossier remplacé par une version incompatible avec Orbit | Stop de l'ancienne version, nouvel état `InstalledInvalid` (cause : compatibilité) — l'utilisateur voit pourquoi |

## 9. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| INSTALL-001 | Aucune exécution de code avant validation complète | MUST | PROPOSED |
| INSTALL-002 | Dossier instable jamais considéré installé | MUST | PROPOSED |
| INSTALL-003 | Le Core n'écrit dans le dossier que sous `.orbit/` | MUST | PROPOSED |
| UPDATE-001 | Mise à jour atomique vue des consommateurs | MUST | PROPOSED |
| UPDATE-002 | Downgrade journalisé et visible | MUST | PROPOSED |
| UPDATE-003 | Migrations de données : responsabilité du plugin | SHOULD | PROPOSED |
| LC-008 | Désinstallation conserve les données | MUST | VALIDATED |
