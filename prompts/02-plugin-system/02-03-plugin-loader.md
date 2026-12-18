# PROMPT 02-03 — PluginLoader : chargement contrôlé du code

| | |
|---|---|
| **Identifiant** | 02-03 |
| **Phase** | 02 — Plugin System |
| **Ordre** | 12 / 51 |
| **Prérequis** | 00-03 VALIDATED · 02-02 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001). Le **PluginLoader** détecte, valide, importe et instancie les plugins ; il ne démarre jamais leur logique (rôle du LifecycleManager, arch. 03 §1). Le chargement est **contrôlé** : aucun code n'est exécuté avant la fin complète de la validation (INSTALL-001), le module d'entrée est importé dans un espace de nommage isolé, la fabrique `create_plugin` est appelée exactement une fois, et un plugin ne peut jamais être instancié deux fois (PLUGIN-CLS-001). Le déchargement Python a des **limites documentées** (arch. 06 §3.2) : le retrait des `sys.modules` est fiable seulement sans référence résiduelle ; un déchargement incomplet est marqué et journalisé.

## 2. Objectif

Implémenter `IPluginLoader` : `scan_directory` du répertoire des plugins, validation via 02-01, import contrôlé du module d'entrée avec détection des effets de bord à l'import (PLUGIN-CLS-005), appel unique de la fabrique, `LoadedPlugin` (instance, manifeste, état), et `unload` (retrait des `sys.modules`, marqueur de déchargement partiel).

## 3. Prérequis à vérifier

