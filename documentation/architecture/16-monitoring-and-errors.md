# 16 — Supervision et gestion des erreurs

## 1. Exigences (mandat §13)

Détection des exceptions · gestion des erreurs de chargement · détection des blocages quand techniquement possible · timeouts · health checks · historique des erreurs · redémarrage automatique configurable · désactivation automatique après échecs répétés · exposition de l'état de santé.

**Rappel honnête (ARCH-007)** : en mode in-process, la supervision est **best-effort**. Elle ne constitue pas une isolation ; un crash natif ou un blocage total du processus ne peut pas être intercepté depuis l'intérieur (02§2.2, 17§3).

## 2. Modes de détection par type de défaillance

| Défaillance | in-process | subprocess | Composant |
|---|---|---|---|
| Exception Python dans un handler | Rattrapée par le garde-fou du proxy (GLOB-003), convertie en erreur structurée | Renvoyée via IPC en erreur structurée | Proxys SDK |
| Erreur de chargement (import, validation) | État `InstalledInvalid`/`Failed` + cause | idem | PluginLoader |
| Blocage (handler qui ne rend jamais la main) | **Détectable si async** (timeout sur awaitable) ; **partiellement** si sync CPU dans un thread (timeout → abandon du thread, non récupérable) ; **indétectable** si la boucle elle-même est bloquée | **Détection complète** : absence de heartbeat + timeout RPC | HealthMonitor, RuntimeManager |
| Lag de la boucle asyncio (plugin sync trop long) | Mesure du décalage entre échéances planifiées et exécution réelle (heartbeat interne de la boucle) ; au-delà d'un seuil → incident + plugin suspect identifié par corrélation (dernier handler actif) (DEC-P11) | — | HealthMonitor |
| Crash natif / OOM killer | **Crash du processus Orbit** (non interceptable) ; mitigation : journal avant-crash (core dump, WAL) + redémarrage externe recommandé (systemd/watchdog) | Process terminé → détecté par le RuntimeManager → incident | RuntimeManager, exploitation |
| Fuite mémoire | Croissance RSS du processus global ; attribution **impossible** en in-process (suspect par élimination) ; recommandation subprocess | RSS du processus par plugin, mesurable, **alerte + restart automatique** possible | HealthMonitor |
| Plugin dégradé (auto-déclaré) | `set_health()` du plugin (07§4) → état `Degraded` | idem via IPC | HealthMonitor |

## 3. Health checks

Chaque plugin actif a une politique (`HealthPolicy`) :

```python
HealthPolicy(
    heartbeat_interval=10.0,      # le SDK émet un heartbeat implicite (activités SDK)
    check_interval=30.0,          # HealthMonitor interroge health_check() du plugin
    miss_tolerance=3,             # heartbeats manquants avant incident
    on_degraded="alert",          # alert | restart | disable
    on_failure="restart",
    restart_backoff=2.0,          # exponentiel, plafonné
    max_consecutive_failures=5,   # → désactivation automatique
)
```

Trois niveaux de rapport : `healthy` / `degraded` (avec cause) / `failed`. Le plugin peut rapporter lui-même sa dégradation (`lifecycle.set_health`, 07§4) — la santé déclarée s'ajoute à la santé observée, jamais remplacée.

## 4. Machine d'incidents

```mermaid
flowchart TD
    N["Nominal"] -->|"timeout / exception / heartbeat manquant"| D["Incident enregistré\n(historique + notification)"]
    D -->|"policy.on_failure = restart"| R["Restart : stop forcé + start"]
    R -->|ok| N
    R -->|échec| D
    D -->|"N échecs consécutifs (max_consecutive_failures)"| A["Désactivation automatique\n(Désactivé, cause enregistrée)\n+ notification utilisateur"]
    D -->|"policy.on_failure = alert"| N2["Nominal, dégradation suivie"]
```

Règles :

