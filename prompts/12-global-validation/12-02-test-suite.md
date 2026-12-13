# PROMPT 12-02 — Suite de tests globale

| | |
|---|---|
| **Identifiant** | 12-02 |
| **Phase** | 12 — Validation globale |
| **Ordre** | 50 / 51 |
| **Prérequis** | 00-03, 12-01 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) dont les composants (cycle de vie, permissions, stockage, API, MCP, outils, notifications, supervision, UI) ont été construits phases après phases et validés par des tests locaux à chaque prompt. La consolidation finale exige une suite globale qui démontre les garanties d'ensemble : cycle de vie robuste avec compensation Core (LC-003, LC-005), permissions vérifiées à chaque invocation (PERM-003), compatibilité déclarative (18 : `orbit.min/max`, `apiVersion`, `sdk.min`, majors de capacités), supervision best-effort assumée (MON-005), et récupération à état cohérent après crash. Le plugin complet d'exemple (12-01) fournit le cas E2E de référence.

## 2. Objectif

Consolider et compléter l'ensemble des tests du projet en une suite unique, organisée par catégorie, exécutable par une commande unique documentée et intégrée à une intégration continue locale ; produire un compte rendu synthétisant les résultats par catégorie.

## 3. Prérequis à vérifier

- 12-01 VALIDATED : le plugin complet d'exemple (et son partenaire fournisseur) est présent sous `plugins/` et fonctionnel.
- Les phases 01 à 11 sont VALIDATED : les tests unitaires et d'intégration existants de chaque composant sont présents et verts à l'inventaire initial.
- L'outillage de test de la phase 01-01 (pytest ou équivalent tranché) est en place.

