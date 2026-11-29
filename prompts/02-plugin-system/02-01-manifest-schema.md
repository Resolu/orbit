# PROMPT 02-01 — Schéma et validation du manifeste de plugin

| | |
|---|---|
| **Identifiant** | 02-01 |
| **Phase** | 02 — Plugin System |
| **Ordre** | 10 / 51 |
| **Prérequis** | 00-03 VALIDATED · 01-06 VALIDATED · décisions de `prompts/reports/decisions-journal.md` disponibles (DEC-P03) |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) : un plugin est un dossier dans `plugins/` (DEC-V08) décrit par un manifeste `orbit.plugin.yaml`, le **contrat déclaratif** qui permet au Core de valider et charger un plugin **sans exécuter son code**. Le manifeste est du YAML validé par un JSON Schema strict publié par le Core (DEC-P03) ; `apiVersion` verrouille le format et `additionalProperties: false` fait échouer toute validation sur un champ inconnu. Règle centrale : **aucun code du plugin n'est exécuté avant la fin complète de la validation** (MANIFEST-005, INSTALL-001).

## 2. Objectif

Implémenter le JSON Schema v1 du manifeste, le parseur YAML sûr avec normalisation des types, et les **cinq contrôles de validation** (syntaxe, identité, compatibilité, structure, cohérence) produisant un résultat `ManifestValidation` avec cause lisible, préalable à tout import de code.

## 3. Prérequis à vérifier

