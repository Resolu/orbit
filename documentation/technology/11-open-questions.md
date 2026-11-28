# 11 — Questions ouvertes technologiques

Questions propres à cette documentation (`TQ*`). Les questions `OQ-*` d'architecture (OQ-01 Python, OQ-02 frontend, OQ-05 auth, OQ-06 événements, OQ-10 multi-utilisateur…) restent gouvernées par [`documentation/architecture/19-open-questions.md`](../architecture/19-open-questions.md) ; seuls leurs impacts sont rappelés ici.

| ID | Question | Importance | Dépend | Bloque |
|---|---|---|---|---|
| TQ-01 | Modèle de sessions multi-clients (durée de vie, expiration, révocation, rattachement des connexions WebSocket, politique d'origines) | Haute | OQ-05 | 07, 08, tous les clients |
| TQ-02 | Politique d'exposition réseau : bind configurable, activation explicite, TLS (terminaison, certificats) | Haute | OQ-05 | Accès distant, Android, MCP distant |
| TQ-03 | Démarrage/arrêt du Core par le client desktop (sidecar vs service système, contrôle d'accès) | Moyenne | — | 05 §4 |
| TQ-04 | Application Android : Kotlin natif **TRANCHÉE (DEC-T06, VALIDATED — commanditaire 2026-11-28)** ; reste à confirmer la faisabilité au lancement effectif du chantier | Moyenne | TQ-01, TQ-02 | 06 |
| TQ-05 | UX mobile de l'UI web (UI-OQ-03) : maintien de l'invite d'agrandissement vs layout mobile minimal | Moyenne | UI-OQ-03 | 04 §6 |
| TQ-06 | Synchronisation après reconnexion : curseur d'événements, rejeu borné, périmètre exact de la réconciliation par GET | Moyenne | OQ-06 | 07 §4, Android |
| TQ-07 | Notifications poussées hors session (push Android, polling, webhooks sortants) | Moyenne | OQ-05 | Android |
| TQ-08 | Détails du canal d'événements : format d'enveloppe, heartbeat, backpressure par client, CSP et cache headers des fichiers statiques | Moyenne | DEC-T05, DEC-T04 | Implémentation ApiGateway |
| TQ-09 | Mécanisme de rendu des pages de plugins dans l'UI Host (constat d'audit repris de `ui/19-open-questions.md` §4 et `prompts/00-02` §12) | Haute | DEC-T01 | Intégration des vues plugins |
| TQ-10 | Mise à jour automatique du client desktop (canal, signature des binaires) | Basse | — | 05 §5, 09 §4 |

## Détails

### TQ-01 — Sessions multi-clients

La notion de session est absente de la documentation d'architecture (constat d'audit). Décision requise avant l'implémentation de l'authentification (OQ-05) : définition d'une session (par client ? par appareil ?), durée de vie, révocation individuelle et par principal, effet immédiat sur les connexions WebSocket ouvertes, politique d'origines pour le frontend servi par le Core vs l'origine Tauri. Le modèle de principaux (12§1) est conçu pour l'accueillir sans restructuration.

### TQ-02 — Exposition réseau et TLS

Dépend d'OQ-05 : jeton local + clés nommées suffisent-ils pour un accès réseau local, ou faut-il un modèle de session complet avant toute exposition ? Décision recommandée : garder le bind loopback par défaut, ajouter une section `[server]` explicite d'exposition (plage d'adresses, TLS obligatoire hors loopback), et documenter que l'accès distant **n'est pas supporté en v1** tant que cette question n'est pas tranchée.

### TQ-03 — Démarrage/arrêt du Core par le desktop

Capacité nouvelle, absente de l'architecture actuelle. Options : (a) le desktop lance le Core en processus enfant (sidecar Tauri) avec suivi de l'état du processus ; (b) le Core est un service système (systemd/Task Scheduler) que le desktop pilote ; (c) hybride. (b) est cohérent avec l'exploitation serveur (16§2) mais ajoute une étape d'installation ; (a) est plus simple pour un poste personnel. À trancher avec le mode de déploiement cible.

### TQ-09 — Rendu des pages de plugins dans l'UI Host

Identifiée comme « décision à créer, pas seulement à valider » par `prompts/00-02` §12. Le modèle déclaratif (enregistrement de vues, isolation CSS, Plugin-ISO-*) est spécifié, mais pas le mécanisme technique de rendu du contenu d'un plugin Python dans l'application Vue. Cette décision conditionne `prompts/04-core-ui/04-07-plugin-view-integration.md` et doit être traitée dans le journal des décisions avant la phase 04.
