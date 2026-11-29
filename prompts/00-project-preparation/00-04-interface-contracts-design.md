# PROMPT 00-04 — Conception du format des contrats d'interface et de la résolution multi-fournisseurs

| | |
|---|---|
| **Identifiant** | 00-04 |
| **Phase** | 00 — Préparation du projet (conception, aucun code) |
| **Ordre** | 4 / 53 — à exécuter après 00-03, **en parallèle des phases 01–02** ; doit être VALIDATED avant 05-01 |
| **Prérequis** | 00-03 VALIDATED |
| **Statut** | À faire |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins. Le principe des **contrats d'interface** (DEC-P13, ARCH-009) impose que toute consommation de fonctionnalité — services du Core, capacités inter-plugins, outils, MCP — s'adresse à un contrat d'interface standardisé, jamais à l'identité d'un fournisseur ; le Core assure l'intermédiation (découverte, mise en relation, permissions). Le **format de ces contrats est la question OQ-12**, statut DIFFÉRÉE dans `documentation/architecture/19-open-questions.md` : conception technique dédiée requise **avant l'implémentation du Capability System** (phase 05). La **résolution multi-fournisseurs** (DEC-V30 : choix explicite de l'utilisateur par consommation, mécanisme non défini) et la granularité **grant par contrat** (DEC-V31) en dépendent directement. Gouvernance : DEC-V29 (contrats techniques détenus par le Core, contrats fonctionnels émergents en capacités `generic` puis standardisés). Rythme : DEC-V32 (universalisation service par service, coût d'indirection vérifié — principe P6).

## 2. Objectif

Produire la conception technique du **format des contrats d'interface** (`orbit.contract/1` ou équivalent) et du **mécanisme de résolution multi-fournisseurs**, suffisamment précise pour implémenter le Capability System (05-01), le PermissionManager (05-02) et les signatures SDK (`ctx.capabilities.*`, 03-01). Livrable : document de conception soumis à validation, destiné ensuite à être proposé pour intégration dans les documentations de référence.

## 3. Prérequis à vérifier

- `prompts/reports/decisions-journal.md` existe et enregistre DEC-J04 (lancement de cette conception) ; 00-03 VALIDATED.
- Les documentations de référence sont accessibles (aucune modification).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/19-open-questions.md` — OQ-12 (contraintes à satisfaire), OQ-11/DEC-V29 (gouvernance), OQ-13/DEC-V30, OQ-14/DEC-V31, OQ-15/DEC-V32.
- `documentation/architecture/11-capability-system.md` — §1.1 (couche des contrats : contrat/capability/provider/consumer, CAP-007..009), §2 (types de capacité, `CapabilityRef`), §3 (découverte ≠ autorisation), §4 (demandes d'accès).
- `documentation/architecture/12-permissions-and-authorization.md` — §1 (principaux, grants), §3 (refus par défaut), §5 (déclaré ≠ accordé).
- `documentation/architecture/18-versioning-and-compatibility.md` — §2.2 (contrats de capacités, SemVer, COMPAT-001..003).
- `documentation/architecture/05-plugin-manifest.md` — §1/§3 (déclaration `contract` des capacités, à spécifier).
- `documentation/architecture/07-plugin-sdk.md` — §3.7 (`ctx.capabilities`).
- `documentation/technology/10-technology-decisions.md` — DEC-P13 (intermédiation).

## 5. Tâches à réaliser

1. **Spécifier le format de contrat** (document `prompts/reports/interface-contracts-design.md`) : expression formelle de l'usage d'une fonctionnalité indépendamment de tout fournisseur — identifiant/nommage (`contract:<domaine>:<nom>@<major>`), description, interface attendue (opérations, schémas d'entrée/sortie), sémantique d'erreurs, critères de compatibilité d'une capacité avec un contrat (vérifiables, lien avec arch. 18), relation contrat ↔ `CapabilityRef` ↔ manifeste (`capabilities[].contract`), stockage du catalogue dans le registre (05-01).
2. **Spécifier le mécanisme de résolution multi-fournisseurs** (DEC-V30) : résolution d'un contrat vers une capacité concrète au moment de la consommation, choix utilisateur par défaut (UX articulée avec les demandes d'accès, arch. 11 §4), politiques optionnelles pour l'automatisation, notification/confirmation à la substitution de fournisseur (DEC-V31), fournisseur par défaut du Core pour les contrats techniques (DEC-V29).
3. **Vérifier l'indépendance du mode d'exécution** : le contrat et la résolution fonctionnent à l'identique in-process et subprocess (passage par les proxys SDK / IPC, arch. 09 §4).
4. **Vérifier l'indirection service par service** (DEC-V32, P6) : pour chaque service Core concerné v1 (capacités `generic`, outils, événements), justifier que l'indirection paie son coût, ou la reporter explicitement.
5. **Définir l'articulation avec les décisions prises** : grants par contrat (DEC-V31) × vérification sur la capacité invoquée (CAP-009) × trois niveaux d'autorisation des outils (DEC-V27) ; compatibilité SemVer (18 §2.2 : cassant = nouveau `@major` ⇒ nouvelle autorisation).
6. **Lister les impacts** : modifications proposées pour `architecture/11`, `05` (champ `contract`), `07 §3.7`, et pour les prompts 03-01, 05-01, 05-02, 06-01 — propositions séparées pour intégration documentaire ultérieure (jamais d'application directe aux documentations).

## 6. Contraintes techniques

- Aucune modification des documentations ; le livrable est un document de conception sous `prompts/reports/`.
- Aucun code : contrats conceptuels (pseudo-code de contrat admis).
- Ne pas redéfinir les mécanismes déjà spécifiés (registres, permissions, cycle de vie) : la conception s'insère dedans.
- Les contraintes OQ-12 doivent toutes être satisfaites : compatibilité vérifiable (18), indépendance in-process/subprocess, gouvernance DEC-V29.

## 7. Fichiers et composants concernés

- Créé : `prompts/reports/interface-contracts-design.md`.
- Modifié (après validation du commanditaire, dans une étape ultérieure ou en 00-03 mis à jour) : propositions pour `documentation/architecture/11`, `05`, `07`, et les prompts 03-01, 05-01, 05-02, 06-01.

## 8. Tests attendus

Sans objet (conception). Vérification de complétude : les contraintes OQ-12 sont traitées une à une ; chaque scénario type est tracé (consommation d'un contrat avec un seul fournisseur, plusieurs fournisseurs, substitution avec notification, rupture majeure `@2`, consommation depuis subprocess).

## 9. Critères d'acceptation

1. Le document de conception existe et spécifie le format de contrat avec des exemples complets (contrat technique du Core + contrat `generic`).
2. Le mécanisme de résolution est spécifié, cohérent avec DEC-V30/V31 et l'UX des demandes d'accès.
3. Chaque contrainte OQ-12 est satisfaite et tracée.
4. Les impacts sur les documentations et prompts sont listés comme propositions (rien d'appliqué).
5. Aucune documentation modifiée, aucun code écrit.

## 10. Validation humaine

Le compte rendu présente : statut proposé, résumé du format et du mécanisme, alternatives écartées, impacts listés, questions restantes éventuelles.

- **VALIDATED** : conception complète, commanditaire d'accord ; les propositions documentaires sont ensuite soumises séparément.
- **PARTIAL / BLOCKED** : restes ou blocages listés.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle** (sauf continuation des phases 01–02, qui n'en dépendent pas — 05-01, si).

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- Tout fichier hors `prompts/reports/`.

## 12. Livrables et points de vigilance

- Livrable : `prompts/reports/interface-contracts-design.md`.
- Vigilance : ne pas sur-spécifier (le format doit rester simple à déclarer au manifeste) ; ne pas contourner ARCH-003 (le contrat est le canal d'interopérabilité inter-plugins, pas un canal direct) ; attention à la compatibilité avec les outils (TOOL-*) et les événements (`event:publish/subscribe`), qui sont des capacités avec des références existantes — préciser leur relation aux contrats sans les casser.