- Les prompts **00-03** et **01-06** sont VALIDATED : structure du dépôt, StorageManager et base interne du Core opérationnels (l'unicité d'identifiant s'appuiera sur le PluginRegistry, construit en 02-02 — ce prompt prépare le contrôle).
- `prompts/reports/decisions-journal.md` : **DEC-P03** (manifeste YAML + JSON Schema) et **DEC-P10** (SemVer 2.0.0) portent un statut explicite.

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/05-plugin-manifest.md` — **intégralement** : §2 (exemple complet annoté), §3 (référence des champs et règles MANIFEST-001..004), §4 (JSON Schema, `additionalProperties: false`), §5 (exemples minimaux, §5.1 plugin minimal in-process), §6 (les cinq contrôles de validation), §7 (normalisation des types YAML), §8 (évolution par apiVersion).
- `documentation/architecture/08-plugin-installation.md` — §3 (position de la validation dans le pipeline, état `InstalledInvalid` avec cause), §4 (marqueur d'installation).
- `documentation/architecture/18-versioning-and-compatibility.md` — SemVer, plages de compatibilité `orbit.min`/`orbit.max` (max exclusif), MANIFEST-003.
- `prompts/reports/development-conventions.md` — conventions de tests.

## 5. Tâches à réaliser

1. **JSON Schema v1** : fichier `schemas/manifest/orbit-plugin-manifest.schema.json` (emplacement exact selon la structure de 01-01, embarqué comme ressource du paquet `core/`), couvrant **intégralement** les champs de arch. 05 §3 — identité (`apiVersion: 1`, `id` regex, `name`, `version`, `description`, `author`, `homepage`, `license`), compatibilité (`orbit.min`/`orbit.max`, `sdk.min`), point d'entrée (`entry.module`, `entry.factory`), exécution (`runtime.mode`), dépendances (`dependencies.python/packages/system`), permissions recommandées, capacités (`kind: api|tool|mcp|generic`), `ui` (routes + navigation), `config` (schema + defaults), `recommends` — avec `additionalProperties: false` et les contraintes de longueur/format du tableau §3. Le schéma est versionné avec `apiVersion`. **Compléments à couvrir (audit 00-01)** : `runtime.cpu_heavy` (référencé par arch. 09 §2.1 mais absent de arch. 05 §3 — correction proposée A5) et les ajouts UI-EVOL-03 (`ui.navigation[].permission`, `ui.notifications[].targets`) ; le schéma de arch. 05 §4 n'est qu'un extrait — c'est ce prompt qui produit le schéma intégral, seul livrable de référence.
2. **Parseur YAML sûr** : chargement avec parseur en mode safe (aucun type exécutable), puis **normalisation des types** (DEC-P03 : neutraliser les surprises YAML — booléens `yes/no`, dates, octaux) avant validation ; la revalidation par le schéma après normalisation est la garantie finale.
3. **Modèle de manifeste** : classe `PluginManifest` typée (pydantic) instanciée après validation, immuable, exposant les champs normalisés (versions en objets SemVer).
4. **Les cinq contrôles de validation** (arch. 05 §6), successifs, chacun produisant une cause lisible en cas d'échec :
   1. **Syntaxe** : YAML valide et conforme au JSON Schema de `apiVersion` ; `apiVersion` supérieure à celle du Core → rejet explicite (arch. 05 §8) ;
   2. **Identité/unicité** : `id` unique (vérification contre le répertoire des plugins détectés à ce stade ; l'intégration au PluginRegistry persistant arrive en 02-02) ;
   3. **Compatibilité** : version d'Orbit courante ∈ `[orbit.min, orbit.max)` (max exclusif, MANIFEST-003) ; `sdk.min` ≤ version du SDK fournie par le Core ;
   4. **Structure** : fichiers obligatoires présents (module d'entrée résolvable sur le disque, schémas référencés existants) ;
   5. **Cohérence** : références internes résolues (chemins de schémas, icônes déclarées, permissions bien formées — format `<kind>:<provider>:<name>@<major>`, arch. 11 §2).
5. **Résultat `ManifestValidation`** : type de résultat explicite — succès avec `PluginManifest` normalisé, ou échec avec la liste des causes (contrôle fautif, champ, message lisible affichable à l'utilisateur). Aucune exception brute ne traverse cette API.
6. **État `InstalledInvalid` avec cause** : définir la structure de cause stockable (persistée en 02-02) : contrôle fautif, détails, horodatage. Le comportement (plugin répertorié mais non activable, cause affichée) est mis en œuvre par les prompts suivants.
7. **Aucun import de code** : la validation s'arrête à la lecture des fichiers et au contrôle de structure ; elle ne touche ni `importlib` ni le module d'entrée (MANIFEST-005, INSTALL-001).

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire (ex. champ du schéma ambigu dans arch. 05) est signalée, jamais appliquée.
- **Modifications imprévues** : toute modification d'un composant de la phase 01 suit la procédure : expliquer, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- **Git** : état vérifié avant modification ; **aucun commit ni push automatique**.
- MANIFEST-002 (unicité d'id), MANIFEST-003 (`orbit.max` exclusif, sans max = compatible tant que `apiVersion` reconnue), MANIFEST-005 (validation complète avant tout import), DEC-P03, DEC-P10 (SemVer 2.0.0), INSTALL-001.
- Validation de syntaxe par JSON Schema strict ; ne pas « réparer » silencieusement un manifeste (pas de valeurs par défaut implicites hors celles documentées §3).
- Ne pas implémenter : l'installation (02-05), le registre persistant (02-02), le chargement de code (02-03), les contrôles MANIFEST-001 (rapprochement déclarations/inscriptions — exécuté à l'Initialize, prompt 02-04).

## 7. Fichiers et composants concernés

```text
core/…/manifest/
├── schema/orbit-plugin-manifest.schema.json   (ressource embarquée, apiVersion 1)
├── parser.py       (YAML safe + normalisation des types)
├── model.py        (PluginManifest typé, versions SemVer)
└── validation.py   (cinq contrôles, ManifestValidation, causes)
tests/unit/…        (contrôles 1 à 5, normalisation, cas limites)
examples/…          (manifestes de test réutilisables : minimal 05 §5.1 et variantes invalides)
```

## 8. Tests attendus

Tests unitaires avec manifestes d'exemple :

- **Nominal** : manifeste minimal (05 §5.1) et manifeste complet (05 §2) validés ; `PluginManifest` normalisé conforme.
- **Contrôle 1 — syntaxe** : YAML cassé ; champ inconnu (refusé par `additionalProperties: false`) ; `apiVersion: 2` (supérieure → rejet explicite) ; `apiVersion` absente.
- **Contrôle 2 — identité** : `id` hors regex ; `id` > 63 caractères ; **deux dossiers avec le même `id`** → le second rejeté avec cause « identifiant en conflit ».
- **Contrôle 3 — compatibilité** : `orbit.min` supérieure à la version du Core ; `orbit.max` atteinte (exclusivité testée à la borne) ; `sdk.min` supérieure au SDK du Core ; absence de `orbit.max` (compatible).
- **Contrôle 4 — structure** : module d'entrée absent du disque ; schéma référentiel manquant.
- **Contrôle 5 — cohérence** : capacité avec référence de schéma inexistante ; permission mal formée (hors format CapabilityRef) ; icône non déclarée.
- **Normalisation des types** : `yes`/`no` YAML, dates, nombres mal typés — neutralisés puis validés (ou rejetés) explicitement, jamais interprétés silencieusement.
- **Cas d'échec** : fichier manifeste absent → cause claire ; manifeste vide → cause claire.

## 9. Critères d'acceptation

1. Le JSON Schema v1 complet est publié comme ressource du Core et appliqué avec `additionalProperties: false`.
2. Les cinq contrôles de validation de arch. 05 §6 sont implémentés, ordonnés et testés individuellement.
3. Aucune exécution de code, aucun import du module d'entrée, n'a lieu pendant la validation (MANIFEST-005, vérifiable par test avec un module d'entrée piège).
4. Un échec produit un `ManifestValidation` avec une cause lisible et structurée (contrôle, champ, message), affichable telle quelle dans l'UI future.
5. Les incompatibilités orbit/sdk sont évaluées en SemVer avec `orbit.max` exclusif (MANIFEST-003).
6. Les surprises de typage YAML sont neutralisées par normalisation + revalidation (DEC-P03).
7. Commande unique verte ; aucune documentation modifiée ; aucun commit ni push.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés/supprimés, composants concernés, tests exécutés et résultats (un cas par contrôle de validation), critères d'acceptation avec preuve, risques identifiés, décisions nécessitant une intervention humaine (ex. divergence éventuelle entre arch. 05 §3 et le schéma rédigé — à lister sans les corriger).

- **VALIDATED** : schéma complet, cinq contrôles opérationnels et testés.
- **PARTIAL** : travail partiel, restes listés.
- **BLOCKED** : prérequis manquant ou décision DEC-P03 contestée.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Les composants de la phase 01 hors points de branchement nécessaires (procédure « modifications imprévues » sinon).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le schéma doit couvrir **tous** les champs de arch. 05 §3, pas seulement ceux de l'extrait §4 : un champ oublié serait rejeté par `additionalProperties: false` pour un manifeste pourtant légitime.
- Le test du module « piège » (effet de bord à l'import) est la preuve de MANIFEST-005 : ne pas l'omettre.
- L'unicité d'identifiant est vérifiée ici contre le contenu détecté du répertoire ; la double garantie persistante arrive avec le PluginRegistry (02-02, MANIFEST-002).
- Ne pas implémenter le rapprochement déclarations/inscriptions (MANIFEST-001) : il se joue à l'Initialize du plugin (02-04), pas à la validation statique.
- Les permissions déclarées sont facultatives et non restrictives (DEC-V11) : leur validation porte sur la **forme**, jamais sur l'autorisation.
