# PROMPT 01-05 — LoggingSystem et taxonomie d'erreurs

| | |
|---|---|
| **Identifiant** | 01-05 |
| **Phase** | 01 — Fondations |
| **Ordre** | 8 / 51 |
| **Prérequis** | 00-03 VALIDATED · 01-02 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001). Tout le Core dépend du LoggingSystem (arch. 03 §8) : logs structurés par composant et par plugin, corrélation des requêtes et invocations. Deux principes structurels : les **logs sont diagnostiques et rotatifs**, l'**AuditLog est une preuve append-only** (arch. 12 §7) — ce sont deux systèmes distincts, et l'audit arrive en phase 05. Les secrets ne sont jamais loggés en clair (SEC-004). Les erreurs traversent les frontières sous forme **structurée** (code canonique, message, détails, corrélation), jamais en stack brute côté consommateur (API-ERR-001/002).

## 2. Objectif

Implémenter le `LoggingSystem` (logging stdlib, format structuré JSON en fichier, lisible en console, loggers hiérarchiques par composant et par plugin, corrélation, rotation) et le modèle d'erreur structuré partagé du Core avec les codes canoniques de arch. 10 §9.

## 3. Prérequis à vérifier

- Les prompts **00-03** et **01-02** sont VALIDATED : bootstrap et registre de services opérationnels (le LoggingSystem doit être initialisé le plus tôt possible dans la séquence de démarrage).
- `prompts/reports/decisions-journal.md` disponible (aucune décision PROPOSED ne conditionne directement ce prompt ; le format de logs « logging stdlib + handlers structurés » est marqué PROPOSED dans arch. 02 §5 — vérifier son statut dans le journal, sinon le trancher en préambule avec le commanditaire).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/03-core-components.md` — §6 (Logging System : stdlib, loggers hiérarchiques, format JSON, champs de corrélation, contexte automatique, rétention), §1 (contrat/responsabilité : le LoggingSystem n'est pas un journal d'audit).
- `documentation/architecture/10-api-gateway.md` — §9 (format commun d'erreur et **codes canoniques** : `NOT_FOUND`, `PLUGIN_INACTIVE`, `CAPABILITY_UNAVAILABLE`, `UNAUTHENTICATED`, `PERMISSION_DENIED`, `VALIDATION_FAILED`, `RATE_LIMITED`, `PLUGIN_ERROR`, `TIMEOUT`, `INTERNAL`).
- `documentation/architecture/16-monitoring-and-errors.md` — §2 (conversion des exceptions en erreurs structurées), §8 (historique des erreurs — alimenté plus tard par le HealthMonitor, ne pas l'implémenter ici).
- `documentation/architecture/17-security.md` — §4 (« Secrets jamais loggés (masquage dans le LoggingSystem) »), §9 (SEC-004).
- `documentation/architecture/12-permissions-and-authorization.md` — §7 (distinction logs / AuditLog, contexte d'architecture seulement).
- `prompts/reports/development-conventions.md` — conventions de tests.

## 5. Tâches à réaliser

1. **Fondation logging** : configuration centralisée de la `logging` stdlib — handler fichier **JSON structuré** (`<orbit-home>/logs/orbit.log`) et handler console **lisible** (niveau et format distincts) ; niveaux configurables (global, par composant, par plugin — la valeur vient de la configuration, cf. section `[logs]` de arch. 15 §2.1).
2. **Loggers hiérarchiques** : `orbit.core.<composant>` pour le Core (ex. `orbit.core.http`, `orbit.core.events`) et `orbit.plugins.<id>` pour les plugins ; API d'obtention de logger dans le registre de services.
3. **Corrélation** : champs de corrélation portés dans chaque enregistrement JSON : `request_id` (API), `invocation_id` (capacité), `plugin_id`, `event_id`. Mécanisme d'injection par **contextvars** avec API interne explicite (`bind_context`/scope) ; l'injection **automatique** côté SDK (proxy qui attache `plugin_id`/`invocation_id`, arch. 03 §6) sera branchée en phase 03 — livrer ici le mécanisme, pas le proxy.
4. **Rotation et rétention** : rotation par taille ou temps (choix documenté), rétention en jours configurable (`logs.retention_days`, défaut 14), purges journalisées.
5. **Modèle d'erreur structuré** : exception de base partagée du Core (ex. `OrbitError`) portant `code` (canonique), `message`, `details` (schématisé, optionnel), `request_id` (optionnel, corrélation) ; sous-classes ou fabriques pour les codes canoniques de arch. 10 §9 ; enregistrement des codes dans un catalogue fermé (un code non catalogué est une erreur de développement).
6. **Rendu des erreurs** : fonction de conversion exception → représentation structurée (JSON) utilisée par les futures frontières (API, IPC, SDK) ; garantie API-ERR-002 : ni stack trace ni chemins système dans la représentation exposée — les stacks restent dans les logs du Core au niveau approprié.
7. **Masquage des champs sensibles (SEC-004)** : mécanisme de filtrage des enregistrements de log — champs par nom (`password`, `token`, `secret`, `authorization`, liste extensible) et valeurs reconnues comme secrets, remplacés par une marque (ex. `[REDACTED]`) ; appliqué au formateur JSON (dernière ligne de défense avant écriture).
8. **Distinction logs / AuditLog** : documenter dans le code et le README de développement que ce composant n'est **pas** l'AuditLog (12 §7) ; ne pas implémenter l'audit (phase 05, prompt 05-01).
9. **Intégration** : enregistrement dans le registre de services de 01-02, initialisation précoce dans la séquence de démarrage (avant les autres composants) ; logs de démarrage/arrêt déjà produits par 01-02 passent par ce système.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est signalée, jamais appliquée.
- **Modifications imprévues** : l'adaptation de 01-02 (initialisation du LoggingSystem tôt, logs existants routés) est prévue et signalée ; toute autre modification d'un composant de phase précédente suit la procédure : expliquer, conséquences, correction proposée, validation humaine si une décision VALIDATED est remise en cause.
- **Git** : état vérifié avant modification ; **aucun commit ni push automatique**.
- SEC-004 (secrets jamais en clair dans les logs), API-ERR-001/002 (pas d'exception brute ni de stack/chemin exposés), CORE-001, MON-006 (tout incident a une conséquence explicite — s'appliquera au HealthMonitor, pas dans ce prompt).
- Pas de dépendance à un système de logging tiers : stdlib + formateurs internes (choix arch. 02 §5).
- Ne pas implémenter : AuditLog, historique d'incidents persistant, proxys SDK d'injection automatique, hooks de logging des plugins.

## 7. Fichiers et composants concernés

```text
core/…/logging/
├── system.py       (LoggingSystem : configuration des handlers, rotation, rétention)
├── formatters.py   (formateur JSON fichier + console lisible + masquage SEC-004)
└── context.py      (contextvars de corrélation : request_id, invocation_id, plugin_id, event_id)
core/…/errors.py    (OrbitError, codes canoniques, conversion structurée)
tests/unit/…        (format, corrélation, masquage, rotation, codes)
tests/integration/… (logs produits par le bootstrap de 01-02)
```

## 8. Tests attendus

Tests unitaires (fichiers de logs temporaires) :

- **Format** : une entrée de log fichier est du JSON valide avec horodatage UTC, niveau, logger, message, champs de corrélation ; la console reste lisible (non JSON).
- **Corrélation** : `bind_context(request_id=…)` — toutes les entrées émises dans le scope portent le `request_id` ; imbrication de scopes (plugin_id + invocation_id) correctement fusionnée et restaurée.
- **Masquage (SEC-004)** : un log contenant un champ `token` ou `password` est écrit avec la valeur masquée ; un secret fourni sous une clé arbitraire enregistrée comme sensible est également masqué ; le masquage s'applique aussi au message lui-même quand une valeur sensible y est injectée.
- **Rotation/rétention** : dépassement de taille → rotation créant un nouveau fichier, anciens fichiers conservés selon la rétention configurée ; purge après expiration.
- **Erreurs structurées** : `OrbitError` avec code canonique sérialisée au format attendu ; code inconnu refusé ; **garantie API-ERR-002** : la représentation structurée ne contient ni stack ni chemin système, même si l'exception d'origine en porte.
- **Cas d'échec** : exception pendant le formateur (payload non sérialisable) ne doit jamais casser l'application (repli sur représentation minimale journalisée).

## 9. Critères d'acceptation

1. Les logs du Core sont écrits en JSON structuré en fichier et lisibles en console, via la `logging` stdlib.
2. Les loggers hiérarchiques `orbit.core.<composant>` et `orbit.plugins.<id>` existent et sont utilisables par les composants.
3. Les champs de corrélation (request_id, invocation_id, plugin_id, event_id) sont injectés par le mécanisme de contexte et présents dans les enregistrements.
4. La rotation et la rétention sont configurables et testées.
5. Le modèle d'erreur structuré (code canonique catalogué, message, details, request_id) est en place et conforme à arch. 10 §9.
6. Aucun champ sensible ne sort en clair dans les logs (SEC-004, testé).
7. La distinction logs/AuditLog est documentée ; l'audit n'est pas implémenté.
8. Commande unique verte ; aucune documentation modifiée ; aucun commit ni push.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés/supprimés, composants concernés, tests exécutés et résultats (y compris masquage et API-ERR-002), critères d'acceptation avec preuve, risques identifiés, décisions nécessitant une intervention humaine (ex. statut du choix « stdlib + handlers structurés » si absent du journal).

- **VALIDATED** : logging et modèle d'erreurs conformes à arch. 03 §6 et 10 §9, tests verts.
- **PARTIAL** : travail partiel, restes listés.
- **BLOCKED** : prérequis manquant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Les composants 01-03 (bus) et 01-04 (configuration) hors branchement de lecture de la section `[logs]` (procédure « modifications imprévues » sinon).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le masquage doit être une dernière ligne de défense côté formateur : un composant qui logge une valeur sensible par erreur ne doit pas la propager (SEC-004).
- Ne pas implémenter l'injection automatique côté SDK (proxys) : elle arrive en phase 03 et dépendra du mécanisme de contexte livré ici — son API doit donc être stable et documentée.
- Les chemins d'accès aux fichiers dans les logs sont utiles au diagnostic interne mais interdits dans les représentations d'erreur exposées (API-ERR-002) : séparer clairement les deux rendus.
- L'AuditLog n'est pas un handler de logging : ne pas pré-implémenter un « mode audit » dans ce système (12 §7, phase 05).
- Attention aux écritures concurrentes : le handler fichier doit être sûr vis-à-vis des threads de l'executor (01-02) et de la boucle asyncio.