- Les prompts **00-03**, **01-06**, **02-01** et **02-02** sont VALIDATED : validation de manifeste et registre persistant opérationnels.
- Aucune décision du journal ne conditionne directement ce prompt (DEC-P03 déjà appliquée en 02-01 ; le mode subprocess est hors périmètre — RT-002 : ce prompt ne traite que l'in-process).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/03-core-components.md` — §1 (contrat `IPluginLoader` en pseudo-code : `scan_directory`, `validate_manifest`, `load`, `unload` ; responsabilités et « ne fait pas »), §2 (collaboration Loader ↔ Registry ↔ LifecycleManager).
- `documentation/architecture/06-plugin-lifecycle.md` — §3.1 (étape Load : objectifs, erreurs possibles : erreur d'import, fabrique absente, exception constructeur ; étape Unload), §3.2 (**limite documentée du déchargement Python** : retrait `sys.modules`, marqueur de déchargement partiel, recommandation subprocess).
- `documentation/architecture/08-plugin-installation.md` — §1 (un plugin = un dossier), §3 (INSTALL-001 : aucune exécution avant validation complète), §4 (répertoire des plugins, marqueur `.orbit/`).
- `documentation/architecture/04-plugin-architecture.md` — §2 (STRUCT-001/002 : dossier autoportant, `.orbit/` réservé au Core), §3 (PLUGIN-CLS-001, PLUGIN-CLS-005 : aucun effet de bord à l'import).
- `prompts/reports/development-conventions.md` — conventions de tests.

## 5. Tâches à réaliser

1. **`scan_directory()`** : parcours de `<orbit-home>/plugins/` (ou `ORBIT_PLUGINS_DIR`) retournant la liste des `PluginFolder` (chemin, manifeste présent ou non, état brut) ; les dossiers sans manifeste ou manifeste absent sont listés avec cause (le traitement `InstalledInvalid` complet vient du pipeline de 02-05) ; dossiers cachés/partiels ignorés selon arch. 08 §2.2.
2. **Validation branchée** : pour chaque dossier, exécution des contrôles de 02-01 (`validate_manifest`) — **avant tout import** (INSTALL-001) ; les résultats invalides sont remontés sans jamais toucher au code.
3. **Import contrôlé** : import du module d'entrée déclaré (`entry.module`) dans un **espace de nommage isolé** (préfixe unique par plugin et par version, jamais un nom de module générique qui entrerait en collision entre plugins) ; le chemin du plugin est ajouté puis retiré proprement du `sys.path` pendant l'opération ; un échec d'import produit une cause structurée (jamais d'exception brute propagée).
4. **Détection des effets de bord à l'import (PLUGIN-CLS-005)** : instrumentation de l'import pour détecter les signaux interdits — threads démarrés, fichiers ouverts écrits, réseau, variables globales du plugin mutées au chargement — au minimum : détection des threads créés et des sous-processus ; toute détection est journalisée comme avertissement (règle SHOULD : l'import reste autorisé, le signal alimente le diagnostic).
5. **Fabrique unique** : résolution du symbole `entry.factory` dans le module importé ; fabrique absente → cause structurée (« fabrique absente ») ; **appel une seule fois** par plugin actif ; exception dans la fabrique/constructeur → cause structurée, état d'échec remonté (l'état `Failed` est posé par le LifecycleManager, 02-04).
6. **`LoadedPlugin`** : structure retournée par `load()` — instance du plugin, `PluginManifest` validé, identité (id, version), état de chargement, référence au dossier source. Un second `load()` pour un plugin déjà chargé (instance vivante) est **refusé** (PLUGIN-CLS-001).
7. **`unload(plugin_id)`** : retrait des entrées `sys.modules` du plugin (module d'entrée + sous-modules importés dans l'espace de nommage du plugin), invalidation des références du loader, purge du chemin ajouté ; détection des références résiduelles possibles (modules restants référencés, threads vivants inventoriés à l'import) → **marqueur de déchargement partiel** + incident journalisé, conformément à arch. 06 §3.2 (recommandation de redémarrage d'Orbit ou mode subprocess documentée dans la cause).
8. **Intégration** : le loader s'enregistre dans le registre de services de 01-02 ; il délègue les enregistrements d'état au PluginRegistry (02-02) mais **n'exécute jamais** les transitions de cycle de vie (rôle du LifecycleManager, 02-04).

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est signalée, jamais appliquée.
- **Modifications imprévues** : toute modification d'un composant des phases 01–02 suit la procédure : expliquer, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- **Git** : état vérifié avant modification ; **aucun commit ni push automatique**.
- INSTALL-001 (aucun code exécuté avant validation complète), PLUGIN-CLS-001 (une seule instance), PLUGIN-CLS-005 (détection des effets de bord à l'import), STRUCT-002 (le Core n'écrit dans le dossier que sous `.orbit/`), ARCH-002 (le loader prépare le terrain du contrat SDK mais n'expose rien aux plugins à ce stade).
- Le loader ne connaît pas le contenu métier des plugins et ne les démarre pas (arch. 03 §1).
- Ne pas implémenter : le PluginContext et les proxys SDK (phase 03), les transitions (02-04), le watcher d'installation (02-05), le mode subprocess et les venvs (phase 03, prompt 03-05).

## 7. Fichiers et composants concernés

```text
core/…/plugins/loader/
├── loader.py        (IPluginLoader : scan, load, unload)
├── import.py        (import contrôlé, espace de nommage, détection d'effets de bord)
├── folder.py        (PluginFolder, scan_directory)
└── loaded.py        (LoadedPlugin)
tests/unit/…         (scan, import contrôlé, fabrique, unload)
tests/integration/…  (plugins factices dans un répertoire plugins temporaire)
```

## 8. Tests attendus

Tests unitaires et d'intégration avec **plugins factices** créés dans des répertoires temporaires (jamais dans `examples/` sans besoin) :

- **Chargement nominal** : plugin minimal valide → import, fabrique appelée exactement une fois (compteur dans le plugin factice), `LoadedPlugin` cohérent.
- **Fabrique absente** : module sans symbole déclaré → cause structurée « fabrique absente », aucun état partiel.
- **Exception constructeur** : la fabrique lève → cause structurée avec type d'exception, pas d'exception brute propagée.
- **Import avec effet de bord (PLUGIN-CLS-005)** : un module qui démarre un thread à l'import → avertissement journalisé et chargement poursuivi (règle SHOULD), signal visible dans le diagnostic.
- **Double instanciation (PLUGIN-CLS-001)** : second `load()` d'un plugin déjà chargé → refus explicite.
- **Unload** : après unload, les modules du plugin sont absents des `sys.modules` ; plugin avec thread résiduel → **marqueur de déchargement partiel** + incident journalisé.
- **INSTALL-001** : un module d'entrée « piège » qui lève ou écrit un fichier à l'import n'est **jamais importé** tant que la validation échoue (manifeste invalide → import jamais déclenché).
- **Cas d'échec** : dossier sans manifeste listé avec cause ; module d'entrée avec erreur de syntaxe → cause structurée ; collision d'espace de nommage entre deux plugins de même nom de module → isolation vérifiée (aucune collision).

## 9. Critères d'acceptation

1. `scan_directory` liste les dossiers de plugins avec leur état brut et leurs causes.
2. Aucun code de plugin n'est importé avant la validation complète (INSTALL-001, prouvé par le module piège).
3. L'import est contrôlé : espace de nommage isolé par plugin, pas de collision entre plugins, `sys.path` rétabli.
4. La fabrique est appelée exactement une fois ; fabrique absente et exception constructeur produisent des causes structurées.
5. `LoadedPlugin` expose instance, manifeste et identité ; la double instanciation est refusée (PLUGIN-CLS-001).
6. `unload` retire les `sys.modules` du plugin et marque les déchargements partiels (arch. 06 §3.2).
7. Les effets de bord à l'import sont détectés et journalisés (PLUGIN-CLS-005).
8. Commande unique verte ; aucune documentation modifiée ; aucun commit ni push.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés/supprimés, composants concernés, tests exécutés et résultats (y compris module piège, thread résiduel, collision de nommage), critères d'acceptation avec preuve, risques identifiés, décisions nécessitant une intervention humaine (ex. étendue retenue pour la détection d'effets de bord à l'import).

- **VALIDATED** : loader conforme à arch. 03 §1 et 06 §3.1/3.2, tests verts.
- **PARTIAL** : travail partiel, restes listés.
- **BLOCKED** : prérequis manquant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Les composants 01-* et 02-01/02-02 hors points de branchement nécessaires (procédure « modifications imprévues » sinon).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- L'espace de nommage isolé est la seule protection structurelle contre les collisions de modules entre plugins : la tester explicitement (deux plugins avec le même `entry.module`).
- Le déchargement Python n'est **pas** une garantie : la limite de arch. 06 §3.2 doit être implémentée telle quelle (marqueur + incident), pas contournée.
- La détection d'effets de bord à l'import est un diagnostic (SHOULD), pas un refus : ne pas bloquer un plugin pour un avertissement PLUGIN-CLS-005, mais ne pas le taire non plus.
- Ne pas pré-implémenter le PluginContext ici : l'instance chargée vit sans contexte SDK jusqu'à la phase 03 ; les interfaces de `LoadedPlugin` doivent le permettre.
- Un plugin en mode `subprocess` détecté au scan doit produire une cause explicite « mode non supporté avant la phase 03 », pas un crash.
