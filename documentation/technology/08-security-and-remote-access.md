# 08 — Sécurité et accès distant

Ce document fixe les **principes** de sécurité du modèle multi-clients. Il complète [`documentation/architecture/17-security.md`](../architecture/17-security.md) (modèle de confiance, surface d'attaque des plugins) et [`documentation/architecture/10-api-gateway.md`](../architecture/10-api-gateway.md) §8 (authentification de l'API). Il **ne définit pas de protocole d'authentification complet** — les détails relèveront d'une documentation de sécurité dédiée (OQ-05).

## 1. Posture par défaut : local

| Principe | Détail | Statut |
|---|---|---|
| **Bind loopback par défaut** | Le serveur n'écoute que `127.0.0.1` (15§2.1). Le client desktop et l'UI web sur la machine hôte fonctionnent sans aucune configuration. | VALIDATED par défaut de config existante |
| **Accès réseau = activation explicite** | L'exposition au réseau local (et a fortiori à Internet) est une option de configuration explicite, dédiée, jamais un défaut. Tant qu'elle n'est pas activée, aucun port n'est joignable hors loopback. | **VALIDATED — DEC-T09** |
| **Exposition v1 : loopback + LAN sans TLS** | En v1, l'accès au réseau local est possible sans TLS (« au plus simple », DEC-T09) : bind configurable, activation explicite, authentification par le modèle DEC-V23 (clés d'API nommées révocables) + sessions (DEC-T08). Le TLS est reporté post-v1 et sera **obligatoire pour tout accès Internet distant**. | **VALIDATED — DEC-T09** |

## 2. Authentification centralisée par le Core

- Un seul point d'authentification : l'ApiGateway (GLOB-001). Aucun client ne s'authentifie auprès d'un plugin, et un plugin ne fait jamais d'authentification de client final — le principal authentifié est transmis par le Core au handler (PERM-004).
- Le modèle cible suit la décision OQ-05 (VALIDATED — DEC-V23) : **jeton local** pour les clients de la machine (UI web locale, desktop), **clés/jetons nommés par consommateur, révocables** pour les clients distants ; OAuth2/OIDC seulement si l'exposition réseau le justifie (post-v1).
- **Sessions** : chaque client authentifié détient une session révocable (DEC-T08 : session serveur par accès, expiration glissante ~7 j d'inactivité) ; la révocation est immédiatement effective sur les requêtes (PERM-003) et sur les connexions WebSocket (fermeture à la révocation).

## 3. Autorisations et protection des API

| Contrôle | Détail |
|---|---|
| Vérification côté serveur | L'UI n'est jamais une frontière de sécurité (CUI-004) ; toute décision d'autorisation est prise par le Core, à chaque invocation (ARCH-004, VALIDATED). |
| Refus par défaut | Tout principal externe (client distant, client MCP, script) est refusé par défaut (API-AUTH-001, PERM-001). |
| Découverte ≠ autorisation | L'inventaire des capacités est public ; l'invocation est autorisée (ARCH-004). |
| Filtrage des événements | Le canal d'événements est filtré par les permissions du client **côté Core** ([07 §2](07-client-server-communication.md)). |
| Validation des entrées | Schémas obligatoires avant d'atteindre le code plugin, y compris les en-têtes d'authentification (17§4). |
| Pas d'accès direct aux composants internes des plugins | Seules les routes exposées via l'ApiGateway existent (`/api/plugins/...`, versionnées) ; pas de port plugin (GLOB-002), pas d'accès au stockage ni au processus d'un plugin depuis un client. |
| Audit | Chaque requête et chaque décision (accord **et** refus) journalisées (PERM-007) ; pertinence accrue en contexte multi-clients/distant. |
| Pas de fuite d'erreurs | Pas de stack trace ni chemin système dans les réponses (API-ERR-002). |

## 4. Connexions WebSocket

- Authentification **à l'établissement** de la connexion (jeton de session), et ré-application des autorisations au filtrage de chaque événement — une connexion établie n'est pas une autorisation permanente.
- À la révocation du principal ou de la session : fermeture de la connexion par le Core.
- Origin / CORS : le frontend servi par le Core est **same-origin** (DEC-T04) ; un client desktop Tauri présente une origine spécifique (asset embarqué) — politique d'origines tranchée avec le modèle de sessions (DEC-T08 : origine du Core + origine Tauri, liste configurable ; détails d'enveloppe : DEC-T15).

## 5. Surface d'attaque ajoutée par les clients distants

Compléments au modèle de 17§2 (qui traite plugins, subprocess et MCP externe, mais pas les clients HTTP distants) :

- Un client distant compromis n'obtient que les droits de son principal (refus par défaut, grants explicites) — **pas** les droits de l'UI locale.
- L'exposition réseau élargit la surface à des attaquants sans accès à la machine : TLS, politique d'origines, protection contre l'abuse de fréquence (quotas, 12§8), et une taille de réponse maîtrisée (pagination) deviennent des contrôles de première ligne.
- Les secrets (OQ-07 : keyring OS côté Core, keystore côté Android) ne transitent jamais dans les URL, les logs ni les événements diffusés.

## 6. Ce qui reste ouvert

Toute la partie opérationnelle (format de jeton, durée des sessions, rotation, éventuel IdP) est volontairement hors de ce document : voir [11-open-questions.md](11-open-questions.md) TQ-01, TQ-02 et l'OQ-05 d'architecture.
