# 06 — Cycle de vie des plugins

## 1. États des plugins

### 1.1 États persistants (visibles par l'utilisateur)

| État | Signification | Présence dans `plugins/` | Données présentes |
|---|---|---|---|
| `Absent` | Le plugin n'existe pas pour Orbit | non | non |
| `Installed` | Dossier validé, enregistré, **non chargé** | oui | oui |
| `InstalledInvalid` | Dossier présent mais manifeste/structure invalides | oui | oui |
| `Disabled` | Installé, activable, volontairement à l'arrêt (état durable) | oui | oui |
| `Active` | En service : capacités exposées, API répond, événements publiés | oui | oui |
| `Paused` | En pause : travail utile suspendu, capacités indisponibles (`CapabilityUnavailable`, 11§6), ressources conservées ; reprise par Resume | oui | oui |
| `UninstalledData` | Dossier supprimé, données conservées (DEC-V17) | non | oui |

### 1.2 États transitoires et d'échec

| État | Signification |
|---|---|
| `Loading` | Initialize en cours |
| `Starting` | Start en cours |
| `Stopping` | Stop en cours |
| `Pausing` / `Resuming` | Transitions Pause/Resume en cours |
| `Unloading` | Déchargement du module en cours |
| `Failed` | Dernière transition en échec ; cause conservée ; état stable jusqu'à action (retry, désactivation, désinstallation) |
| `Degraded` | Actif avec des capacités en échec (health check en erreur, 16) |

Les états transitoires ont tous un **timeout** ; à l'expiration, la transition échoue et le plugin passe en `Failed` (sauf compensation réussie, §6).

### 1.3 Distinctions demandées par le mandat

| Notion | État résultat | Code du plugin | Données | Dossier |
|---|---|---|---|---|
| **Désactiver** (disable) | `Disabled` | Non chargé (déchargé après Stop) | conservées | conservé |
| **Arrêter** (stop) | retour vers `Installed` (ou reste `Active`→`Stopping`→`Installed`) | Non exécuté | conservées | conservé |
| **Décharger** (unload) | `Installed`/`Disabled` | Module retiré de la mémoire | conservées | conservé |
| **Désinstaller** (uninstall) | `Absent` | — | conservées par défaut ; purge explicite possible | supprimé |

Nuance *disable vs stop* : **Stop** est une opération de cycle de vie (le plugin revient à un état chargeable) ; **Désactiver** est une décision d'administration persistée (le plugin ne sera pas redémarré automatiquement, même après redémarrage d'Orbit ou réapparition du dossier). Stop est transitoire, Disable est un état durable.

Nuance *installé vs activé* (DEC-V10) : un plugin installé est connu et validé mais expose **zéro** capacité. Seul un plugin actif expose API, outils, MCP et vues.

## 2. Machine à états

```mermaid
stateDiagram-v2
    [*] --> Absent
    Absent --> Installed: dossier détecté + validé
    Absent --> InstalledInvalid: dossier détecté + invalide
    InstalledInvalid --> Installed: dossier corrigé
    Installed --> Active: activate (Load→Init→Start)
    Installed --> Disabled: disable
    Disabled --> Active: activate
    Active --> Pausing: pause
    Pausing --> Paused: pause ok
    Pausing --> Failed: pause échouée
    Paused --> Active: resume
    Paused --> Stopping: stop
    Active --> Stopping: stop / restart / deactivate
    Stopping --> Installed: stop ok (puis Unload)
    Stopping --> Failed: stop échoué (arrêt forcé)
    Failed --> Installed: reset (après correction/timeout)
    Failed --> Disabled: disable forcé
    Installed --> Unloading: unload
    Unloading --> Installed: unload ok
    Installed --> Absent: dossier supprimé (désinstallation)
    Disabled --> Absent: dossier supprimé
    Absent --> UninstalledData: purge des données refusée/retardée
    UninstalledData --> [*]: purge explicite
```

Règles de transitions :

- **LC-001 (MUST)** — Une seule transition à la fois par plugin ; toute demande concurrente est rejetée (erreur `TransitionInProgress`), mise en file ou refusée selon la politique.
- **LC-002 (MUST)** — Seul le LifecycleManager exécute les transitions (CORE-002).
- **LC-003 (MUST)** — Une transition en échec laisse le plugin dans un état stable documenté (`Failed` ou état précédent compensé), jamais dans un état transitoire.
- **LC-004 (MUST)** — Les changements d'état sont publiés sur l'EventBus (`plugin.<id>.state.changed`) et persistés dans le PluginRegistry.

## 3. Les dix étapes du cycle de vie

### 3.1 Tableau récapitulatif

