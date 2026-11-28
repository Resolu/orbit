# 11 — Questions ouvertes technologiques

Questions propres à cette documentation (`TQ*`). Les questions `OQ-*` d'architecture (OQ-01 Python, OQ-02 frontend, OQ-05 auth, OQ-06 événements, OQ-10 multi-utilisateur…) restent gouvernées par [`documentation/architecture/19-open-questions.md`](../architecture/19-open-questions.md) ; seuls leurs impacts sont rappelés ici.

**Toutes les questions TQ sont désormais tranchées** (commanditaire, 2026-11-28) : les décisions `DEC-T08` à `DEC-T16` sont enregistrées dans [`10-technology-decisions.md`](10-technology-decisions.md) et reportées dans le journal d'architecture ([`../architecture/README.md`](../architecture/README.md) §4.1). Ce document est conservé comme trace des questions et de leur arbitrage.

| ID | Question | Importance | Dépend | Bloque | Statut |
|---|---|---|---|---|---|
| TQ-01 | Modèle de sessions multi-clients (durée de vie, expiration, révocation, rattachement des connexions WebSocket, politique d'origines) | Haute | OQ-05 | 07, 08, tous les clients | **TRANCHÉE (DEC-T08)** |
| TQ-02 | Politique d'exposition réseau : bind configurable, activation explicite, TLS (terminaison, certificats) | Haute | OQ-05 | Accès distant, Android, MCP distant | **TRANCHÉE (DEC-T09)** |
| TQ-03 | Démarrage/arrêt du Core par le client desktop (sidecar vs service système, contrôle d'accès) | Moyenne | — | 05 §4 | **TRANCHÉE (DEC-T11)** |
| TQ-04 | Application Android : Kotlin natif **TRANCHÉE (DEC-T06, VALIDATED — commanditaire 2026-11-28)** ; reste à confirmer la faisabilité au lancement effectif du chantier | Moyenne | TQ-01, TQ-02 | 06 | TRANCHÉE (DEC-T06) |
| TQ-05 | UX mobile de l'UI web (UI-OQ-03) : maintien de l'invite d'agrandissement vs layout mobile minimal | Moyenne | UI-OQ-03 | 04 §6 | **TRANCHÉE (DEC-T12)** — tranche aussi UI-OQ-03 |
| TQ-06 | Synchronisation après reconnexion : curseur d'événements, rejeu borné, périmètre exact de la réconciliation par GET | Moyenne | OQ-06 | 07 §4, Android | **TRANCHÉE (DEC-T13)** |
| TQ-07 | Notifications poussées hors session (push Android, polling, webhooks sortants) | Moyenne | OQ-05 | Android | **TRANCHÉE (DEC-T14)** |
| TQ-08 | Détails du canal d'événements : format d'enveloppe, heartbeat, backpressure par client, CSP et cache headers des fichiers statiques | Moyenne | DEC-T05, DEC-T04 | Implémentation ApiGateway | **TRANCHÉE (DEC-T15)** |
| TQ-09 | Mécanisme de rendu des pages de plugins dans l'UI Host (constat d'audit repris de `ui/19-open-questions.md` §4 et `prompts/00-02` §12) | Haute | DEC-T01 | Intégration des vues plugins | **TRANCHÉE (DEC-T10)** |
| TQ-10 | Mise à jour automatique du client desktop (canal, signature des binaires) | Basse | — | 05 §5, 09 §4 | **TRANCHÉE (DEC-T16)** |

## Détails

### TQ-01 — Sessions multi-clients

La notion de session est absente de la documentation d'architecture (constat d'audit). Décision requise avant l'implémentation de l'authentification (OQ-05) : définition d'une session (par client ? par appareil ?), durée de vie, révocation individuelle et par principal, effet immédiat sur les connexions WebSocket ouvertes, politique d'origines pour le frontend servi par le Core vs l'origine Tauri. Le modèle de principaux (12§1) est conçu pour l'accueillir sans restructuration.

