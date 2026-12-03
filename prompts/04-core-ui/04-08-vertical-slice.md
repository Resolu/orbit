# PROMPT 04-08 — Vertical slice : validation de bout en bout (jalon de sortie de phase 04)

| | |
|---|---|
| **Identifiant** | 04-08 |
| **Phase** | 04 — Core UI |
| **Ordre** | 28 / 51 |
| **Prérequis** | 04-07 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique (ARCH-001) dont les plugins passent par le SDK (ARCH-002) et ne communiquent pas entre eux (ARCH-003). La **première vertical slice** valide le parcours fondamental d'Orbit avec le strict minimum de composants : **ni** permissions complètes, **ni** MCP, **ni** API Gateway des plugins, **ni** notifications — mais une architecture qui permet leur ajout sans réécriture (ARCH-005). C'est le **jalon de sortie de la phase 04** : les phases 05 et suivantes ne commencent que si cette étape est VALIDATED. Le parcours de référence est celui de `prompts/README.md` §6, reproduit intégralement en §5 ci-dessous.

## 2. Objectif

Démontrer et valider de bout en bout le parcours de la vertical slice (démarrage → découverte → activation → page visible → désactivation → retrait en direct → redémarrage → état conservé) : scénario de démonstration scripté, tests E2E automatisés quand le framework le permet (sinon procédure de validation manuelle écrite), vérification de la checklist V-01..V-37 sur les écrans de la slice, et vérification des règles LC-007, LC-008, CUI-504.

## 3. Prérequis à vérifier

- **04-07 VALIDATED** et, en amont, l'ensemble du cœur critique : 00-01 à 00-03, 01-01 à 01-06, 02-01 à 02-06, 03-01 à 03-05, 04-01 à 04-07 VALIDATED.
- Composants minimaux de la slice présents : bootstrap (01-02), configuration (01-04), logs/erreurs (01-05), bus d'événements (01-03), stockage (01-06), manifeste/registre/loader/lifecycle/watcher (02-01..02-05), PluginManager (02-06), SDK (03-01), UiBridge/`ctx.ui` (03-02), `hello-world` (03-03), UI Host + tokens (04-01), composants (04-02), navigation (04-03), API d'administration + WebSocket (04-04).
- Un manquant : s'arrêter avec **BLOCKED** et le nommer.

## 4. Documents à consulter

1. `prompts/README.md` — **§6 (vertical slice : parcours de référence, reproduit en §5)** et §2 (règles transverses).
2. `documentation/architecture/06-plugin-lifecycle.md` — LC-007 (désactivation ≠ arrêt, persistée), LC-008 (données conservées), §3.3/§3.4 (séquences Activate/Stop).
3. `documentation/architecture/08-plugin-installation.md` — découverte, `ORBIT_PLUGINS_DIR`, désinstallation.
4. `documentation/ui/15-plugin-ui-integration.md` §5 (retrait en direct, écrans de remplacement, CUI-504/CUI-1505).
5. `documentation/design-system/validation/checklist.md` — V-01..V-37, procédure §6.
6. `documentation/ui/04-dashboard.md` et `documentation/ui/05-plugins.md` (écrans traversés par le parcours).

## 5. Tâches à réaliser

1. **Scénario de démonstration scripté** reproduisant **intégralement** le parcours de référence (`prompts/README.md` §6) :
   1. **Démarrage** — Orbit Core démarre, les composants fondamentaux sont initialisés, les plugins sont recherchés ;
   2. **Découverte** — le plugin `hello-world` est découvert dans `plugins/` (`ORBIT_PLUGINS_DIR` → `examples/` en démo), son manifeste est validé, il est enregistré ;
   3. **Chargement** — le plugin est chargé, `on_initialize` et `on_start` s'exécutent, son état est correctement suivi ;
   4. **Intégration UI** — le plugin enregistre une page (`ctx.ui.register_view`), la page apparaît dans la navigation, l'utilisateur peut l'ouvrir ;
   5. **Désactivation** — l'utilisateur désactive le plugin ; le cycle de vie s'exécute correctement ; la page disparaît de la navigation et devient inaccessible (écran de remplacement) ;
   6. **Redémarrage** — Orbit redémarre ; le plugin conserve son état d'installation (désactivé) ; le système retrouve un état cohérent.
   Le script de démonstration doit être rejouable en une commande documentée (démarrage du Core, fixture, étapes).
