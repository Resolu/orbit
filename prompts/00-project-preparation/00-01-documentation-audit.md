# PROMPT 00-01 — Audit croisé des documentations

| | |
|---|---|
| **Identifiant** | 00-01 |
| **Phase** | 00 — Préparation du projet |
| **Ordre** | 1 / 51 |
| **Prérequis** | Aucun |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins : il fournit les mécanismes (cycle de vie, permissions, stockage, événements, API HTTP, MCP, outils, supervision, UI) et n'implémente aucune logique métier (ARCH-001). Le projet n'existe aujourd'hui **que par sa documentation** :

- `documentation/architecture/` — architecture technique du Core et du système de plugins (journal des décisions `DEC-*` : 19 VALIDATED, 12 PROPOSED, 10 OPEN dans `19-open-questions.md`) ;
- `documentation/ui/` — spécification UX/UI du Core UI (décisions `UI-DEC-*`, règles `CUI-*`, questions ouvertes et évolutions `UI-EVOL-*` dans `19-open-questions.md`) ;
- `documentation/design-system/` — source de vérité visuelle (règles `TOKEN-*`, `COMP-*`, `PLUGIN-*`, checklist `V-01..V-37`).

Règles d'or à garder en tête pendant l'audit : ARCH-001 (pas de métier dans le Core), ARCH-002 (accès au Core via le SDK uniquement), ARCH-003 (pas de communication directe entre plugins), ARCH-004 (découverte ≠ autorisation), ARCH-005 (extension sans modification du Core), ARCH-006 (données des plugins séparées du dossier), ARCH-007 (les permissions ne sont pas une sandbox), ARCH-008 (le journal des décisions fait autorité).

## 2. Objectif

Réaliser un **audit croisé** entre l'architecture technique, la spécification UX/UI et le design system, afin d'identifier les incohérences, les décisions manquantes et les risques AVANT toute implémentation. Le résultat alimente le prompt 00-02 (décisions) et 00-03 (feuille de route).

## 3. Prérequis à vérifier

- Les trois ensembles documentaires sont présents sous `documentation/` (architecture, ui, design-system).
- Aucun code applicatif n'existe dans le dépôt (le vérifier et le noter dans le rapport).

Si un ensemble documentaire manque, s'arrêter avec le statut **BLOCKED**.

## 4. Documents à consulter

Lire intégralement :

1. `documentation/architecture/README.md` puis `01` à `19` (le `19-open-questions.md` liste les OQ-01 à OQ-10) ;
2. `documentation/ui/README.md` puis `01` à `19` (le `19-open-questions.md` liste UI-OQ-01 à 05 et UI-EVOL-01 à 04, ainsi que les incohérences déjà détectées en §4) ;
3. `documentation/design-system/README.md` (règles et checklist `V-*`), `plugins/integration.md`, `plugins/component-api.md`, `plugins/isolation.md`, `validation/checklist.md`, `tokens/README.md` (au moins la structure des tokens), `components/` et `patterns/` (registres des règles).

Aussi : explorer la structure réelle du dépôt pour distinguer ce qui existe de ce qui est seulement documenté.

## 5. Tâches à réaliser

1. **Cartographier l'existant** : inventaire des documents, de leurs règles (identifiants) et de l'état réel du dépôt (ce qui existe, ce qui est documenté, ce qui reste à développer).
2. **Audit de cohérence technique** :
   - chaque page/UI décrite dispose-t-elle des services Core nécessaires (croiser les pages `documentation/ui/04` à `14` avec les composants `documentation/architecture/03`) ?
   - les interactions décrites sont-elles réalisables avec le modèle d'exécution (arch. 02, 09) ?
   - les contrats du Plugin SDK (arch. 07) permettent-ils toutes les fonctionnalités UI demandées (notamment `ctx.ui`, `ctx.notifications`, `ctx.permissions`, `ctx.search`) ?
   - les mécanismes de navigation dynamique (UI 03, 15) sont-ils suffisamment définis pour être implémentés ?
   - les notifications (UI 13) sont-elles prises en charge par l'architecture (voir UI-EVOL-01 : le composant `NotificationCenter` n'existe pas dans arch. 03) ?
   - les permissions (arch. 12, UI 08, 17) couvrent-elles toutes les actions présentées dans l'interface ?
   - les mécanismes de stockage (arch. 15) permettent-ils de conserver tout ce que l'UI promet de persister (notifications, préférences UI, historiques) ?
3. **Audit de cohérence fonctionnelle** :
   - toute fonctionnalité Core a-t-elle une représentation UI cohérente ? (composant par composant, arch. 03 §1)
   - des fonctionnalités UI nécessitent-elles des services inexistants dans l'architecture ?
   - des redondances ? des responsabilités attribuées au mauvais composant ?