| Étape | Objectif | Déclenchée par | Responsabilités Core | Responsabilités plugin | Ressources | Erreurs possibles | Transitions |
|---|---|---|---|---|---|---|---|
| **Discovery** | Voir le dossier | InstallationWatcher (événement FS) ou inventaire au boot | Surveiller `plugins/`, normaliser l'événement, anti-rebond | — (aucun code exécuté) | système de fichiers | répertoire inaccessible | Absent → (détection) |
| **Validation** | Garantir un contrat sain | PluginLoader, après Discovery | Vérifier manifeste, compatibilité, structure (05§6) | — | manifeste, fichiers | manifeste invalide, id en conflit, version incompatible | → `Installed` ou `InstalledInvalid` |
| **Load** | Charger le code | activate (utilisateur, config auto-activate, dépendance) | Import contrôlé du module, instanciation par la fabrique, préparation du PluginContext | Fournir la fabrique ; **aucun** effet de bord à l'import | interpréteur, mémoire | erreur d'import, fabrique absente, exception constructeur | Installed → Loading |
| **Initialize** | Enregistrer les capacités | LifecycleManager | Fournir ctx, appliquer timeout, rapprocher déclarations/inscriptions (MANIFEST-001) | Enregistrer API, outils, MCP, UI, événements ; lire la config initiale | registres, config | timeout, double enregistrement, écart manifeste/inscriptions | Loading → Starting ou Failed |
| **Start** | Démarrer le travail | LifecycleManager | Appeler `on_start`, publier `plugin.started`, marquer `Active` | Démarrer threads/processus/timers, ouvrir connexions | threads, connexions, fichiers | timeout, exception, ressources indisponibles | Starting → Active ou Failed |
| **Pause** | Suspendre sans détruire | utilisateur, HealthMonitor, arrêt système | Geler l'exposition (capacités marquées indisponibles), appeler `on_pause` | Suspendre le travail utile, garder les ressources | tâches de fond | timeout, exception | Active → Pausing → Paused |
| **Resume** | Reprendre | utilisateur, HealthMonitor | Rétablir l'exposition, appeler `on_resume` | Reprendre le travail | idem | idem | Paused → Active |
| **Stop** | Terminer proprement | utilisateur, désactivation, mise à jour, HealthMonitor | Publier événement, appeler `on_stop` avec timeout, retirer les capacités des registres, fermer les accès SDK | Annuler les tâches, fermer les connexions ; idempotent | idem + registres | timeout → arrêt forcé, exception | Active/Paused → Stopping → Installed |
| **Destroy** | Abandonner l'instance | LifecycleManager, après Stop réussi (ou forcé) | Invalider le PluginContext : **toute** opération SDK ultérieure échoue avec `PluginUnloaded` | Ne plus rien faire (l'objet peut être référencé mais inerte) | contexte SDK, proxys | — (peut échouer silencieusement) | Stopping → Unloading |
| **Unload** | Retirer le code | LifecycleManager (après Stop/Destroy), mise à jour, suppression du dossier | Retirer les modules importés (limites, §3.2), purger le cache des proxys | — | interpréteur | références résiduelles (prises par des threads vivants) | Unloading → Installed / → Absent si désinstallation |

### 3.2 Limite documentée du déchargement Python

Unloader proprement un module Python est **fiable seulement si aucune référence résiduelle ne subsiste** (threads, closures, modules tiers). Politique assumée :

- le Unload retire les entrées du `sys.modules` du plugin et invalide les proxys ;
- si le HealthMonitor détecte des tâches résiduelles, le Unload est **marqué partiel** et l'incident journalisé ; le Core recommande un redémarrage d'Orbit ou le mode subprocess pour ce plugin ;
- en mode subprocess, le Unload est trivial : le processus est terminé (avantage documenté de ce mode, 09§6).

### 3.3 Séquence Activate (Load → Initialize → Start)

```mermaid
sequenceDiagram
    participant U as Utilisateur/UI
    participant PM as PluginManager
    participant LC as LifecycleManager
    participant L as PluginLoader
    participant SDK as SDK/Registres
    participant P as Plugin

    U->>PM: activate("github-connector")
    PM->>LC: request_transition(Active)
    LC->>L: load(manifest)
    L->>P: import module + create_plugin()
    L-->>LC: instance
    LC->>SDK: créer PluginContext (identité, proxys)
    LC->>P: on_initialize(ctx)  [timeout T_init]
    P->>SDK: api.register, tools.register, mcp.register, ui.register_view
    SDK-->>LC: inscriptions (traçées par identité vérifiée)
    LC->>LC: rapprochement manifeste ↔ inscriptions
    LC->>P: on_start(ctx)  [timeout T_start]
    P-->>LC: ok
    LC->>SDK: marquer Active + publier plugin.started
    LC-->>PM: Active
    PM-->>U: plugin actif
```

### 3.4 Séquence Stop (avec compensation)

```mermaid
sequenceDiagram
    participant LC as LifecycleManager
    participant SDK as Registres/Proxys
    participant P as Plugin
    participant EB as EventBus

    LC->>EB: plugin.stopping
    LC->>SDK: retirer capacités du registre (l'API renvoie 503 dès maintenant)
    LC->>P: on_stop(ctx)  [timeout T_stop]
    alt ok
        P-->>LC: arrêt propre
    else timeout
        LC->>P: arrêt forcé (tâches annulées, threads signalés)
        LC->>LC: journaliser l'incident
    end
    LC->>SDK: invalider PluginContext (Destroy)
    LC->>EB: plugin.stopped {graceful: bool}
```

