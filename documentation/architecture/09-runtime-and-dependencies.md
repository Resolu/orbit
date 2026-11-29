# 09 — Runtime, exécution et dépendances

## 1. Deux modes d'exécution

| | **in-process** (défaut) | **subprocess** (optionnel) |
|---|---|---|
| Décision | VALIDATED — DEC-V02 | VALIDATED — DEC-V03, DEC-V04 |
| Interpréteur | Celui d'Orbit | Interpréteur du plugin (venv `.orbit/venv/`) |
| Dépendances | Partagées avec le Core | Propres, sans conflit possible |
| Latence d'appel SDK | Négligeable (appel direct via proxy) | IPC JSON-RPC (~ms) |
| Isolation d'erreur | Aucune : exception cloisonnée, **crash natif = crash d'Orbit** | Forte : le crash du plugin n'affecte pas le Core |
| Supervision | Heartbeat + lag de boucle (best-effort) | Process monitor complet (exit, rlimits, mémoire) |
| Déchargement du code | Limites Python documentées (06§3.2) | Trivial (fin du processus) |
| Adapté à | Connecteurs, automatisations, UI | Librairies incompatibles, code natif, traitement lourd, plugins à risque |

Le choix est **déclaratif** (`runtime.mode` du manifeste, 05) et **préparé à l'installation** (08§5). Le Core ne choisit jamais à la place du plugin.

## 2. Runtime in-process (VALIDATED — DEC-P02)

### 2.1 Modèle

- Une **boucle asyncio** héberge le Core (HTTP, watcher, health, MCP, bus).
- Handlers plugins : `async def` recommandé (exécution sur la boucle) ; `def` accepté (exécution dans un ThreadPoolExecutor encadré, timeout appliqué, résultat retourné à la boucle).
- Règle de coopération : un plugin qui fait du CPU lourd doit soit découper son travail (yield), soit déclarer `runtime.cpu_heavy` pour être exécuté via executor par défaut, soit passer en subprocess.

### 2.2 Garanties et limites (résumé — détail 17)

| Garantie | Limite |
|---|---|
| Exceptions cloisonnées par garde-fou proxy (GLOB-003) | Un plugin peut lever dans un thread non gardé (rattrapé au niveau thread) |
| Timeouts sur toutes les entrées encadrées | Un calcul CPU sync dans la boucle n'est pas interrompible proprement (détection a posteriori) |
| Inventaire des threads/tâches (07§4) | Un plugin peut créer des threads hors SDK (indétectable a priori ; les plugins peuvent créer leurs propres threads, processus et services internes — DEC-V18) |
| — | Crash natif (C extension) = crash du processus Orbit |
| — | Fuite mémoire d'un plugin = fuite d'Orbit |

Ces limites sont **assumées et documentées**, pas cachées (ARCH-007).

## 3. RuntimeManager (composant +, 03§1)

Responsable des processus satellites :

```python
# Contrat conceptuel
class IRuntimeManager:
    def spawn(self, manifest: PluginManifest, data_dir: Path, identity: PluginIdentity) -> SubprocessHandle
    def terminate(self, handle: SubprocessHandle, grace: timedelta) -> TerminationReport
    def status(self, plugin_id: str) -> SubprocessStatus   # pid, mémoire, cpu, up_since
```

## 4. Plugins subprocess : l'architecture Host Agent

Chaque plugin subprocess est lancé par le Core comme `python -m orbit.sdk.host` avec le venv du plugin, **quel que soit le contenu du plugin**. Le Host Agent est un composant du **SDK** (pas du plugin) qui :

1. charge le plugin du plugin (même contrat `create_plugin`),
2. exécute son cycle de vie (Initialize→Start…),
3. expose ses capacités au Core via **JSON-RPC 2.0 sur stdio** (VALIDATED — DEC-P07).

```mermaid
sequenceDiagram
    participant Core as RuntimeManager (Core)
    participant HA as Host Agent (SDK, venv du plugin)
    participant P as Plugin

    Core->>HA: spawn (argv: manifest, data_dir, identity token)
    HA->>P: import + create_plugin()
    HA->>P: on_initialize(ctx)
    P->>HA: api.register("/pulls", handler)
    HA-->>Core: rpc: registerRoute(...)
    Core->>Core: inscription dans l'ApiGateway + vérification manifeste
    Core->>HA: rpc: start()
    HA->>P: on_start()
    Note over Core,HA: en service : chaque appel externe → rpc invoke
    Core->>HA: rpc: stop(grace=20s)
    HA->>P: on_stop()
    HA-->>Core: stopped
    Core->>HA: fermeture stdin → le processus se termine
```

