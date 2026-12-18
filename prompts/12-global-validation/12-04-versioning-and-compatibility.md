# PROMPT 12-04 — Validation du versionnage et de la compatibilité

| | |
|---|---|
| **Identifiant** | 12-04 |
| **Phase** | 12 — Validation globale |
| **Ordre** | 55 / 55 |
| **Prérequis** | 12-01 VALIDATED · 12-02 VALIDATED · 01-04 VALIDATED · 02-01 VALIDATED · 08-05 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) où **le versionnage et la compatibilité sont des piliers architecturaux** (DEC-P10, DEC-V10, COMPAT-001..005). Ce prompt valide que l'ensemble du système respecte les politiques de versionnage SemVer 2.0.0 et que la compatibilité entre Core, SDK, plugins et contrats est correctement gérée à tous les niveaux.

## 2. Objectif

Valider de bout en bout que :
- Le système de versionnage SemVer est appliqué à tous les artefacts (Core, SDK, plugins, contrats).
- La compatibilité est vérifiée au chargement et respectée pendant l'exécution.
- Les migrations de version sont gérées proprement (manifestes, schémas, données).
- Les ruptures de compatibilité sont détectées et bloquées.

## 3. Prérequis à vérifier

- **12-01 VALIDATED** : plugin complet d'exemple existant et fonctionnel.
- **12-02 VALIDATED** : suite de tests globale passant.
- **01-04 VALIDATED** : ConfigurationManager avec schémas pydantic.
- **02-01 VALIDATED** : PluginRegistry avec validation des manifestes.
- **08-05 VALIDATED** : mise à jour des plugins fonctionnelle (08-05 = prompt fictif, vérifier 02-05 ou équivalent).
- Le Core expose sa version via l'API `/api/core/health` et `/api/core/version`.

Sinon : **BLOCKED** — la validation du versionnage nécessite un système opérationnel.

## 4. Documents à consulter

