# PROMPT 00-02 — Décisions d'architecture et tranchage des questions ouvertes

| | |
|---|---|
| **Identifiant** | 00-02 |
| **Phase** | 00 — Préparation du projet |
| **Ordre** | 2 / 51 |
| **Prérequis** | 00-01 VALIDATED |
| **Statut** | En cours |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001 : aucun concept métier dans le Core). La documentation distingue trois statuts de décision : **VALIDATED** (contrainte), **PROPOSED** (recommandation à valider avant implémentation), **OPEN** (décision requise avant d'implémenter la partie concernée). Aucune décision PROPOSED ou OPEN ne doit être implémentée sans avoir été tranchée avec le commanditaire.

Le prompt 00-01 a produit `prompts/reports/00-01-audit-report.md` : rapport d'audit croisé listant les incohérences et les décisions à trancher. Ce prompt s'appuie dessus.

## 2. Objectif

Conduire le commanditaire à trancher **toutes** les décisions PROPOSED et OPEN, puis produire un journal consolidé `prompts/reports/decisions-journal.md` qui devient la référence des choix techniques pour toute la chaîne de prompts.

## 3. Prérequis à vérifier

- `prompts/reports/00-01-audit-report.md` existe et son prompt 00-01 est VALIDATED.
- Le rapport d'audit contient la liste des décisions à trancher.

Sinon : s'arrêter avec **BLOCKED** et demander l'exécution de 00-01.

## 4. Documents à consulter

- `prompts/reports/00-01-audit-report.md` (audit croisé — entrée principale).
- `documentation/architecture/README.md` §4 (journal des décisions), `10-api-gateway.md` (DEC-P01), `09-runtime-and-dependencies.md` (DEC-P02, DEC-P07), `05-plugin-manifest.md` (DEC-P03), `03-core-components.md` (DEC-P04), `15-configuration-and-storage.md` (DEC-P05, DEC-P06), `12-permissions-and-authorization.md` et `17-security.md` (DEC-P08), `11-capability-system.md` (DEC-P09), `18-versioning-and-compatibility.md` (DEC-P10), `16-monitoring-and-errors.md` (DEC-P11), `14-tool-system.md` (DEC-P12), `19-open-questions.md` (OQ-01 à OQ-10, recommandations incluses).
- `documentation/ui/README.md` §4.2 (UI-DEC-P01 à P10) et `19-open-questions.md` (UI-OQ-01 à 05, UI-EVOL-01 à 04).

## 5. Tâches à réaliser

1. **Constituer la liste exhaustive des décisions à trancher**, avec pour chacune : identifiant, question, options, recommandation de la documentation, impact si le choix change plus tard, phases de la feuille de route concernées :
   - les 12 décisions **PROPOSED** d'architecture : DEC-P01 à DEC-P12 ;
   - les 10 questions **OPEN** d'architecture : OQ-01 à OQ-10 ;
   - les 10 décisions **PROPOSED** UI : UI-DEC-P01 à UI-DEC-P10 ;
   - les questions **OPEN** UI : UI-OQ-01 à UI-OQ-05 ;
   - les évolutions d'architecture proposées par l'UI : UI-EVOL-01 (composant NotificationCenter), UI-EVOL-02 (extension du contrat `orbit.ui` : demandes d'action + enregistrement de recherche), UI-EVOL-03 (extension du manifeste `ui.navigation[].permission` et cibles de notification), UI-EVOL-04 (Shared Components : Ref Display, Consumer Access List, Request Card) ;
   - les décisions manquantes supplémentaires identifiées par l'audit 00-01 — en particulier le **mécanisme de rendu des pages de plugins dans l'UI Host** (comment le code d'interface d'un plugin Python est servi et exécuté côté UI), qui conditionne la phase 04.
2. **Présenter chaque décision au commanditaire, une par une ou par groupes cohérents**, avec : la question en une phrase, les options, la recommandation documentée, la conséquence d'un changement tardif. Pour chaque décision, attendre le choix explicite : **VALIDATED (option retenue)** ou **RESTE OPEN (avec la phase de rattrapage)**.
3. **Distinguer les décisions bloquantes pour la phase 01–04** (ex. OQ-01 version de Python, UI-EVOL-01..03, mécanisme de rendu des pages plugins) des décisions qui peuvent être différées jusqu'à leur phase (ex. OQ-09 périmètre des outils natifs, OQ-04 signature). OQ-02 (framework frontend) est déjà tranchée : **Vue 3 + TypeScript + Vite** (`DEC-T01`, `documentation/technology/10-technology-decisions.md`) — la reporter dans `decisions-journal.md`, ne pas la re-décider.
4. **Produire `prompts/reports/decisions-journal.md`** avec, pour chaque décision : ID d'origine, statut après tranchage (VALIDATED / DEFERRED / RESTE-OPEN), option retenue, justification en une à trois phrases, date, impact sur les prompts de la feuille de route. Les décisions RESTE-OPEN listent explicitement le prompt avant lequel elles devront être tranchées.
5. **Signaler les incohérences bloquantes** détectées par l'audit 00-01 qui exigeraient de modifier les documentations : les lister avec la correction proposée, pour décision humaine séparée. Ne jamais modifier les documentations.
6. **Mettre à jour le tableau de suivi** de `prompts/README.md` §7 : passer 00-01 à VALIDATED (statut + validation) une fois la validation humaine obtenue.

## 6. Contraintes techniques

- Ne jamais inventer une décision : chaque choix vient du commanditaire. En l'absence de réponse, la décision reste RESTE-OPEN.
- Le journal consolidé ne modifie pas les documents sources : il **référence** les décisions et enregistre les tranchages. Toute contradiction entre le journal et une décision VALIDATED existante doit être signalée, jamais résolue unilatéralement (ARCH-008).
- Les recommandations PROPOSED des documentations sont un point de départ sérieux : un écart doit être justifié.
- Utiliser l'outil de questions structurées de Vibe pour soumettre les choix au commanditaire, par groupes thématiques (runtime, UI, distribution, sécurité…).

## 7. Fichiers et composants concernés

- Créé : `prompts/reports/decisions-journal.md`.
- Modifié : `prompts/README.md` (uniquement le tableau de suivi §7).
- Modifié éventuellement : `prompts/reports/00-01-audit-report.md` ne doit pas l'être — s'il faut le compléter, créer une annexe `prompts/reports/00-01-audit-addendum.md`.

## 8. Tests attendus

Sans objet (décisions). Vérification de complétude : le journal couvre 100 % des identifiants DEC-P*, OQ-*, UI-DEC-P*, UI-OQ-*, UI-EVOL-* et les décisions manquantes de l'audit ; aucune décision n'est laissée sans statut.

## 9. Critères d'acceptation

1. Chaque décision PROPOSED/OPEN est soumise au commanditaire et porte un statut explicite dans le journal.
2. Les décisions bloquantes pour les phases 01–04 sont toutes VALIDATED (ou leur blocage est assumé et documenté).
3. `prompts/reports/decisions-journal.md` est structuré, référencé et exploitable par les prompts suivants sans ambiguïté.
4. Les corrections documentaires nécessaires sont listées séparément, sans avoir été appliquées.
5. Le tableau de suivi de `prompts/README.md` est à jour.
6. Aucune documentation de référence n'a été modifiée.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, tableau récapitulatif des décisions tranchées (ID → option retenue), liste des décisions laissées ouvertes avec leur échéance, liste des corrections documentaires proposées, chemins des fichiers créés/modifiés.

- **VALIDATED** : journal complet, commanditaire d'accord sur chaque tranchage.
- **PARTIAL** : certaines décisions restent ouvertes avec échéance explicite et accord du commanditaire.
- **BLOCKED** : le commanditaire ne peut pas trancher une décision bloquante pour la suite.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- Les fichiers de prompts autres que `prompts/README.md` (tableau de suivi).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- OQ-02 (framework frontend) est déjà tranchée (`DEC-T01` : Vue 3 + TypeScript + Vite, `documentation/technology/10-technology-decisions.md`) : la reporter dans `decisions-journal.md` sans re-décision. UI-EVOL-01..03 conditionnent toujours directement la phase 04 : elles doivent être tranchées ici, sinon la phase 04 sera bloquée.
- Le mécanisme de rendu des pages de plugins (code UI d'un plugin Python) n'est documenté nulle part de façon explicite : c'est une décision à créer, pas seulement à valider.
- OQ-05 (auth API) influence les phases 07 (API Gateway) et 08 (MCP) : si elle reste ouverte, les prompts 07-02 et 08-01 devront la re-trancher en préambule.
- Ne pas trancher plus vite que le commanditaire : une décision mal posée now coûte cher plus tard (voir mission §15 : « ne considère pas automatiquement ces exemples comme des décisions ouvertes : vérifie d'abord les documentations »).
