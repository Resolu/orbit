# 06 — Futur client Android

**Statut général : vision, aucun développement demandé.** Le présent document fixe les contraintes que l'architecture doit anticiper pour qu'une application Android soit ajoutée **sans modifier ni le Core ni les plugins** (principe P1).

## 1. Position

Une application Android contrôlera Orbit **à distance** : le Core Python ne tourne pas sur Android de façon réaliste, donc l'app est nécessairement un client d'une instance Orbit hébergée (machine de l'utilisateur ou serveur). Elle utilise **uniquement les interfaces publiques** du Core : même API REST, même canal d'événements, même authentification que les autres clients ([01 §3](01-technology-overview.md)).

## 2. Choix technologique envisagé

| Option | Statut | Note |
|---|---|---|
| **Kotlin natif** | **VALIDATED (piste privilégiée — commanditaire, 2026-11-28) — DEC-T06** | Intégration native des notifications système, du keystore Android, du cycle de vie applicatif mobile ; meilleur contrôle des connexions intermittentes. |
| Réutilisation de composants du frontend Vue (WebView / Capacitor) | À évaluer, non retenu par défaut | Économiserait du code d'interface (mêmes composants du design system), au prix d'une UX mobile médiocre et d'un pont JS↔natif fragile. Réévaluer après la v1 web. |
| Flutter / React Native | Non retenus | Introduiraient un troisième framework d'interface ; contraire au principe « ne pas multiplier les technologies ». |

## 3. Contraintes à anticiper dès la conception du Core

Ces besoins ne créent pas d'API Android spécifique : ils affinent des besoins déjà présents, tracés comme questions ouvertes puis **tranchés le 2026-11-28** (DEC-T08 à DEC-T16, journal [10](10-technology-decisions.md)).

| Besoin | Référence | Arbitrage |
|---|---|---|
| Authentification d'un client distant | OQ-05, [08](08-security-and-remote-access.md) | TQ-02 tranchée (DEC-T09) : clés d'API nommées révocables (DEC-V23) ; LAN sans TLS en v1 |
| Sessions, permissions, refus par défaut | ARCH-004, API-AUTH-001 | TQ-01 tranchée (DEC-T08) : session serveur par accès, révocation immédiate |
| Événements temps réel | [07](07-client-server-communication.md) | WebSocket multiplexé unique (DEC-T05) ; spécification minimale v1 (DEC-T15) |
| **Connexions intermittentes / reconnexion** | CONN-001..003 (design system) | Reconnexion automatique + réconciliation d'état par GET au-delà du journal borné |
| **Synchronisation d'état après reconnexion** | — | TQ-06 tranchée (DEC-T13) : curseur + rejeu borné depuis le journal (DEC-V24), rattrapage par GET si hors journal |
| Notifications poussées hors session | — | TQ-07 tranchée (DEC-T14) : aucune en v1 ; push Android (FCM), polling et webhooks post-v1 |
| HTTPS obligatoire | [08](08-security-and-remote-access.md) | TQ-02 tranchée (DEC-T09) : LAN sans TLS en v1 ; TLS obligatoire post-v1 pour l'accès Internet distant |
| Secrets de l'app (jeton, etc.) | OQ-07 | Keystore Android — homologue du keyring OS |
| UX mobile des demandes d'action | UI-OQ-03 (tranchée : DEC-T12, layout mobile v2) | Les confirmations de permissions (11§4, 12§3) devront être traitables depuis l'app |

## 4. Impacts sur le Core — résumé

- Aucun impact structurel : les plugins ne voient rien (ARCH-002/003) ; le multi-clients est déjà le modèle ([01 §3 P5](01-technology-overview.md)).
- Impacts de conception : le canal d'événements doit survivre aux déconnexions (curseur + rejeu borné, DEC-T13), et l'authentification doit couvrir un appareil mobile (DEC-T09). L'accès distant reste conditionné au modèle d'authentification de DEC-V23.
