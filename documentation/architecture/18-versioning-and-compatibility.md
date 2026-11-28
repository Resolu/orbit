# 18 — Versionnage et compatibilité

## 1. Schéma de versions (VALIDATED — DEC-P10)

**SemVer 2.0.0** (`MAJOR.MINOR.PATCH`) pour quatre familles de versions :

| Version | Signification | Où déclarée |
|---|---|---|
| **Orbit Core** | Le produit lui-même | binaire/config ; annoncée dans l'API de découverte |
| **Orbit SDK** | Contrats publics `orbit.sdk` | manifeste du plugin (`sdk.min`) ; exposée dans le contexte |
| **Plugin** | Le plugin | manifeste (`version`) |
| **Contrat de capacité** | api/tool/mcp/generic/event | référence de capacité (`@major`) + champ `version` |

`apiVersion` du manifeste (05) est la cinquième dimension : la **version du format de manifeste** lui-même.

## 2. Politique par famille

### 2.1 SDK

| Changement | Version | Garantie |
|---|---|---|
| Correction sans changement de contrat | PATCH | totale |
| Ajout de méthode/composant optionnel | MINOR | rétrocompatible : un plugin écrit pour 1.2 tourne sur 1.3 |
| Retrait/changement de signature | MAJOR | rupture ; période de dépréciation préalable |
| API `experimental_*` | MINOR | **sans garantie** — signalée comme telle |

- **Dépréciation (SDK-005)** : avertissement au chargement → suppression en MAJOR suivante ; une API dépréciée reste fonctionnelle au moins deux MINOR.
- Un plugin ne peut pas exiger un SDK plus récent que le Core fourni : refus de chargement avec message explicite (18§4).

### 2.2 Contrats de capacités

- La **version majeure fait partie de l'identité** : `generic:github-connector:pr-feed@2` et `@1` coexistent.
- **COMPAT-001 (MUST)** — Une évolution rétrocompatible (champ optionnel) est une MINOR au sein de la même référence `@major` ; tout changement cassant (retrait de champ, changement de sémantique) impose un `@major` nouveau.
- Les grants d'autorisation sont **par version majeure** : passer de `@1` à `@2` requiert une nouvelle autorisation (12§6) — par conception : un contrat cassant ne doit jamais hériter silencieusement des droits de son prédécesseur.

Dans le modèle par contrats d'interface ([11§1.1](11-capability-system.md), DEC-P13), un contrat d'interface a sa propre politique de compatibilité, distincte de celle des plugins qui le réalisent : la substitution d'un fournisseur ne modifie pas le consommateur tant que le contrat reste compatible (CAP-008). Le versionnage détaillé des contrats — et son articulation avec les versions majeures de capacités — est une décision ultérieure (OQ-12).

### 2.3 Core et compatibilité plugin ↔ Core

- Le manifeste déclare `orbit.min` (incluse) et `orbit.max` (exclusive) (MANIFEST-003).
- **COMPAT-002 (MUST)** — Tant que `apiVersion` du manifeste est reconnue et que les contrats SDK utilisés sont couverts, un plugin est compatible.
- Le Core vérifie la compatibilité **à la validation** (05§6), jamais à l'exécution (un plugin compatible au chargement le reste ; les contrats ne changent pas sous ses pieds sans redémarrage).

## 3. Tableau de compatibilité croisée

```text
                    Core 1.x        Core 2.x
plugin (orbit.min 1, max 2)         compatible      incompatible → refus avec cause
plugin (orbit.min 1, pas de max)    compatible      compatible si apiVersion reconnue
manifeste apiVersion 1              lisible         lisible (politique de rétention des formats, §5)
manifeste apiVersion 2              refus explicite lisible
```

## 4. Refus de compatibilité — expérience utilisateur

Un plugin incompatible n'est jamais chargé « à moitié » : état `InstalledInvalid`, cause lisible (« requiert Orbit ≥ 1.4, actuellement 1.2 »), et l'UI propose les options (mettre à jour Orbit, obtenir une version du plugin compatible).

## 5. Rétention des formats et migrations

- Le Core supporte au minimum **les deux dernières `apiVersion`** de manifestes.
- Le Core interne (schéma de `orbit.db`) est migré par migrations versionnées, automatiques au démarrage, avec sauvegarde préalable de `data/core/` (15§6).
- Les capacités d'un plugin : la migration des contrats entre versions majeures est de la responsabilité du **fournisseur** (coexistence `@1`/`@2` pendant une période de transition recommandée).

## 6. Évolutivité garantie par la conception

| Exigence (mandat §16) | Mécanisme qui la garantit |
|---|---|
| Ajouter un plugin sans modifier le Core | Pipeline d'installation générique (08) ; ARCH-005 |
| Ajouter un outil | Même contrat que les outils de plugins ; `core` fournisseur virtuel (14§1) |
| Ajouter une capacité | Type `generic` + schéma (11§2) |
| Ajouter un type d'interface | Nouveau `kind` de capacité dans le CapabilityRegistry ; aucune exception dans le Core (01§P5) |
| Faire évoluer le SDK | SemVer + dépréciation (18§2.1) ; les plugins dépendent des contrats, pas de l'implémentation (ARCH-002) |
| Mettre à jour les plugins indépendamment | Mise à jour par remplacement de dossier (08§7) ; pas de dépendance inter-plugins (ARCH-003) |
| Maintenir la compatibilité | Plages déclarées + vérification au chargement (18§3) |

## 7. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| COMPAT-001 | Contrat de capacité : rétrocompatible = MINOR ; cassant = nouveau major | MUST | PROPOSED |
| COMPAT-002 | Compatibilité vérifiée au chargement uniquement | MUST | PROPOSED |
| COMPAT-003 | Nouveau major de capacité ⇒ nouvelle autorisation | MUST | PROPOSED |
| COMPAT-004 | SemVer partout (Core, SDK, plugins, contrats) | MUST | PROPOSED |
| COMPAT-005 | Rétention des deux dernières apiVersion de manifeste | MUST | PROPOSED |
