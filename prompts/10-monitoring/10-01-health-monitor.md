# PROMPT 10-01 — HealthMonitor

| | |
|---|---|
| **Identifiant** | 10-01 |
| **Phase** | 10 — Monitoring et supervision avancée |
| **Ordre** | 45 / 51 |
| **Prérequis** | 02-04 VALIDATED · 00-03 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) ; le LifecycleManager (02-04) est le seul exécuteur de transitions (LC-002) avec une machine à états complète, des timeouts et une compensation Core (LC-003, LC-005). Le HealthMonitor ajoute la supervision : santé par plugin (`healthy` / `degraded` / `failed`), machine d'incidents (alert / restart / auto-disable), historique persistant. La supervision in-process est **best-effort** et doit être documentée comme telle : elle ne constitue pas une isolation et ne remplace pas la sandbox qu'Orbit n'a pas (ARCH-007, MON-005, 17 §1). Le redémarrage automatique est un Stop forcé + Start (MON-001), jamais un reset silencieux ; il respecte la machine à états : une seule transition à la fois (LC-001, MON-002).

## 2. Objectif

Implémenter le `HealthMonitor` : politiques de santé (`HealthPolicy`) par plugin, détection des défaillances par mode d'exécution (16 §2), machine d'incidents avec alert / restart / auto-disable, historique persistant borné dans `orbit.db`, événements de santé sur l'EventBus et exposition API (`/api/core/health`, `/api/core/plugins/<id>/health`).

## 3. Prérequis à vérifier