2. **Tests E2E automatisés** pour chaque étape quand le framework de 00-02 le permet (pilotage navigateur) : chaque étape ci-dessus = au moins un test avec assertions explicites ; couvrir aussi le retrait en direct (désactivation pendant que la page du plugin est ouverte — CUI-504/CUI-1505) et l'accessibilité de la page via la palette (`Cmd/Ctrl+K` → vue).
3. **Procédure de validation manuelle écrite** pour ce que l'E2E ne couvre pas : document étape par étape (action, résultat attendu, point de contrôle) à exécuter par le validateur humain, avec les résultats attendus explicites pour chaque étape du parcours §5.1.
4. **Vérification de la checklist V-01..V-37** sur les écrans de la slice (Dashboard, Plugins liste/détail, page du plugin, palette, écrans de remplacement, Not found) : chaque point applicable vérifié, chaque échec SHOULD justifié par écrit, tout échec MUST corrigé avant la soumission.
5. **Vérification des règles clés** :
   - **LC-007** — la désactivation est un état persisté : après redémarrage d'Orbit, `hello-world` est `Disabled` (pas rechargé automatiquement) ; l'activation ≠ l'installation est démontrée ;
   - **LC-008** — les données du plugin (stockage écrit au Start) sont conservées après désactivation et après désinstallation (vérifiables au détail plugin, zone Données) ;
   - **CUI-504** — la désactivation retire les pages de la navigation en direct, sidebar et index de recherche inclus (CUI-308).
6. **Compte rendu spécial** incluant la démonstration : résultat de chaque étape du parcours, sortie des tests E2E, procédure manuelle et résultats obtenus, checklist V-*, écarts constatés, risques.
7. **Correction des écarts** : tout écart constaté pendant la slice peut être corrigé dans le périmètre des phases 01–04 ; toute correction touchant une décision VALIDATED ou un composant hors périmètre suit la procédure des modifications imprévues (§6).

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est proposée à la validation humaine.
- **Modifications imprévues** : si la slice exige de modifier un composant d'une phase précédente au-delà des corrections de périmètre, expliquer pourquoi, identifier les conséquences, proposer la correction, et demander une validation humaine si une décision VALIDATED est remise en cause.
- Pas de commit ni de push git automatiques ; vérifier l'état du dépôt avant toute modification.
- Aucune fonctionnalité nouvelle des phases 05+ ne doit être pré-implémentée pour « réussir » la slice : la slice démontre l'existant.
- Règles de référence : ARCH-001..005, LC-001..009 (spécialement LC-004/006/007/008), CUI-001, CUI-501..504, CUI-1501..1505, CUI-308, SDK-001..003, PLUGIN-NAV-001/002, V-01..V-37.
- La démonstration doit tourner avec le plugin `hello-world` tel que livré (03-03) : toute retouche du plugin est un écart à documenter.

## 7. Fichiers et composants concernés

- Créés : script de démonstration (rejouable), suite de tests E2E de la slice, document de procédure de validation manuelle.
- Modifiés : uniquement les corrections d'écarts dans le périmètre des phases 01–04, chacune listée et justifiée dans le compte rendu.

## 8. Tests attendus

- **E2E par étape du parcours** (§5.1) :
  - démarrage : Core up, `/api/core/health` répond, composants initialisés ;
  - découverte : `hello-world` enregistré `Installed` (cas d'échec : manifeste corrompu → `InstalledInvalid` avec cause, jamais d'activation) ;
  - chargement : état suit Loading → Starting → Active (LC-004 publié et persisté) ;
  - intégration UI : vue dans la sidebar sous PLUGINS, ouvrable, indexée dans la palette (CUI-308) ;
  - désactivation : cycle de vie complet, page retirée de la navigation et de l'index, route → écran de remplacement (CUI-504) ;
  - redémarrage : plugin `Disabled` persisté (LC-007), données conservées (LC-008), système cohérent (aucune vue fantôme).