Si des tests existants échouent à l'inventaire : le signaler et les corriger dans le périmètre des composants existants avant de compléter ; si la correction exige une évolution d'architecture, s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/18-versioning-and-compatibility.md` — §3 (tableau de compatibilité croisée), §4 (refus de compatibilité), §6 (garanties d'évolutivité).
- `documentation/architecture/06-plugin-lifecycle.md` — §6 (cas d'échec pendant les transitions et compensations), §3.2 (limites du déchargement Python), §4 (timeouts de référence).
- `documentation/architecture/16-monitoring-and-errors.md` — §9 (scénarios de référence de supervision), §2 (modes de détection par type de défaillance).
- `documentation/architecture/08-plugin-installation.md` — §8 (scénarios d'erreur d'installation : dossier partiel, doublons, modifications pendant transitions).
- `documentation/architecture/11-capability-system.md` et `documentation/architecture/12-permissions-and-authorization.md` — pour les invariants à couvrir (CAP-001..005, PERM-001..008).
- Tests existants du dépôt (inventaire préalable) et `prompts/reports/11-02-security-audit-report.md` (tests de sécurité à réintégrer dans la suite).

## 5. Tâches à réaliser

1. **Inventaire et consolidation** : recenser les tests existants par composant (phases 01–11), les regrouper dans une arborescence cohérente (`tests/unit/`, `tests/integration/`, `tests/e2e/`, `tests/lifecycle/`, `tests/permissions/`, `tests/compatibility/`, `tests/resilience/`, `tests/recovery/`, `tests/security/`), éliminer les doublons, réparer les tests cassés ou obsolètes.
2. **Tests unitaires et d'intégration par composant** : vérifier la couverture des contrats publics de chaque composant (PluginRegistry, PluginLoader, LifecycleManager, InstallationWatcher, PermissionManager, registres, ToolManager, ApiGateway, McpGateway, NotificationCenter, HealthMonitor, StorageManager, proxys SDK) ; compléter les trous sur les contrats publics documentés.
3. **Tests E2E** : la vertical slice (§6 de la feuille de route) et le scénario complet du plugin d'exemple (12-01, incluant 11 §8).
4. **Tests de cycle de vie** : chaque cas d'échec de 06 §6 avec vérification de la compensation Core — timeout Initialize avec rétrogradation des inscriptions partielles, exception `on_start` avec retrait des capacités, timeout `on_stop` avec arrêt forcé, pause échouée, plugin supprimé pendant une transition, dépendance manquante au Load — et les invariants LC-001..009 (une transition à la fois, état stable après échec, capacités retirées avant `on_stop`).
5. **Tests de permissions** : découverte ≠ autorisation (CAP-001), révocation immédiate effective à l'invocation suivante (PERM-005), refus par défaut par principal (PERM-001), quotas avec `QuotaExceeded` (12 §8), audit des accès et refus (PERM-007), aucun auto-octroi possible (SDK-004, DEC-V11).
6. **Tests de compatibilité (18)** : plugin refusé hors plage `orbit.min/max` (bornes incluses/excluses), `apiVersion` inconnue ou supérieure refusée avec message lisible, `sdk.min` trop récent refusé, coexistence de deux majors de capacité avec grants distinctes (COMPAT-003 : passer de `@1` à `@2` exige une nouvelle autorisation), plugin sans `orbit.max` compatible tant que `apiVersion` est reconnue (MANIFEST-003).
7. **Tests de résistance (16 §9, 08 §8)** : plugin malformé (manifeste corrompu, fabrique absente, exception à l'import), handler en timeout, boucle bloquée par un plugin sync (lag de boucle détecté), crash de subprocess (exit/OOM → incident → restart → auto-disable après N échecs), transitions concurrentes rejetées (LC-001), dossier modifié ou supprimé pendant une transition (LC-009), dossier partiel pendant la copie (INSTALL-002).
8. **Tests de récupération** : arrêt brutal du processus Orbit pendant des plugins actifs, redémarrage, vérification de l'état cohérent (états persistés, grants conservées, données `data/plugins/<id>/` intactes, notifications persistées, aucun état transitoire résiduel — LC-003, LC-004).
9. **Intégration continue locale** : configuration (ex. pipeline local, pre-commit, script `scripts/run-tests.sh` ou équivalent) exécutant la suite complète ; objectifs de couverture définis sur les contrats publics (modules internes exclus), mesurés et rapportés ; commande unique documentée (README du dépôt ou `docs-dev/` naissant — sans y écrire la doc développeur, réservée à 12-03).
10. **Compte rendu par catégorie** : le rapport final synthétise nombre de tests, succès/échecs, couverture par composant, écarts restants et risques.

## 6. Contraintes techniques

- Aucune modification de `documentation/` ; aucune modification du comportement des composants : un test qui révèle un défaut se corrige dans le composant existant (ou le test), jamais par un contournement dans le test.
- En cas de modification imprévue d'un composant d'une phase précédente : expliquer pourquoi, identifier les conséquences, proposer la correction, et demander validation si une décision VALIDATED est remise en cause.
- Les limites assumées ne sont pas des échecs : un test documentant une non-garance (in-process : crash natif, boucle bloquée non interrompible — MON-005, 06 §3.2) est valide s'il vérifie le comportement documenté (incident, recommandation subprocess), pas une impossibilité.
- Les tests de résistance utilisant subprocess/rlimits doivent se dégrader proprement sur un environnement sans ces mécanismes (marqués et justifiés, pas silencieusement sautés).
- Pas de commit ni de push git automatiques ; tests déterministes (pas de dépendance réseau réelle, pas de dépendance à l'horloge murale non contrôlée).

## 7. Fichiers et composants concernés

- `tests/` : arborescence par catégorie (tâche 1), conftest partagé, fixtures (plugins factices réutilisables).
- `scripts/run-tests.sh` (ou équivalent) et configuration CI locale (ex. `.github/workflows/` si l'équipe le souhaite, sinon script local documenté).
- Corrections ciblées éventuelles dans les composants existants des phases 01–11.

## 8. Tests attendus

Sans objet : ce prompt EST la suite de tests. Vérification de complétude à la place :

- chaque cas d'échec de 06 §6 possède un test nommé qui vérifie l'état résultant ET la compensation ;
- chaque ligne du tableau de compatibilité de 18 §3 possède un test ;
- chaque scénario de référence de 16 §9 possède un test ;
- chaque scénario d'erreur de 08 §8 possède un test ;
- la suite s'exécute par une commande unique documentée, en un temps raisonnable, sans ordre implicite entre les catégories.

## 9. Critères d'acceptation

1. La suite complète s'exécute par une seule commande documentée et se termine sans échec.
2. Les huit catégories (unitaire, intégration, E2E, cycle de vie, permissions, compatibilité, résistance, récupération) sont toutes peuplées et rapportées séparément.
3. Chaque cas d'échec de 06 §6 est couvert avec vérification de la compensation Core.
4. Les invariants de permissions (CAP-001, PERM-001/003/005/007) et de compatibilité (COMPAT-001/003, MANIFEST-003) sont couverts par des tests explicites.
5. Un test de récupération démontre un état cohérent après crash et redémarrage d'Orbit.
6. La couverture des contrats publics est mesurée et atteint les objectifs définis dans le compte rendu (avec justification de tout objectif non atteint).
7. L'intégration continue locale est en place et verte.
8. Le compte rendu contient le résumé des résultats par catégorie.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé ; tableau des résultats par catégorie (nombre, succès, échecs) ; couverture par composant ; liste des corrections appliquées aux composants (avec justification) ; tests marqués et justifiés (environnement limité) ; temps d'exécution de la suite ; risques restants.

- **VALIDATED** : suite complète verte, catégories couvertes, couverture atteinte, CI locale verte.
- **PARTIAL** : suite verte avec des objectifs de couverture ou des tests environnement-dépendants non atteints, restes listés et justifiés.
- **BLOCKED** : un défaut révélé nécessite une évolution d'architecture non validée, ou un composant prérequis est manquant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- `prompts/README.md` et les autres fichiers de `prompts/`.
- Le plugin d'exemple de 12-01 et les plugins des phases précédentes (sauf correction justifiée et validée dans le compte rendu).
- Les décisions VALIDATED : LC-003/007/008, PERM-003/005, MON-005, DEC-V02/V04.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- La consolidation ne doit pas masquer les limites : un test qui « passe » en contournant la vérification (mock du PermissionManager, horloge simulée partout) donne une fausse confiance — les mocks MUST être ciblés et documentés.
- Les tests de transitions concurrentes sont intrinsèquement instables : les rendre déterministes (événements injectés, pas de sleep) ; un test instable est un défaut de test, pas un fléau accepté.
- Attention aux tests de récupération : ils manipulent l'état persistant (`data/`) ; chaque test MUST partir d'un état isolé (répertoire temporaire par test) pour rester réexécutables.
- Ne pas confondre couverture de lignes et couverture de contrats : l'objectif porte sur les contrats publics (interfaces SDK, API d'administration, formats d'erreur), pas sur un pourcentage global cosmétique.
- Le temps d'exécution compte : une suite de plus de quelques minutes décourage la CI locale ; prévoir des marqueurs (rapide/complet) tout en gardant la commande unique pour la suite complète.