- **MON-001 (MUST)** — Le redémarrage automatique est Stop forcé + Start, jamais un rechargement de code ni un « reset » silencieux du processus (c'est le mode subprocess qui offre ce bénéfice).
- **MON-002 (MUST)** — Aucun redémarrage pendant une transition en cours (LC-001) ; le redémarrage est une transition comme une autre.
- **MON-003 (MUST)** — La désactivation automatique est une décision visible et réversible (l'utilisateur réactive et peut ajuster la politique).
- **MON-004 (SHOULD)** — Backoff exponentiel plafonné (éviter le cycle restart-boucle) ; après plafond → alerte.

## 5. Timeouts

Toutes les opérations encadrées portent un timeout (06§4 pour le cycle de vie, 14 pour les outils, 10 pour l'API). Particularités :

- Un timeout **n'interrompt pas** un calcul sync en cours dans un thread : le thread est abandonné (résultat ignoré), l'incident est journalisé ; l'accumulation de threads abandonnés est un signal de dégradation du processus.
- En subprocess, le timeout RPC est suivi d'une **terminaison forcée** du processus si le plugin ne répond pas (09§4.1) — récupération réelle, contrairement à l'in-process.

## 6. Limites de ressources (subprocess, PROPOSED)

| Limite | Mécanisme | Portée |
|---|---|---|
| Mémoire | RLIMIT_AS / cgroups si disponibles | subprocess uniquement |
| CPU | nice / cgroups | subprocess uniquement |
| Fichiers ouverts, processus enfants | RLIMIT_NOFILE, RLIMIT_NPROC | subprocess uniquement |
| Durée d'un appel | Timeout RPC | les deux modes |

En in-process, aucune limite par plugin n'est possible : c'est un argument de choix de mode (09§6).

## 7. Exposition de l'état de santé

- **API** : `GET /api/core/health` (global), `GET /api/core/plugins/<id>/health` (détail + historique).
- **UI** : page de supervision conforme au design system (`components/monitoring.md` : états canoniques STATUS-001, métriques METRIC-*, flux FEED-*, logs LOG-*). Les neuf états canoniques de l'UI se mappent sur les états d'Orbit : `running`=Active, `paused`=Paused, `failed`=Failed, `offline`=Absent/arrêté, `unknown`=en transition, etc.
- **Événements** : `plugin.<id>.health.changed` sur l'EventBus (consommables par l'UI et par les plugins autorisés).

## 8. Historique des erreurs

- Chaque incident : horodatage, plugin, type, cause (exception structurée, jamais une stack brute côté UI — ERR-003), corrélation (`invocation_id`), action prise, résultat.
- Historique borné en taille, persistant dans `data/core/orbit.db`.
- L'historique alimente les décisions automatiques (compteurs d'échecs) et le diagnostic humain.

## 9. Scénarios de référence

| Scénario | Déroulé |
|---|---|
| Handler API du plugin lève `KeyError` | Garde-fou → réponse `PLUGIN_ERROR` + `request_id` ; incident léger journalisé ; compteur d'exceptions du plugin incrémenté ; plugin reste actif |
| Plugin asyncio dont le handler boucle à l'infini | Timeout API → abandon de l'awaitable ; plugin marqué suspect ; si répétition → restart selon politique |
| Plugin sync bloque la boucle 5 s | Lag de boucle détecté ; incident ; recommandation (executor/subprocess) affichée dans le diagnostic |
| Plugin subprocess OOM-killed | RuntimeManager détecte l'exit ; incident `process_killed` ; restart selon politique ; après N échecs → désactivation + notification |
| Crash natif d'une extension en in-process | Crash d'Orbit ; au redémarrage, le journal d'incidents indique le dernier plugin actif ; l'UI recommande le mode subprocess pour ce plugin |
| Plugin rapporte `degraded` (API tierce lente) | État `Degraded` visible ; capacités toujours invocables ; les timeouts applicables s'appliquent |

## 10. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| MON-001 | Redémarrage = stop forcé + start, jamais un reset silencieux | MUST | PROPOSED |
| MON-002 | Pas de redémarrage pendant une transition | MUST | PROPOSED |
| MON-003 | Désactivation automatique visible et réversible | MUST | PROPOSED |
| MON-004 | Backoff exponentiel plafonné ; après plafond → alerte | SHOULD | PROPOSED |
| MON-005 | La supervision in-process est best-effort et documentée comme telle | MUST | VALIDATED |
| MON-006 | Tout timeout a une conséquence explicite (incident ou réponse d'erreur) | MUST | PROPOSED |