- **Retrait en direct** : désactivation pendant la consultation de la page → bandeau + redirection proposée, pas de freeze (CUI-1505).
- **Cas d'échec à couvrir** : redémarrage pendant que le plugin est `Disabled` (aucun auto-start) ; désinstallation puis réactivation du dossier (état reconstruit proprement) ; perte du Core API pendant la slice (bandeau offline, reprise) ; `on_stop` lent (timeout → arrêt forcé, état stable, LC-003).
- **Checklist** : V-01..V-37 exécutées sur les écrans de la slice ; procédure §6 de la checklist respectée (MUST bloquant, SHOULD justifié).

## 9. Critères d'acceptation

1. Le parcours de référence §5.1 passe intégralement, démontré par le scénario scripté et, quand possible, par les tests E2E verts.
2. Chaque étape a un test automatisé OU un point de la procédure manuelle écrite avec résultat attendu — aucun trou non documenté.
3. LC-007, LC-008 et CUI-504 sont vérifiées explicitement, avec preuve (état du registre après redémarrage, données présentes, navigation mise à jour en direct).
4. La checklist V-01..V-37 est verte sur les écrans de la slice (SHOULD justifiés par écrit).
5. Le scénario de démonstration est rejouable en une commande documentée.
6. Tous les écarts corrigés sont listés avec leur justification ; aucune décision VALIDATED remise en cause sans validation humaine.
7. Aucune documentation ni fichier hors périmètre modifié.

## 10. Validation humaine

**Compte rendu spécial** : il doit contenir, en plus du contenu standard (statut proposé, résumé, fichiers créés/modifiés, tests et résultats, critères validés avec preuve, risques, décisions à arbitrer) : le résultat détaillé de **chaque étape du parcours de référence**, la sortie des tests E2E, la procédure manuelle et son résultat, le tableau de la checklist V-01..V-37, la démonstration (transcript ou captures), et la liste des écarts corrigés.

- **VALIDATED** : parcours intégral démontré, E2E/procédure manuelle verts, checklist verte, écarts résolus — **jalon de sortie de la phase 04 acquis** ; les phases 05+ peuvent être préparées.
- **PARTIAL** : la slice passe mais des restes documentés subsistent — le jalon n'est PAS acquis tant que les restes ne sont pas traités.
- **BLOCKED** : un prérequis manque ou une étape du parcours échoue sans contournement légitime.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/` (intégralement) ; `prompts/` (hors rapports produits) ; les décisions VALIDATED.
- Les phases 05+ (permissions, outils, API/MCP des plugins, notifications, monitoring) : aucun pré-implémentation.
- Le plugin `hello-world` et le SDK au-delà de corrections justifiées et documentées.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas « faire passer » la slice en contournant une règle (ex. masquer un état, court-circuiter le LifecycleManager) : un écart documenté vaut mieux qu'une réussite truquée — le compte rendu doit être honnête sur les limites (ARCH-007).
- Le point le plus fragile du parcours est l'étape 6 (redémarrage, état conservé) : LC-007/LC-008 dépendent de la persistance du PluginRegistry (02-02) et des données (01-06) — vérifier après un vrai redémarrage du processus Core, pas après un simple refresh de page.
- Le retrait en direct (CUI-504/CUI-1505) doit être démontré avec un **second acteur** (script/API) qui désactive pendant la consultation : un test qui désactive depuis la même session ne prouve pas le temps réel.
- Si les tests E2E ne peuvent pas couvrir une étape (framework limité), la procédure manuelle doit être si précise qu'un validateur non développeur peut l'exécuter.
- Documenter explicitement ce que la slice ne couvre PAS (permissions, MCP, API des plugins, notifications, monitoring) pour éviter toute conclusion excessive sur la maturité du produit.
