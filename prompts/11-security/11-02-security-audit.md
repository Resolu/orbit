# PROMPT 11-02 — Audit de sécurité global

| | |
|---|---|
| **Identifiant** | 11-02 |
| **Phase** | 11 — Sécurité et durcissement |
| **Ordre** | 48 / 51 |
| **Prérequis** | 11-01 VALIDATED ; tous les prompts des phases 05 à 10 VALIDATED (05-01…05-04, 06-01…06-03, 07-01…07-03, 08-01…08-03, 09-01…09-03, 10-01, 10-02) ; 00-03 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001), dont les plugins accèdent aux mécanismes uniquement via le SDK (ARCH-002). Le modèle de confiance est assumé et documenté : les permissions contrôlent les mécanismes du SDK, pas la mémoire ni l'OS (ARCH-007, SEC-001) ; aucune promesse de containment en in-process (SEC-002) ; les plugins tiers sont recommandés en subprocess (SEC-003). Le refus par défaut et la vérification à chaque invocation structurent toutes les frontières (PERM-001, PERM-003). L'audit append-only (PERM-007) est la base de la revue de sécurité. La phase 11-01 a rendu effectifs l'identité (DEC-P08) et le chiffrement des secrets (OQ-07).

## 2. Objectif

Conduire un audit de sécurité systématique de l'implémentation existante contre les exigences de `documentation/architecture/17-security.md`, corriger les écarts limités aux composants existants, exécuter des tests de contournement, et produire un rapport final honnête : garanties et limites par mode d'exécution, mitigations en place, risques résiduels assumés.

## 3. Prérequis à vérifier

- 11-01 VALIDATED (identité et secrets effectifs).
- Les phases 05 (permissions), 06 (outils), 07 (API Gateway), 08 (MCP), 09 (notifications), 10 (monitoring) sont entièrement VALIDATED : chaque prompt 05-01 à 10-02 porte le statut VALIDATED dans `prompts/README.md` §7.
- L'AuditLog, le PermissionManager, les proxys SDK, l'ApiGateway, le McpGateway, le pipeline d'installation et le HealthMonitor existent et sont opérationnels.

