# 07 — Communication client ↔ Core : REST, WebSocket, événements

## 1. REST pour les opérations (VALIDATED — découle de DEC-P01)

- Toutes les opérations classiques (lecture d'état, actions d'administration, invocation de capacités de plugins) passent par l'API HTTP décrite dans [03 §2](03-backend-and-api.md) : conventions d'erreur (API-ERR-001/002), pagination, versioning (API-VER-001), OpenAPI comme contrat documenté.
- Les GET sont **idempotents et sans état caché côté client** : ils constituent la source de vérité pour la réconciliation (§4). Règle CUI-207 : les mises à jour d'interface sont ciblées, jamais un re-render global — l'état affiché est reconstruit par GET, jamais déduit d'un historique d'événements.

## 2. WebSocket pour le temps réel (VALIDATED — DEC-T05)

Angle mort identifié par l'audit : le bus d'événements interne (DEC-P04) n'avait aucun transport vers les clients. Proposition, alignée sur l'option (a) d'UI-OQ-05 :

- **Un canal WebSocket unique** `/api/core/events`, multiplexant tous les types d'événements, filtrés **par les permissions du client, côté Core** (le WebSocket n'expose jamais de décisions d'autorisation précalculées — ARCH-004).
- **Événements transportés** (exemples du besoin, mapping sur l'EventBus typé) : changement d'état d'un plugin (`plugin.<id>.state.changed`, LC-004), santé (`plugin.<id>.health.changed`), notification, changement de permission/configuration (`core.config.changed`), progression d'opération, monitoring, événements de logs.
- **Enveloppe de message** : type, sujet, horodatage ISO 8601 UTC (TIME-001), `request_id` de corrélation quand applicable. Format tranché en v1 (DEC-T15) : enveloppe JSON `{seq, type, ts, payload}` sur le WebSocket multiplexé, cohérente avec le format d'erreur commun.
- Le canal unique sert **tous les clients** (web, desktop, Android) ; les routes WebSocket de plugins (`register_websocket`, 07§3.4 du SDK) restent distinctes et suivent le routage normal des capacités API.
- Pas de broker externe en v1 (OQ-06) ; le pont EventBus → WebSocket est un composant du Core, avec backpressure par client : tampon d'envoi borné, client lent déconnecté puis resynchronisé (DEC-T15).

**Alternative documentée** : SSE (unidirectionnel, reconnexion native HTTP) — suffisante si aucun canal montant n'est nécessaire ; le WebSocket est retenu car il sert aussi aux interactions temps réel des plugins et offre un duplex pour l'acquittement. Décision réversible à l'implémentation.

## 3. Cycle de vie d'une connexion

```mermaid
sequenceDiagram
    participant C as Client
    participant AG as ApiGateway
    participant EB as EventBus

    C->>AG: WS CONNECT /api/core/events (jeton)
    AG->>AG: auth (OQ-05) + résolution des permissions
    AG-->>C: connecté (état initial non envoyé)
    loop connexion active
        EB->>AG: événement (typé, filtré par autorisation)
        AG-->>C: enveloppe d'événement
    end
    Note over C,AG: déconnexion (réseau, mise en veille...)
    C->>C: CONN-002 : données marquées stale
    C->>AG: reconnexion + curseur
    AG-->>C: événements manquants si rejouables, sinon
    C->>AG: GET de réconciliation (état reconstruit)
```

- **CONN-001..003** (design system, VALIDATED) : états de connexion visibles, données stale marquées, reconnexion avec réconciliation par GET — ces règles s'appliquent à **tous** les clients, pas seulement à l'UI web.
- **Heartbeat / ping-pong** de la connexion (~30 s, DEC-T15) pour détecter les liaisons mortes (proxies, veille mobile).

## 4. Reconnexion et synchronisation

- **Pas de replay infini** (CONN-003) : le rejeu s'appuie sur le **journal borné** des événements en mémoire (DEC-V24) ; au-delà de la borne, le client réconcilie par GET.
- **Synchronisation tranchée (DEC-T13)** : à la reconnexion, le client transmet son curseur (dernier `seq` reçu) ; le Core rejoue les événements manqués depuis le journal borné ; si le curseur est hors journal, le client rafraîchit son état par GET puis se resynchronise.
- Conséquence mobile : l'application Android ([06 §3](06-android-client.md)) se reconstruit par GET après chaque reconnexion ; les notifications hors session sont une question séparée (TQ-07, tranchée : aucune en v1 — DEC-T14).

## 5. Plusieurs clients simultanés (VALIDATED — DEC-T07 ; modèle de session DEC-T08)

Conséquences documentées du multi-clients ; le modèle détaillé est tranché (DEC-T08, tranche TQ-01) :

| Aspect | Conséquence |
|---|---|
| Sessions | Une session par accès (principal, DEC-V28) — aucune session partagée entre clients. Sessions HTTP et connexions WebSocket rattachées à la session : expiration glissante (défaut ~7 j d'inactivité), révocation individuelle et par principal, fermeture immédiate des WebSocket à la révocation (DEC-T08). |
| Authentification | Chaque client a son principal (`http-client:<nom>`, extensible `realm` — OQ-10) et ses propres grants ; le desktop local utilise le jeton loopback. |
| Autorisations | Vérifiées côté serveur à chaque invocation et à chaque filtrage d'événement ; une révocation affecte immédiatement toutes les sessions du principal (PERM-003, VALIDATED). |
| Synchronisation des états | Aucun état partagé client-à-client : chaque client reconstruit son état par GET + événements. Une action d'un client est vue par les autres via le canal d'événements. |
| Notifications | Historique côté Core (notification center, UI-EVOL-01) pour que chaque client puisse rattraper ce qu'il a manqué. |
| Événements | Diffusion à toutes les connexions autorisées ; filtrage indépendant par client. |
| Connexions interrompues | Une déconnexion n'affecte pas les autres clients ni l'état du Core ; pas d'effet de bord de session sur session (limite : actions non transactionnelles — la cohérence finale est à la charge du client via réconciliation). |

**Mono-utilisateur, multi-accès** : ce modèle est compatible avec la décision « un Orbit par utilisateur » (OQ-10, DEC-V28) — plusieurs clients et plusieurs accès simultanés (local ou distant) d'un même utilisateur, une même personnalité d'autorisation déclinée par principal de connexion (DEC-T07).