4. **Audit du système de plugins** :
   - le SDK (arch. 07) permet-il de construire les profils de plugins envisagés (arch. 04 §8) ?
   - les plugins peuvent-ils exposer pages, outils, capacités et interfaces MCP conformément au manifeste (arch. 05) et à l'UI (UI 15) ?
   - les permissions sont-elles suffisamment génériques (références `<kind>:<provider>:<name>@<major>`) ?
   - le cycle de vie (arch. 06) est-il cohérent avec les interactions UI (UI 05, 15 : retrait des pages, écrans de remplacement) ?
   - les mécanismes d'isolation et de supervision (arch. 09, 16, 17) sont-ils réalistes dans le modèle in-process ?
5. **Vérifier la cohérence des identifiants** : les règles citées par l'UI (`LC-*`, `PERM-*`, `DEC-*`…) existent-elles dans l'architecture ? Les mappings proposés (ex. états plugin → 9 états canoniques, CUI-501) sont-ils complets ?
6. **Classer les constats** en cinq catégories : incohérences bloquantes · incohérences non bloquantes · décisions manquantes (PROPOSED/OPEN à trancher) · améliorations proposées · risques techniques.
7. **Rédiger le rapport** : `prompts/reports/00-01-audit-report.md`, avec pour chaque constat : identifiant proposé (`AUD-xxx`), catégorie, documents concernés, description, impact, recommandation. Ouvrir par une synthèse exécutive et une liste des décisions à trancher en priorité.

## 6. Contraintes techniques

- **Aucune modification des documentations.** Même une coquille évidente se signale, elle ne se corrige pas.
- Ne pas trancher les décisions ouvertes : les lister et les argumenter ; le tranchage est le rôle du prompt 00-02 avec le commanditaire.
- Partir des incohérences déjà documentées (`documentation/ui/19-open-questions.md` §4, `documentation/architecture/19-open-questions.md`) et les vérifier, pas les redécouvrir.
- Ne proposer aucune implémentation : le rapport décrit des constats, pas du code.

## 7. Fichiers et composants concernés

- Créé : `prompts/reports/00-01-audit-report.md` (seul fichier autorisé en écriture).
- Aucun autre fichier ni répertoire.

## 8. Tests attendus

Sans objet (audit documentaire). Vérification de complétude à la place : chaque document des trois ensembles a été lu ; chaque composant Core (arch. 03 §1) a été croisé avec au moins une page UI ; chaque question OPEN (OQ-*, UI-OQ-*, UI-EVOL-*) apparaît dans la liste des décisions à trancher.

## 9. Critères d'acceptation

1. Le rapport existe à l'emplacement demandé et couvre les trois axes (cohérence technique, fonctionnelle, système de plugins).
2. Chaque constat est catégorisé (bloquant / non bloquant / décision manquante / amélioration / risque) et référencé aux documents concernés.
3. Les dix OQ d'architecture et les cinq UI-OQ et cinq UI-EVOL figurent dans la synthèse des décisions à trancher.
4. Les incohérences déjà documentées (UI 19 §4) sont confirmées, infirmées ou affinées — aucune ignorée.
5. Aucune documentation n'a été modifiée (le vérifier et l'affirmer dans le compte rendu).
6. Le rapport se termine par une liste priorisée des décisions pour le prompt 00-02.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des constats (nombre par catégorie et top 5 des plus critiques), chemin du rapport, liste des décisions à trancher, risques identifiés, confirmation qu'aucune documentation n'a été modifiée.

- **VALIDATED** : rapport complet, constats catégorisés et référencés, aucune documentation modifiée.
- **PARTIAL** : audit incomplet sur un axe identifié ; les restes sont listés.
- **BLOCKED** : documentation manquante ou illisible.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- Les autres fichiers de `prompts/` (README et autres prompts).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas se limiter aux incohérences déjà listées dans les `19-open-questions.md` : l'audit croise aussi des éléments que chaque document, lu isolément, ne voit pas (ex. un service Core utilisé par une page UI mais absent de arch. 03 ; un champ de manifeste requis par une règle UI mais absent du JSON Schema de arch. 05).
- Attention aux règles du design system qui contraignent l'architecture (ex. COLOR-STATE-003 interdit un état UI dédié pour `Degraded` ; KEYB-001 ferme la liste des raccourcis ; I18N-001 impose l'anglais pour les chaînes) : l'implémentation devra les respecter.
- La question du **rendu concret des pages de plugins dans l'UI Host** (code frontend d'un plugin Python : bundle servi par le Core ? runtime d'exécution dans l'hôte ?) n'est traitée nulle part de manière explicite — c'est probablement la décision manquante la plus structurante pour la phase 04. La documenter précisément dans le rapport.