Point de conception clé : **les capacités sont retirées des registres avant l'appel à `on_stop`**. Un appelant n'obtient jamais une erreur confuse sur un plugin en cours d'arrêt : il voit immédiatement « capacité indisponible », état explicite.

## 4. Timeouts de référence (PROPOSED)

| Opération | Défaut | Configurable |
|---|---|---|
| Initialize | 30 s | par plugin |
| Start | 60 s | par plugin |
| Pause / Resume | 15 s | par plugin |
| Stop (gracieux) | 20 s | par plugin |
| Stop (forcé) | +10 s puis abandon | non |
| Invocation d'outil/capacité | 30 s | par appel du consommateur |

## 5. Désactivation vs arrêt vs déchargement vs désinstallation

```mermaid
flowchart LR
    A["Active"] -->|stop| I["Installed"]
    A -->|deactivate| D["Disabled"]
    I -->|unload| I2["Installed (code retiré)"]
    D -->|unload| D2["Disabled (code retiré)"]
    I -->|uninstall| X["Absent"]
    D -->|uninstall| X
    X -.->|purge explicite| P["UninstalledData → vide"]
```

- **deactivate = Stop + Unload + état persistant `Disabled`** : survis au redémarrage d'Orbit.
- **uninstall** : arrête si nécessaire, décharge, **supprime le dossier** et retire le plugin du registre. Les données sont conservées (message explicite à l'utilisateur). `uninstall(purge_data: true)` supprime aussi `data/plugins/<id>/` après double confirmation (UX-005 côté UI).
- **réinstallation après désinstallation** : l'identifiant est réutilisable ; le plugin repart de zéro côté registre (une nouvelle grant d'autorisations est demandée) ; les anciennes données, si elles n'ont pas été purgées, sont **ré-associées à l'identifiant** après confirmation explicite (15§6).

## 6. Cas d'échec pendant les transitions

| Échec | État résultant | Politique de récupération |
|---|---|---|
| Import/instanciation impossible | `Failed` (depuis Loading) | Corriger le plugin ; `activate` relance Load depuis zéro |
| Timeout Initialize | `Failed` | Les inscriptions partielles sont **rétrogradées** (compensation) : aucun état à moitié exposé |
| Exception dans `on_start` | `Failed` | Les capacités enregistrées sont retirées (compensation) ; le plugin n'est jamais « actif à moitié » |
| Timeout `on_stop` | `Failed` après arrêt forcé | Les capacités sont déjà retirées ; le code peut rester résiduel (03§Unload) |
| Pause échouée | `Failed` (depuis Pausing) ; si la pause a réussi côté plugin mais timeout côté Core, `Active` est restauré si possible | Le HealthMonitor peut proposer Stop |
| Plugin absent pendant une transition | `Failed`/`Absent` selon l'étape | Le watcher a priorité : une suppression de dossier pendant l'activation entraîne l'annulation de la transition |
| Dépendance manquante au Load | `InstalledInvalid` (cause : dépendance) | L'utilisateur relance l'installation (08§5) |
| Création venv échouée (subprocess) | `InstalledInvalid` (cause : runtime) | Voir 09§5 |

Règle générale : **toute compensation est faite par le Core, jamais par le plugin** — le plugin en échec ne peut pas être sollicité pour nettoyer.

## 7. Automatismes

- **Auto-activation** : configuration globale et par plugin (`plugins.<id>.auto_activate`, défaut : activé à l'installation). Un plugin installé avec `auto_activate: false` reste `Installed` jusqu'à activation manuelle (mandat §6.5).
- **Redémarrage automatique** (HealthMonitor, 16§5) : Stop puis Start, avec backoff exponentiel ; après N échecs (défaut 5), désactivation automatique (`Disabled`, cause journalisée) et notification utilisateur.
- **Mise à jour de dossier** (08§7) : Stop gracieux → remplacement → re-validation → Start (Reload), **jamais pendant une transition en cours** : l'événement de changement est différé jusqu'à la fin de la transition (anti-rebond).

## 8. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| LC-001 | Une transition à la fois par plugin | MUST | PROPOSED |
| LC-002 | Seul LifecycleManager exécute les transitions | MUST | PROPOSED |
| LC-003 | Échec ⇒ état stable documenté, jamais transitoire | MUST | PROPOSED |
| LC-004 | États persistés + publiés sur l'EventBus | MUST | PROPOSED |
| LC-005 | Toute transition a un timeout ; échec ⇒ compensation Core | MUST | PROPOSED |
| LC-006 | Capacités retirées des registres avant on_stop | MUST | PROPOSED |
| LC-007 | Désactivation ≠ arrêt ; activation ≠ installation | MUST | VALIDATED |
| LC-008 | Désinstallation conserve les données sauf purge explicite | MUST | VALIDATED |
| LC-009 | Un changement de dossier pendant une transition est différé | MUST | PROPOSED |