**Statut : TRANCHÉE** — décision du commanditaire (`DEC-T08`, 2026-11-28) : **session serveur par accès** (un principal = une session, conformément à DEC-V28/DEC-T07), cookie `httpOnly` `SameSite`, **expiration glissante** configurable (défaut ~7 jours d'inactivité), **révocation individuelle** (un accès) et **par principal** (toutes les sessions). Une révocation **ferme immédiatement** les connexions WebSocket rattachées. Origines autorisées : origine du Core (loopback, same-origin DEC-T04) + origine Tauri (asset embarqué), liste configurable. Les alternatives écartées (jetons stateless/JWT, gestion d'appareils complète) ne sont pas retenues en v1.

### TQ-02 — Exposition réseau et TLS

Dépend d'OQ-05 : jeton local + clés nommées suffisent-ils pour un accès réseau local, ou faut-il un modèle de session complet avant toute exposition ? Décision recommandée : garder le bind loopback par défaut, ajouter une section `[server]` explicite d'exposition (plage d'adresses, TLS obligatoire hors loopback), et documenter que l'accès distant **n'est pas supporté en v1** tant que cette question n'est pas tranchée.

**Statut : TRANCHÉE** — décision du commanditaire (`DEC-T09`, 2026-11-28, choix « au plus simple pour la v1 ») : **bind loopback par défaut + accès réseau local (LAN) possible en v1, sans TLS**. L'exposition reste une activation explicite de la section `[server]` de `config/orbit.toml` (jamais un défaut) ; l'authentification des accès LAN repose sur le modèle DEC-V23 (clés d'API nommées révocables + sessions DEC-T08). Le **TLS est reporté post-v1** (obligatoire pour tout accès Internet distant) ; l'API commune (DEC-T02) est exposée telle quelle, sans terminaison TLS dédiée en v1. La recommandation initiale (TLS obligatoire hors loopback dès la v1) est écartée par le commanditaire.

### TQ-03 — Démarrage/arrêt du Core par le desktop

Capacité nouvelle, absente de l'architecture actuelle. Options : (a) le desktop lance le Core en processus enfant (sidecar Tauri) avec suivi de l'état du processus ; (b) le Core est un service système (systemd/Task Scheduler) que le desktop pilote ; (c) hybride. (b) est cohérent avec l'exploitation serveur (16§2) mais ajoute une étape d'installation ; (a) est plus simple pour un poste personnel. À trancher avec le mode de déploiement cible.

**Statut : TRANCHÉE** — décision du commanditaire (`DEC-T11`, 2026-11-28) : **sidecar Tauri (option a)** — le client desktop lance le Core comme processus enfant, avec suivi de l'état du processus et arrêt propre. Aucune étape d'installation système. Le Core reste headless : les autres clients (web, Android) s'y connectent une fois lancé. Le service système (option b) reste une alternative documentée pour l'exploitation serveur (16§2), sans impact sur la v1 desktop.

### TQ-05 — UX mobile de l'UI web (UI-OQ-03)

Le design system impose un minimum de 1024 px (LAYOUT-018) alors que le smartphone est demandé par le mandat. Deux options : (a) maintenir l'invite d'agrandissement en v1 et reporter le layout mobile ; (b) livrer un layout mobile minimal en v1, ce qui exige de réviser LAYOUT-018 et alourdit la phase 04.

**Statut : TRANCHÉE** — décision du commanditaire (`DEC-T12`, 2026-11-28) : **invite d'agrandissement maintenue en v1** (option a), layout mobile minimal reporté post-v1. Cette décision tranche également **UI-OQ-03** dans [`documentation/ui/19-open-questions.md`](../ui/19-open-questions.md). L'application Android ([06](06-android-client.md)) reste le chemin prévu pour le mobile.

### TQ-06 — Synchronisation après reconnexion

Dépend d'OQ-06 (tranchée : DEC-V24, journal borné). Trois options : (a) curseur + rejeu borné, rattrapage par GET sinon ; (b) refetch systématique ; (c) rejeu complet.

**Statut : TRANCHÉE** — décision du commanditaire (`DEC-T13`, 2026-11-28) : **curseur d'événements + rejeu borné** — le client transmet le dernier numéro d'événement reçu à la reconnexion ; le Core rejoue les événements manqués depuis le journal borné (DEC-V24). Si le curseur est trop ancien (hors du journal), le client rafraîchit son état par GET avant de se resynchroniser. Le rejeu complet est écarté ; le refetch systématique reste le comportement de repli naturel (simple, toujours correct).

### TQ-07 — Notifications poussées hors session

Dépend d'OQ-05 (tranchée : DEC-V23). Trois options : (a) rien en v1 ; (b) push Android (FCM) en v1 ; (c) webhooks sortants en v1.

**Statut : TRANCHÉE** — décision du commanditaire (`DEC-T14`, 2026-11-28) : **aucune notification hors session en v1** — les clients consultent l'état à l'ouverture ; les événements manqués d'un client encore en vie sont couverts par le rejeu borné (DEC-T13). Push Android (FCM), webhooks sortants et polling de fond sont reportés post-v1.

### TQ-08 — Détails du canal d'événements

Dépend de DEC-T04/DEC-T05. En v1, spécification minimale vs enveloppe enrichie ; la piste MQTT (broker externe) a été examinée et écartée : elle contredit DEC-P04 (bus en mémoire sans broker en v1, broker externe REJECTED §3 de [10](10-technology-decisions.md)) et DEC-T05 (WebSocket multiplexé unique), et ajoute un composant externe à installer et sécuriser.

**Statut : TRANCHÉE** — décision du commanditaire (`DEC-T15`, 2026-11-28) : **spécification minimale v1 sur le WebSocket multiplexé (DEC-T05)** — enveloppe JSON `{seq, type, ts, payload}` ; heartbeat ping/pong ~30 s ; tampon d'envoi borné par connexion, au-delà le client lent est déconnecté et se resynchronise via le mécanisme TQ-06 (DEC-T13) ; fichiers statiques servis avec CSP restrictive (self uniquement) et ETag/cache standard. Les valeurs exactes (intervalles, tailles de tampon) sont fixées en conception technique. **MQTT est réexaminé post-v1** comme transport supplémentaire éventuel (multi-nœuds, clients très contraints) — le bus interne reste inchangé (DEC-P04).

### TQ-09 — Rendu des pages de plugins dans l'UI Host

Identifiée comme « décision à créer, pas seulement à valider » par `prompts/00-02` §12. Le modèle déclaratif (enregistrement de vues, isolation CSS, Plugin-ISO-*) est spécifié, mais pas le mécanisme technique de rendu du contenu d'un plugin Python dans l'application Vue. Cette décision conditionne `prompts/04-core-ui/04-07-plugin-view-integration.md` et doit être traitée dans le journal des décisions avant la phase 04.

**Statut : TRANCHÉE** — décision du commanditaire (`DEC-T10`, 2026-11-28) : **descriptif déclaratif rendu par le Host** — le plugin décrit ses vues par un descriptif déclaratif JSON (composants du design system, liaisons de données) servi via l'API ; la Vue app rend ce descriptif avec le catalogue de composants du design system, en isolation CSS (shadow DOM ou scoping). Aucun HTML/CSS/JS arbitraire du plugin n'est exécuté dans le Host. Les alternatives écartées : iframe par plugin (casse l'unité visuelle du design system) et micro-frontend/web components (contredit Plugin-ISO-*, complexité de chargement et de sécurité).

### TQ-10 — Mise à jour automatique du client desktop

Deux options : (a) mise à jour manuelle en v1, auto-update reporté ; (b) updater Tauri signé (canal + signature EdDSA) dès la v1.

**Statut : TRANCHÉE** — décision du commanditaire (`DEC-T16`, 2026-11-28) : **mise à jour manuelle en v1** — l'utilisateur télécharge la nouvelle version et la réinstalle. Le mécanisme auto-update (canal stable/bêta, signature des binaires, vérification à l'installation via l'updater Tauri) est reporté post-v1.