Si un seul prompt des phases 05 à 10 n'est pas VALIDATED : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/17-security.md` — intégralement (modèle de confiance, surface d'attaque, limites in-process, contrôles §4, risques externes §5, dépendances §6, identité §7, mesures §8).
- `documentation/architecture/12-permissions-and-authorization.md` — politique par défaut (§3), identité (§4), audit (§7), quotas (§8).
- `documentation/ui/17-security-and-permissions.md` — §5 et §6 (CUI-1701 à CUI-1706 : contenus de plugins, demandes interactives).
- `documentation/architecture/08-plugin-installation.md` — §5 (dépendances, rapport d'installation) et §8 (scénarios d'erreur).
- `documentation/architecture/19-open-questions.md` — OQ-04 (signature et provenance ; recommandation b : empreinte des installations dans l'audit).
- `prompts/reports/decisions-journal.md` — statuts tranchés de OQ-04, OQ-05, OQ-09 et des décisions SEC-* si pertinentes.

## 5. Tâches à réaliser

1. **Validation des entrées sur toutes les frontières** : inventorier les frontières (routes API des plugins, API d'administration `/api/core/*`, invocations d'outils, capacités inter-plugins, MCP entrant et sortant, fichiers de configuration et manifestes) et vérifier que chaque entrée est validée par schéma avant d'atteindre le code plugin (TOOL-001, API-ERR-002). Compléter les validations manquantes.
2. **Refus par défaut vérifié par type de principal** : pour chaque principal (`plugin:<id>`, `core`, `http-client:<nom>`, `mcp-client:<nom>`, `user`), exécuter un test prouvant le refus par défaut (PERM-001, API-AUTH-001) sur chaque type d'objet (outil, capacité, API, événement, MCP, secrets) — y compris l'espace propre `plugin.<id>.*` autorisé par défaut.
3. **Audit complet des accès et refus** : vérifier que chaque accès accordé ET refusé sur chaque frontière produit une entrée d'AuditLog (horodatage, principal, objet, décision, contexte, résultat), et que les refus répétés alimentent les alertes (17 §8.4).
4. **Rapport d'installation explicite (SEC-005)** : vérifier que l'installation présente les paquets à installer, les permissions recommandées et les outils `dangerous` dans un écran de décision unique ; compléter les manques ; l'empreinte des paquets et du dossier installé est journalisée dans l'audit (OQ-04 recommandation b, 17 §6).
5. **Contenu des plugins traité comme donnée** : vérifier côté UI Host que tout texte de plugin est échappé/tronqué (SEC-006, CUI-1705), que l'isolation PLUGIN-ISO-001..006 tient (pas de CSS global, pas de montage hors racine, superpositions via API uniquement), et que les demandes d'action sont protégées (CUI-1706 : identité de l'émetteur, une seule réponse valide, transitions réservées, expiration côté Core).
6. **Quotas** : vérifier l'application des quotas de fréquence et de taille (12 §8) sur les invocations inter-plugins, outils et API, avec `QuotaExceeded` et journalisation.
7. **Tests de contournement documentés** : écrire et exécuter des tentatives de contournement — accès direct au stockage interne d'un plugin par un autre, monkey-patching des proxys, invocation sans passage par le SDK — et vérifier ce qui est détecté (accès direct au stockage, threads non inventoriés détectés au Stop, incohérences principal/invocation) ; chaque tentative reçoit un verdict : contenue, détectée a posteriori, ou non détectée (limité assumé, 17 §2–3).
8. **Réponses d'erreur sans fuite** : auditer les formats d'erreur de toutes les frontières : jamais de stack trace ni de chemin système (API-ERR-002, ERR-003) ; corriger les fuites trouvées.
9. **Rapport final honnête** : rédiger `prompts/reports/11-02-security-audit-report.md` : garanties et limites par mode d'exécution (in-process vs subprocess — ARCH-007, SEC-001/002), mitigations en place (17 §8), risques résiduels assumés (chaîne d'approvisionnement pip 17 §6, code malveillant hors garantie), verdict de chaque test de contournement, liste des écarts traités et des écarts assumés.
10. **Corrections limitées** : toute correction se restreint aux composants existants ; toute évolution d'architecture (nouveaux composants, changement de modèle de confiance, signature OQ-04 option c) est PROPOSÉE dans le rapport, jamais appliquée sans validation.

## 6. Contraintes techniques

- Aucune modification de `documentation/` ; toute correction documentaire nécessaire figure dans le rapport comme proposition.
- En cas de modification imprévue d'un composant d'une phase précédente : expliquer pourquoi, identifier les conséquences, proposer la correction, et demander validation si une décision VALIDATED est remise en cause.
- Ne jamais présenter les permissions comme une sandbox, dans le code, l'UI ou le rapport (SEC-001/002, mandat 17 §1).
- Les quotas sont un mécanisme de stabilité, pas de sécurité : ne pas les présenter comme une protection (12 §8).
- OQ-04 : appliquer l'option tranchée dans `prompts/reports/decisions-journal.md` ; l'infrastructure de clés n'est pas introduite sans décision.
- Pas de commit ni de push git automatiques ; code typé, TDD, gestion explicite des erreurs.

## 7. Fichiers et composants concernés

- Créé : `prompts/reports/11-02-security-audit-report.md` (rapport d'audit).
- Créés : tests de sécurité (répertoire de tests dédié, ex. `tests/security/`).
- Modifiés au besoin : validations d'entrée, AuditLog, pipeline d'installation (rapport + empreinte), formats d'erreur, UI Host (échappement, isolation), configuration des quotas — dans les composants existants des phases 05 à 10 uniquement.

## 8. Tests attendus

- **Matrice de refus par défaut** : principal × type d'objet, chaque cellule exécutée (refus attendu sauf exceptions documentées de 12 §3).
- **Cas d'échec obligatoires** :
  - client HTTP externe sans clé → `UNAUTHENTICATED` ; avec clé mais sans grant → `PERMISSION_DENIED`, deux entrées d'audit distinctes ;
  - plugin invoquant une capacité révoquée à l'invocation suivante → `PermissionDenied` immédiat (PERM-005) ;
  - payload invalide sur outil et route API → rejet avant le code plugin (TOOL-001, API-ERR-002) ;
  - tentative d'accès direct au stockage d'un autre plugin → verdict documenté (contenue ou non-détectée assumée) ;
  - monkey-patching d'un proxy → détectable dans l'audit ou limité assumé, documenté ;
  - dépassement de quota → `QuotaExceeded` + journalisation, service non dégradé ;
  - libellé de plugin contenant HTML/script → rendu inerte côté UI (CUI-1705) ;
  - réponse d'erreur suite à exception plugin : aucune stack trace ni chemin système présent.
- **Suite de régression** : les tests existants des phases 05 à 10 restent verts après les corrections.

## 9. Critères d'acceptation

1. Chaque frontière listée applique une validation d'entrée par schéma avant le code plugin.
2. La matrice de refus par défaut est complète et verte pour les cinq types de principaux.
3. Chaque accès et refus de la matrice produit une entrée d'AuditLog vérifiable.
4. L'installation présente le rapport SEC-005 et l'empreinte du dossier installé figure dans l'audit.
5. Les tests de contournement sont exécutés et chacun porte un verdict explicite dans le rapport.
6. Aucune réponse d'erreur n'expose de stack trace ni de chemin système (tests verts).
7. Le rapport final distingue garanties, limites et risques résiduels par mode d'exécution, sans surpromesse.
8. Toute correction appliquée se limite aux composants existants ; les évolutions proposées ne sont pas implémentées.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé ; synthèse de l'audit (écarts traités / écarts assumés) ; résultats des tests de contournement avec verdicts ; liste des corrections appliquées (fichiers) ; propositions d'évolution non appliquées ; risques résiduels ; chemins du rapport et des tests.

- **VALIDATED** : audit complet, écarts traités ou explicitement assumés, rapport honnête, tests verts.
- **PARTIAL** : un axe couvert partiellement, avec restes listés et justification (ex. environnement sans subprocess).
- **BLOCKED** : composant prérequis absent, ou écart bloquant nécessitant une évolution d'architecture non validée.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- `prompts/README.md` et les autres fichiers de `prompts/` (hors rapport produit).
- Les décisions VALIDATED : SEC-001, SEC-002, ARCH-007, PERM-001/003/005, DEC-V05, DEC-V11.
- Le modèle de confiance et le périmètre des permissions (aucune « sandbox » ajoutée, aucun changement d'ARCH-007).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le piège principal est la sur-promesse : le rapport MUST nommer explicitement ce qui n'est pas contenu en in-process (mémoire partagée, crash natif, boucle bloquée, contournement délibéré — 17 §3) et ce que le subprocess ne couvre pas (droits OS du compte utilisateur — 09 §4.2).
- Ne pas transformer l'audit en refonte : une découverte majeure (ex. frontière sans contrôle) se corrige dans le composant existant ou se propose comme évolution ; elle ne se résout pas silencieusement.
- Les tests de contournement en in-process peuvent déstabiliser le processus de test (monkey-patching, threads) : les isoler dans des processus de test séparés quand nécessaire.
- L'empreinte d'installation (OQ-04 b) est une traçabilité, pas une authenticité : le rapport doit le dire.
- Vérifier aussi les chemins non SDK : configuration (`config/orbit.toml`), espace de données, WebSocket d'événements — des entrées oubliées y sont fréquentes.
