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

Ces besoins ne créent pas d'API Android spécifique : ils affinent des besoins déjà présents, et sont tracés comme questions ouvertes.

| Besoin | Référence | Question |
|---|---|---|
| Authentification d'un client distant | OQ-05, [08](08-security-and-remote-access.md) | TQ-02 — jeton par appareil révocable |
| Sessions, permissions, refus par défaut | ARCH-004, API-AUTH-001 | TQ-01 — modèle de sessions |
| Événements temps réel | [07](07-client-server-communication.md) | TQ-05 — cœur du besoin mobile |
| **Connexions intermittentes / reconnexion** | CONN-001..003 (design system) | Reconnexion automatique + réconciliation d'état par GET (pas de replay infini) |
| **Synchronisation d'état après reconnexion** | — | TQ-06 : le bus mémoire best-effort (DEC-P04, OQ-06) ne rejoue pas l'historique ; la réconciliation post-reconnexion doit reposer sur des GET idempotents + un curseur d'événements |
| Notifications poussées hors session | — | TQ-07 : push Android (FCM) ou polling ; les webhooks sortants sont PROPOSED post-v1 (arch. 19) — aucune décision à ce stade |
| HTTPS obligatoire | [08](08-security-and-remote-access.md) | TQ-02 |
| Secrets de l'app (jeton, etc.) | OQ-07 | Keystore Android — homologue du keyring OS |
| UX mobile des demandes d'action | UI-OQ-03 (layout mobile minimal v2) | Les confirmations de permissions (11§4, 12§3) devront être traitables depuis l'app |

## 4. Impacts sur le Core — résumé

- Aucun impact structurel : les plugins ne voient rien (ARCH-002/003) ; le multi-clients est déjà le modèle ([01 §3 P5](01-technology-overview.md)).
- Impacts de conception : le canal d'événements doit survivre aux déconnexions (curseur, rejeu borné ou réconciliation), et l'authentification doit couvrir un appareil mobile (TQ-02). Ces deux points sont les raisons principales pour lesquelles l'accès distant est **postérieur au tranchage d'OQ-05**.