- 02-04 VALIDATED : LifecycleManager avec machine à états complète, timeouts et compensation (le HealthMonitor déclenche des transitions via lui, jamais directement — LC-002).
- 01-03 VALIDATED (EventBus : `plugin.<id>.health.changed`), 01-05 VALIDATED (logs structurés, incidents), 01-06 VALIDATED (persistance de l'historique dans `orbit.db`).
- 02-05/03-05 VALIDATED recommandé pour la détection subprocess (exit de processus via RuntimeManager) : si la phase 03 n'est pas validée, implémenter les détections in-process et préparer les hooks subprocess, en le signalant.
- 00-03 VALIDATED ; vérifier dans `prompts/reports/decisions-journal.md` les éventuels tranchages liés au monitoring (ex. DEC-P11) et les suivre.

## 4. Documents à consulter

- `documentation/architecture/16-monitoring-and-errors.md` — **intégralement** : §2 (modes de détection par défaillance), §3 (`HealthPolicy`, trois niveaux de rapport), §4 (machine d'incidents, MON-001 à 004), §5 (timeouts et conséquences), §6 (limites de ressources subprocess), §7 (exposition de l'état de santé), §8 (historique des erreurs), §9 (scénarios de référence), §10 (registre MON-*).
- `documentation/architecture/06-plugin-lifecycle.md` — §2 (machine à états, LC-001 à LC-005), §6 (cas d'échec pendant les transitions), **§7 (automatismes : redémarrage automatique, backoff, désactivation après N échecs)**.
- `documentation/architecture/09-runtime-and-dependencies.md` — §2 (modèle in-process : threads, boucle), §3 (RuntimeManager, `status()`), §4.1 (health/* via IPC, timeouts).
- `documentation/architecture/07-plugin-sdk.md` — §4 (`set_health` / `HealthReport`, heartbeat implicite).
- `documentation/architecture/15-configuration-and-storage.md` — §6 (historique de santé dans `orbit.db`).
- `prompts/reports/decisions-journal.md` — décisions concernées (DEC-P11 le cas échéant).

## 5. Tâches à réaliser

1. **Composant `IHealthMonitor`** : créer le composant Core, câblé au bootstrap ; planificateur interne (check_interval par plugin) ; état de santé par plugin : `healthy` / `degraded` (avec cause) / `failed` ; la santé déclarée (`set_health`) s'ajoute à la santé observée, jamais remplacée (16 §3).
2. **`HealthPolicy` par plugin** : `heartbeat_interval`, `check_interval`, `miss_tolerance`, `on_degraded` (alert | restart | disable), `on_failure` (alert | restart | disable), `restart_backoff` (exponentiel, plafonné), `max_consecutive_failures` — valeurs par défaut de 16 §3, configurables globalement et par plugin (mécanisme de configuration de la phase 01) ; les politiques effectives sont consultables (pour l'UI de 10-02).
3. **Méthodes de détection par mode (16 §2)** :
   - exceptions dans les handlers : remontées par les garde-fous des proxys (GLOB-003) → compteur d'échecs du plugin ;
   - heartbeat : absence de heartbeat (implicite via activité SDK ou explicite) au-delà de `miss_tolerance` → incident ;
   - `health_check()` du plugin : interrogation périodique avec timeout ;
   - lag de boucle : décalage entre échéances planifiées et exécution réelle → incident + plugin suspect par corrélation (dernier handler actif) ;
   - exit de processus (subprocess) : détection par le RuntimeManager → incident `process_killed` ;
   - `set_health` volontaire → état `Degraded` avec cause.
4. **Machine d'incidents (16 §4)** : à chaque défaillance → incident enregistré (historique + notification via le NotificationCenter si la phase 09 est disponible, sinon événement seul) ; selon la politique : `alert` (dégradation suivie) ou `restart` — **MON-001 : restart = stop forcé + start** via le LifecycleManager ; **MON-002 : aucun redémarrage pendant une transition en cours** (LC-001 : la demande est mise en file ou différée, jamais superposée) ; après `max_consecutive_failures` échecs consécutifs → **désactivation automatique** (`Disabled`, cause enregistrée, visible et réversible — MON-003) + notification utilisateur ; **MON-004 : backoff exponentiel plafonné**, après plafond → alerte (pas de cycle restart-boucle).
5. **Timeouts et conséquences explicites (MON-006)** : tout timeout détecté produit un incident ou une réponse d'erreur ; un calcul sync abandonné (thread non récupérable en in-process) est journalisé comme incident, et l'accumulation de threads abandonnés est signalée comme dégradation.
6. **Historique persistant** : chaque incident dans `orbit.db` — horodatage, plugin, type, cause structurée (jamais de stack brute exposée, ERR-003), corrélation (`invocation_id`), action prise, résultat ; historique borné en taille (purge FIFO configurable) ; il alimente les compteurs de la machine d'incidents et le diagnostic humain.
7. **Événements** : publier `plugin.<id>.health.changed` sur l'EventBus à chaque changement de santé (payload : état, cause, incident) — consommables par l'UI (10-02) et par les plugins autorisés.
8. **Exposition API** : `GET /api/core/health` (état global), `GET /api/core/plugins/<id>/health` (détail + historique) ; pas de stack brute ni de chemin système dans les réponses (API-ERR-002) ; les neuf états canoniques de l'UI se mappent sur les états d'Orbit (16 §7).
9. **Documentation des limites (MON-005, ARCH-007)** : les limites in-process (blocage total de la boucle indétectable, crash natif, attribution mémoire impossible) sont documentées dans les interfaces publiques et les diagnostics (recommandation subprocess affichée quand pertinent, 16 §9).

## 6. Contraintes techniques

- ARCH-001/002/007 ; MON-001 à MON-006 ; LC-001 à LC-006 (le HealthMonitor passe par le LifecycleManager pour toute transition) ; GLOB-003 (garde-fou des proxys) ; ERR-002/003 ; API-ERR-001/002 ; CFG-001/002 (politiques configurées et validées) ; RT-003 (timeouts IPC).
- **Interdiction de modifier `documentation/`** : toute correction est proposée dans le compte rendu, jamais appliquée.
- Modification imprévue d'un composant d'une phase précédente (LifecycleManager, proxys, RuntimeManager) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause — en particulier, ne jamais contourner LC-001/LC-002 « pour simplifier » : ce serait remettre en cause des décisions validées.
- Aucun commit ni push git automatiques ; vérifier l'état du dépôt avant de commencer.
- Le HealthMonitor ne modifie jamais lui-même l'état d'un plugin : toute transition passe par le LifecycleManager (LC-002), y compris la désactivation automatique.
- Pas de métriques système non documentées : CPU/mémoire par plugin sont subprocess uniquement (16 §6) ; en in-process, les valeurs sont non mesurables (rendues « — » côté UI, MON-005).

## 7. Fichiers et composants concernés

- Nouveau : paquet Core `orbit/core/health/` (HealthMonitor, HealthPolicy, machine d'incidents, historique) ; hooks dans les proxys SDK (compteurs d'échecs, heartbeat) et RuntimeManager (exit, ressources) ; migrations `orbit.db` (incidents, politiques effectives).
- Modifié : LifecycleManager (file des demandes de restart), EventBus (types d'événements), API d'administration (endpoints health), bootstrap (câblage).
- Tests : `tests/health/` (unitaires, intégration cycle de vie, intégration subprocess si disponible).

## 8. Tests attendus

- **Scénario de référence complet (in-process)** : plugin de test dont le handler passe en timeout → incident → `on_failure = restart` → stop forcé + start (transitions observées via `plugin.<id>.state.changed`) → répit ; faire échouer N redémarrages consécutifs (`max_consecutive_failures`) → désactivation automatique, état `Disabled`, cause enregistrée, notification/événement émis ; réactivation manuelle possible (réversibilité, MON-003).
- **Détections** : heartbeat manquant (plugin silencieux) → incident après `miss_tolerance` ; `health_check` en erreur → incident ; lag de boucle simulé (plugin sync bloquant) → incident avec plugin suspect corrélé ; `set_health(degraded)` → état `Degraded` visible ; subprocess (si disponible) : kill du processus → incident `process_killed` détecté par le RuntimeManager.
- **Cas d'échec à couvrir explicitement** :
  - demande de restart pendant une transition en cours → mise en file/différée, jamais de double transition (MON-002, LC-001) ;
  - backoff : redémarrages rapprochés vérifiés exponentiels et plafonnés ; après plafond → alerte, pas de boucle (MON-004) ;
  - historique : borné en taille (insertion au-delà du plafond → purge FIFO, pas de croissance infinie) et persistant (survit à un redémarrage du Core) ;
  - health_check du plugin qui lève une exception → incident, pas de crash du HealthMonitor ;
  - plugin déjà arrêté quand la politique demande un restart → comportement défini, pas d'exception non gérée.
- **Exposition API** : réponses des deux endpoints conformes, avec cas plugin inconnu (404 propre) et plugin sans politique (défaut).

## 9. Critères d'acceptation

1. Un plugin en timeout suit le chemin alert → restart → (échecs répétés) → auto-disable, avec transitions exécutées uniquement par le LifecycleManager.
2. Le restart est un stop forcé + start observables ; aucun reset silencieux (MON-001) ; aucune transition superposée (MON-002).
3. La désactivation automatique est visible (cause enregistrée, notification/événement) et réversible par l'utilisateur (MON-003).
4. Les six méthodes de détection de 16 §2 sont implémentées pour les modes applicables et testées.
5. `plugin.<id>.health.changed` est publié à chaque changement de santé.
6. L'historique d'incidents est persistant, borné, sans stack brute, et alimente les compteurs de la machine d'incidents.
7. Les deux endpoints de santé répondent conformément à 16 §7 ; les limites in-process sont documentées (MON-005, ARCH-007).
8. Aucune documentation modifiée ; aucun commit automatique.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés/modifiés, composants concernés, tests exécutés et résultats (y compris le scénario de référence complet), critères validés avec preuve (logs de transitions, contenu de l'historique), risques, décisions nécessitant une intervention humaine (ex. valeurs par défaut des politiques, seuil de taille de l'historique, gestion si la phase 09 n'est pas encore validée pour les notifications).

- **VALIDATED** : critères 1–8 remplis ; scénario de référence 16 §9 reproduit en test.
- **PARTIAL** : détections subprocess différées faute de 03-05, identifiées avec plan de rattrapage.
- **BLOCKED** : LifecycleManager (02-04) non VALIDATED ou incapable d'exécuter les transitions demandées.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- Les autres fichiers de `prompts/` et `prompts/reports/decisions-journal.md` (lecture seule).
- La machine à états du LifecycleManager (02-04) et les registres de permissions : le HealthMonitor les consomme, il ne les étend pas hors câblage nécessaire.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le piège principal : déclencher des transitions hors LifecycleManager ou pendant une transition (MON-002, LC-001/LC-002) — toujours file ou différé.
- Ne pas présenter la supervision comme une isolation (ARCH-007, MON-005) : les diagnostics et l'UI de 10-02 doivent refléter le best-effort.
- Le restart d'un plugin qui échoue à démarrer recompte dans `max_consecutive_failures` : vérifier le comptage exact (échecs consécutifs, remise à zéro au succès).
- Le lag de boucle attribue un **suspect** par corrélation, jamais une certitude : la cause doit rester libellée « suspect » (16 §2).
- L'auto-disable est un état `Disabled` persistant : au redémarrage d'Orbit, le plugin ne doit pas se réactiver spontanément (LC-007).
- Ne pas oublier la notification utilisateur à l'auto-disable (06 §7) : brancher sur le NotificationCenter si 09-01 est validé, sinon événement seul et signal explicite dans le compte rendu.
