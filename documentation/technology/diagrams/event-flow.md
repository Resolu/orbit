# Diagramme — Flux d'un événement temps réel

Pont EventBus → clients (DEC-T05, VALIDATED) : un événement interne est multiplexé vers toutes les connexions WebSocket autorisées, filtré par les permissions de chaque client côté Core.

```mermaid
sequenceDiagram
    participant P as Plugin
    participant EB as EventBus (DEC-P04)
    participant BR as Pont d'événements (Core)
    participant AR as AuthorizationRegistry
    participant W as Client web
    participant D as Client desktop
    participant A as Client Android

    P->>EB: publie plugin.github-connector.state.changed
    EB->>BR: notification (typée, hiérarchique)
    par client web (autorisé)
        BR->>AR: autorisé pour session web ?
        AR-->>BR: oui (journalisé)
        BR->>W: enveloppe {type, sujet, horodatage, request_id}
    and client desktop (autorisé)
        BR->>D: enveloppe
    and client Android (non autorisé / déconnecté)
        BR--xA: aucun envoi (filtrage) — réconciliation par GET à la reconnexion
    end

    Note over W,A: CONN-001..003 : chaque client maintient son état via GET idempotents,<br/>marque les données stale à la déconnexion, réconcilie à la reconnexion
```

Le bus est en mémoire avec journal borné en v1 (OQ-06 tranchée : DEC-V24) : un curseur d'événements dans l'enveloppe permet un rejeu borné à la reconnexion (tranché : DEC-T13).