### 4.1 Protocole IPC v1 (VALIDATED — DEC-P07)

- **Transport** : stdio (pipes du processus), encodage `Content-Length` type LSP ; alternative étudiée : socket Unix + HTTP (§7).
- **Format** : JSON-RPC 2.0, schémas de messages versionnés (`orbit.ipc/1`).
- **Messages principaux** : `lifecycle/*` (start, pause, resume, stop), `registry/*` (registerRoute, registerTool, registerMcp…), `invoke/*` (appel d'une capacité enregistrée), `sdk/*` (opérations SDK proxifiées : storage, config, events, tools.invoke…), `health/*` (heartbeat, report), `log/*`.
- **Sécurité du canal** : le jeton d'identité (DEC-P08) est transmis à l'init et re-signé à chaque session ; le Core refuse tout message d'un processus dont le jeton ne correspond pas au plugin attendu.
- **Budget** : chaque appel `invoke`/`sdk` porte un délai d'expiration ; le Core coupe à timeout même si le plugin ne répond pas.

### 4.2 Ce que le Host Agent ne fait pas

- Il n'est **pas** un sandbox : le code du plugin a tous les droits du compte utilisateur dans son processus (17§4). Il garantit l'isolation d'erreur et de dépendances, pas la sécurité mémoire.
- Il ne résout pas les dépendances (08§5 s'en charge à l'installation) ; il vérifie seulement que son venv est cohérent au démarrage.

## 5. Gestion des dépendances — rappel du modèle hybride (VALIDATED — DEC-V04)

| Niveau | Qui | Quand |
|---|---|---|
| Vérification env partagé | Pipeline d'installation | À l'installation / mise à jour (08§5) |
| Création/alimentation du venv | Pipeline d'installation | À l'installation (idempotent, rejouable) |
| Vérification runtime | Host Agent / PluginLoader | Au chargement : versions des paquets critiques vs manifeste |
| Conflit de version partagé | Installation | **Bloquant** : rapport explicite, aucune installation partielle |

Constat assumé (mandat §3) : deux versions incompatibles d'une même bibliothèque ne coexistent pas dans un interpréteur. La seule issue est le venv+subprocess, et l'installation refuse toute configuration ambigüe.

## 6. Matrice de décision : quel mode pour quel plugin ?

| Besoin du plugin | Mode recommandé |
|---|---|
| I/O modérés, dépendances standards | in-process |
| Librairie nécessitant une version précise incompatible | subprocess + venv |
| Code natif / extension C | subprocess + venv (crash confiné) |
| CPU intensif, longue tâche | subprocess (ou in-process + executor si simple) |
| Latence critique d'invocation | in-process |
| Doit survivre à son propre crash | subprocess |

## 7. Alternatives IPC étudiées (VALIDATED — DEC-P07)

| Critère | JSON-RPC/stdio | Socket Unix + HTTP | gRPC |
|---|---|---|---|
| Simplicité (aucun port, aucun fichier socket à nettoyer) | Excellente | Bonne | Moyenne |
| Outils Python | Standards | Standards | Dépendance lourde |
| Streaming | Limité (messages) | Bon | Excellent |
| Debugging | Trivial (logs texte) | Moyen | Moyen |
| Adéquation (volumétrie plugin : faible/latence ms) | Suffisante | Surdimensionnée | Surdimensionnée |

Décision : stdio pour la simplicité opérationnelle et l'absence de surface réseau additionnelle. Le contrat est isolé dans une couche transport (`orbit.ipc.transport`) pour permettre un changement (socket Unix) sans toucher au reste, si des besoins de streaming apparaissent.

## 8. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| RT-001 | Le mode d'exécution est déclaré au manifeste, jamais deviné par le Core | MUST | PROPOSED |
| RT-002 | Un venv implique subprocess ; jamais deux SDK dans un interpréteur | MUST | VALIDATED |
| RT-003 | Toute opération IPC est bornée (timeout) et authentifiée | MUST | PROPOSED |
| RT-004 | Le Host Agent est fourni par le SDK, jamais écrit par le plugin | MUST | PROPOSED |
| RT-005 | Conflit de dépendance en env partagé = installation bloquée avec rapport | MUST | PROPOSED |
| RT-006 | Les limites du mode in-process sont documentées comme non-garanties | MUST | VALIDATED |