- `documentation/architecture/18-versioning-and-compatibility.md` — **document principal** : schémas de versions, politiques, règles COMPAT-001..005.
- `documentation/architecture/05-plugin-manifest.md` — §1–2 (apiVersion, orbit.min/max, sdk.min), §3 (référence des champs), §8 (évolution du manifeste).
- `documentation/architecture/11-capability-system.md` — §2 (version des capacités, `@major` dans l'identité).
- `documentation/architecture/12-permissions-and-authorization.md` — §6 (grants par version majeure).
- `documentation/architecture/07-plugin-sdk.md` — §2.1 (version du SDK).
- `documentation/architecture/15-configuration-and-storage.md` — §5 (migrations de la base interne).

## 5. Tâches à réaliser

### 5.1 Validation du versionnage SemVer

1. **Core** :
   - Vérifier que la version du Core suit SemVer 2.0.0 (`MAJOR.MINOR.PATCH`).
   - Vérifier que la version est exposée via `/api/core/health` et `/api/core/version`.
   - Vérifier que la version est lue depuis `pyproject.toml` ou un fichier dédié.

2. **SDK** :
   - Vérifier que `orbit.sdk` a une version SemVer distincte de celle du Core.
   - Vérifier que la version du SDK est exposée dans le contexte des plugins.
   - Vérifier que les changements du SDK suivent la politique :
     - PATCH : correction sans changement de contrat.
     - MINOR : ajout rétrocompatible.
     - MAJOR : retrait/changement de signature (avec dépréciation préalable, SDK-005).

3. **Plugins** :
   - Vérifier que chaque plugin a une version SemVer dans son manifeste.
   - Vérifier que le champ `sdk.min` du manifeste est validé contre la version du SDK du Core.

4. **Contrats de capacités** :
   - Vérifier que chaque capacité a une version majeure dans sa référence (`@1`, `@2`, etc.).
   - Vérifier que `generic:plugin:capability@2` et `@1` coexistent comme entités distinctes.
   - Vérifier que les grants d'autorisation sont **par version majeure** (COMPAT-003).

### 5.2 Validation de la compatibilité Core ↔ Plugins

1. **Validation au chargement** (PluginLoader) :
   - Vérifier que `orbit.min` ≤ version du Core < `orbit.max` (si `orbit.max` est présent).
   - Vérifier que `orbit.max` est exclu (MANIFEST-003).
   - Vérifier que l'absence de `orbit.max` signifie compatibilité tant que `apiVersion` est reconnue.
   - Vérifier qu'un plugin incompatible est rejeté avec état `InstalledInvalid` et message explicite.

2. **Validation de l'apiVersion** :
   - Vérifier que le Core supporte au minimum les deux dernières `apiVersion` de manifestes (COMPAT-005).
   - Vérifier que le Core refuse les manifestes avec `apiVersion` supérieure non reconnue.

3. **Tests de compatibilité** :
   - Créer un plugin avec `orbit.max` = version du Core → compatible.
   - Créer un plugin avec `orbit.max` = version du Core - 0.1 → compatible.
   - Créer un plugin avec `orbit.max` = version du Core → incompatible (exclu).
   - Créer un plugin avec `apiVersion: 2` → refus explicite (si apiVersion 2 non supportée).

### 5.3 Validation de la compatibilité SDK

1. **Validation côté PluginLoader** :
   - Vérifier que `sdk.min` ≤ version du SDK du Core.
   - Vérifier qu'un plugin nécessitant un SDK plus récent est rejeté avec message explicite.

2. **Dépréciation** (SDK-005) :
   - Vérifier qu'une API dépréciée du SDK émet un avertissement au chargement.
   - Vérifier qu'une API dépréciée reste fonctionnelle pendant au moins deux versions MINOR.

### 5.4 Validation de la compatibilité des capacités

1. **Version majeure dans l'identité** :
   - Vérifier que `ctx.capabilities.expose` accepte une version majeure.
   - Vérifier que le CapabilityRegistry stocke la version majeure.
   - Vérifier que `ctx.capabilities.discover` retourne la version majeure.

2. **Grants par version majeure** (COMPAT-003) :
   - Vérifier qu'un grant pour `capability@1` n'autorise pas `capability@2`.
   - Vérifier qu'une nouvelle version majeure nécessite une nouvelle autorisation.

3. **Rétrocompatibilité des contrats** (COMPAT-001) :
   - Vérifier qu'un ajout de champ optionnel dans un schéma de capacité est une MINOR.
   - Vérifier qu'un retrait de champ est une MAJOR.

### 5.5 Validation des migrations

1. **Manifestes** :
   - Vérifier que le Core supporte les migrations entre `apiVersion` (traduction v1→v2 si nécessaire).

2. **Base interne** (`orbit.db`) :
   - Vérifier que les migrations sont versionnées et automatiques au démarrage.
   - Vérifier qu'une sauvegarde de `data/core/` est effectuée avant migration (arch. 15 §6).

### 5.6 Tests de bout en bout

1. **Scénario de compatibilité** :
   - Installer un plugin compatible → activation réussie.
   - Installer un plugin incompatible (orbit.max trop bas) → rejet avec état `InstalledInvalid`.
   - Mettre à jour le Core → plugin précédemment incompatible devient compatible.

2. **Scénario de versionnage des capacités** :
   - Plugin A expose `capability@1`.
   - Plugin B consomme `capability@1` → fonctionnement normal.
   - Plugin A met à jour vers `capability@2` (rupture de contrat).
   - Plugin B tente de consommer `capability@2` → refus (nouvelle autorisation requise).

3. **Scénario de dépréciation SDK** :
   - Utiliser une API dépréciée du SDK → avertissement au chargement.
   - Mettre à jour le Core vers une version où l'API est supprimée → plugin échoue au chargement.

### 5.7 Documentation et rapports

1. **Rapport de validation** :
   - Produire `prompts/reports/12-04-versioning-validation-report.md` avec :
     - Résultats de tous les tests de versionnage.
     - Écarts par rapport à la politique SemVer.
     - Problèmes de compatibilité identifiés.
     - Recommandations de correction.

2. **Mise à jour de la documentation développeur** :
   - Vérifier que le guide du développeur (12-03) documente correctement :
     - Comment versionner un plugin.
     - Comment déclarer les compatibilités.
     - Comment gérer les ruptures de contrat.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** — toute correction nécessaire est signalée dans le rapport.
- **Ne pas casser la compatibilité existante** — toute correction doit maintenir la rétrocompatibilité.
- **SemVer strict** : aucun écart par rapport à SemVer 2.0.0 sans justification documentée.
- **Vérification automatique** : les validations de compatibilité doivent être automatiques (au chargement, à l'activation).

## 7. Fichiers et composants concernés

```text
prompts/reports/12-04-versioning-validation-report.md
core/.../version.py          (gestion des versions)
core/.../manifest/validator.py (validation des champs de version)
core/.../capabilities/registry.py (gestion des versions de capacités)
core/.../migrations/          (migrations de schémas)
tests/integration/test_versioning.py (tests de versionnage)
tests/integration/test_compatibility.py (tests de compatibilité)
```

## 8. Tests attendus

- **Versionnage** : Core, SDK, plugins, capacités ont des versions SemVer valides.
- **Compatibilité Core/Plugin** : validation au chargement, rejet des incompatibles.
- **Compatibilité SDK** : validation des exigences SDK des plugins.
- **Versionnage des capacités** : versions majeures distinctes, grants par version.
- **Migrations** : migrations automatiques, sauvegardes.
- **Bout en bout** : scénarios de compatibilité et de versionnage.

## 9. Critères d'acceptation

1. Toutes les versions (Core, SDK, plugins, capacités) suivent SemVer 2.0.0.
2. La compatibilité Core ↔ plugins est validée au chargement.
3. La compatibilité SDK ↔ plugins est validée au chargement.
4. Les versions majeures des capacités sont gérées correctement.
5. Les grants d'autorisation sont bien par version majeure.
6. Les migrations de manifestes et de la base interne fonctionnent.
7. Le rapport de validation est complet et précis.
8. La documentation développeur est à jour.
9. Aucun écart bloquant par rapport à COMPAT-001..005.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé de la validation, résultats des tests, écarts identifiés, corrections recommandées, fichiers créés/modifiés, risques identifiés.

- **VALIDATED** : versionnage et compatibilité conformes, tous les tests passent.
- **PARTIAL** : écarts mineurs documentés, corrections proposées.
- **BLOCKED** : écarts bloquants non corrigibles sans modification architecturale.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Les documentations existantes des plugins.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le versionnage est un **pilier architectural** — tout écart non justifié doit être signalé comme bloquant.
- La compatibilité doit être validée **automatiquement** — aucune validation manuelle en production.
- Les migrations de la base interne doivent être **atomiques et réversibles** — une migration échouée ne doit pas corrompre les données.
- Les tests de bout en bout sont **critiques** — c'est la seule façon de valider la compatibilité dans des scénarios réalistes.
- Si des écarts sont identifiés, les corriger peut nécessiter des modifications dans les phases précédentes (ex. : PluginLoader, CapabilityRegistry) — documenter ces dépendances dans le rapport.
