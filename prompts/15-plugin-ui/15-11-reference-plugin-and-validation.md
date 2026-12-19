# PROMPT 15-11 — Plugin de référence, E2E réels, documentation développeur et validation globale

| | |
|---|---|
| **Identifiant** | 15-11 |
| **Phase** | 15 — Extensibilité de l'UI des plugins |
| **Ordre** | 68 / 68 |
| **Prérequis** | 15-10 VALIDATED · 12-03 VALIDATED · 12-02 VALIDATED |
| **Statut** | VALIDATED (2026-12-18, revue orchestrateur : suite complète rejouée **1 956 passed** exit 0, E2E des deux modes, isolation et matrice T1..T14 couvertes, `documentation/` intacte) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) ; toute fonctionnalité métier est un plugin, écrit avec le SDK seul (ARCH-002). La phase 15 a rendu l'UI des plugins extensible : mode web sandboxé (15-02..15-05), actions de vue (15-06), publication par le SDK (15-07), `orbit.view/2` (15-08/15-09) et configuration éditable (15-10).

Il manque la preuve d'ensemble : un plugin de référence qui utilise réellement ces surfaces, des tests E2E à vrais processus, et la documentation développeur. C'est le rôle de ce dernier prompt, dans l'esprit des prompts 12-01..12-03 de la chaîne initiale.

## 2. Objectif

Livrer un plugin de référence `plugins/ui-lab` (nom à confirmer selon les conventions) qui expose une vue déclarative v2 et une vue web, déclenche des actions, lit/écrit sa configuration et consomme les services du pont ; étendre le harnais E2E réel ; documenter l'usage dans `docs-dev/` ; prouver la non-régression complète et produire le rapport de validation de la phase.

## 3. Prérequis à vérifier

- 15-10 VALIDATED (toute la phase 15-01..15-10).
- 12-03 VALIDATED : `docs-dev/` existe.
- 12-02 VALIDATED : `scripts/run-tests.sh` est la commande unique de test.
- Le harnais E2E `tests/e2e/slice_harness.py` fonctionne (`uv run pytest tests/e2e -q`).
- Dépôt propre (hors `next_step.md`).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `prompts/reports/15-01-plugin-web-ui-spec.md` et les rapports 15-02..15-10 (contrats livrés).
- `docs-dev/` (structure et ton de la documentation développeur existante).
- `tests/e2e/slice_harness.py`, `tests/e2e/test_web_ui_auth.py`, `tests/e2e/test_plugin_view.py` (ou équivalents).
- `examples/hello-world/`, `plugins/github-connector/`, `plugins/note-keeper/` (conventions de plugin).
- `documentation/design-system/plugins/*`, `documentation/ui/15-plugin-ui-integration.md`.
- `scripts/run-tests.sh`, `BUILD.md`.

## 5. Tâches à réaliser

### 5.1 Plugin de référence

1. Créer `plugins/ui-lab/` avec :
   - `orbit.plugin.yaml` complet (id, versions, entry, `ui.version`, `ui.navigation[]` avec une vue déclarative (`renderer: declarative`) et une vue web (`renderer: web`, `entry`, `bridge` borné), `config.schema`, capacités/outils minimaux si nécessaire) ;
   - code plugin : enregistrement des vues à l'Initialize, publication des descriptifs au Start (`ctx.ui.publish_view`), au moins deux actions (`register_action`) dont une qui modifie le `state` et republie, un abonnement à un événement propre, lecture/écriture de config ;
   - `ui/` : `index.html`, `app.js`, `app.css` (aucune dépendance tierce, runtime `orbit-ui-bridge.js` chargé depuis le Core), affichant des données fournies par le pont (thème, action, config), avec un bouton qui invoque une action et un état loading/erreur ; un lien de navigation vers la vue déclarative ;
   - `README.md` du plugin (courte).
2. La vue déclarative v2 démontre au moins : `Metric Card`, `Chart` (série liée), `Tabs`, `Form` éditable (un champ + action), `Markdown` sûr.
3. Le plugin respecte le design system (tokens servis par le Core, pas de palette propre) et la sécurité (rien dans l'iframe ne contient le jeton).
4. Ne pas faire du plugin un cas particulier du Core : aucune modification du Core pour l'exemple.

### 5.2 E2E réels

5. Étendre `tests/e2e/slice_harness.py` si nécessaire (installation du plugin `ui-lab`, attente d'activation, navigation vers la vue web).
6. Tests Playwright réels :
   - la vue déclarative v2 s'affiche (metric, chart, tabs, form) et une action de formulaire met à jour l'état de façon visible ;
   - la vue web : l'iframe se charge, le pont affiche le thème et les données, un bouton déclenche une action réelle et le résultat est visible, une notification est reçue par le Host ;
   - la configuration est modifiée depuis l'UI et le plugin la relit (hot reload) ;
   - la désactivation du plugin retire la navigation et remplace la vue par l'écran de remplacement ; les assets retournent 404 ;
   - **isolation** : depuis l'iframe, `window.parent.document` est inaccessible (SecurityError), `localStorage` du Host est inaccessible, aucun jeton n'est présent dans l'URL/DOM de l'iframe ;
   - un message forgé envoyé par l'iframe au Host est refusé (test injecté par `page.evaluate` dans l'iframe) ;
   - la navigation interne via le pont fonctionne et une route non autorisée est refusée ;
   - **matrice des 14 menaces T1..T14** de la spécification §4.9 : un test par ligne applicable, avec un tableau de couverture dans le rapport (menace → test → verdict) ;
   - **accessibilité (WCAG 2.2 AA)** : axe dans l'iframe et sur le Host, parcours clavier (tabs, formulaire), retour du focus au démontage, `prefers-reduced-motion` respecté, contrastes des composants v2 ;
   - **test statique** : aucun `eval`, import dynamique ou `innerHTML` de contenu plugin dans le code du Host (grep/AST test) ;
   - **non-régression** : une vue déclarative v1 se rend toujours sans iframe.
7. Les tests E2E existants restent verts (y compris `test_web_ui_auth.py`).

### 5.3 Documentation développeur

8. Ajouter `docs-dev/plugin-ui.md` (ou l'équivalent de la structure existante) : choisir entre déclaratif et web, écrire une vue v2, structurer les assets web, utiliser le runtime du pont, déclarer `bridge`, publier une vue, enregistrer une action, éditer sa configuration, tester, limites et sécurité. Référencer le plugin `ui-lab` comme exemple.
9. Mettre à jour `docs-dev/README.md` (index) et `BUILD.md` si une commande de démonstration est ajoutée.
10. Ne pas modifier `documentation/` ; les divergences restent en section H.

### 5.4 Validation globale de la phase

11. Exécuter la suite complète : `scripts/run-tests.sh` (backend), `cd ui && npm run test` (Vitest), E2E ciblés, `scripts/run-tests.sh lint`.
12. Produire `prompts/reports/15-11-phase-validation-report.md` : tableau des 11 prompts, statuts, preuves, couverture des besoins Garmin (`next_step.md` §3.1–3.4 → prompt/tests), limites restantes, risques, points ouverts.

## 6. Contraintes techniques

- Le plugin n'importe jamais un module Core interne ; SDK uniquement (ARCH-002).
- Aucune communication directe avec un autre plugin (ARCH-003).
- Pas de dépendance JS tierce dans l'UI du plugin.
- Les tests E2E sont de vrais processus (Core + Vite + Chromium), pas des doubles.
- Déterminisme : attentes explicites, pas de `sleep` arbitraire, nettoyage garanti.
- `documentation/` intouchable (DEC-J05).
- Code typé, testé, sans sur-ingénierie.

## 7. Fichiers et composants concernés

- `plugins/ui-lab/` (manifeste, code, `ui/`, tests, README).
- `tests/e2e/slice_harness.py`, nouveaux fichiers `tests/e2e/test_plugin_web_ui.py`, `tests/e2e/test_plugin_view_v2.py`.
- `docs-dev/plugin-ui.md`, `docs-dev/README.md`, éventuellement `BUILD.md`.
- `prompts/reports/15-11-phase-validation-report.md`.

## 8. Tests attendus

- Tests du plugin `ui-lab` (unitaires : actions, config, publication ; intégration : installation/activation).
- E2E listés en §5.2, exécutés et verts.
- Isolation iframe prouvée (accès parent refusé, jeton absent, message forgé rejeté).
- Non-régression complète : suite backend, Vitest, E2E existants, lint.
- `documentation/` intacte.

## 9. Critères d'acceptation

1. Le plugin `ui-lab` s'installe, s'active et expose une vue déclarative v2 et une vue web.
2. Les actions de vue fonctionnent depuis la vue déclarative et depuis l'iframe.
3. La configuration se modifie depuis l'UI et le plugin la relit.
4. Les assets ne sont plus servis après désactivation ; la vue est remplacée.
5. L'isolation iframe est prouvée : pas d'accès au parent, pas de jeton, messages forgés rejetés.
6. La documentation `docs-dev/plugin-ui.md` permet de reproduire les deux modes.
7. Toute la suite de tests passe (résultats exacts dans le rapport final).
8. `documentation/` est intacte ; aucun commit.

## 10. Validation humaine

L'agent produit `prompts/reports/15-11-phase-validation-report.md` (statut proposé, résumé, fichiers, décisions, tests exacts, AC PASS/FAIL/PARTIAL avec preuve, limites, points ouverts). L'orchestrateur rejoue la suite complète, vérifie l'isolation et valide la fin de la phase. L'agent s'arrête ensuite : la phase 15 est close après validation humaine.

## 11. Ne pas modifier

- `documentation/` (divergences → section H).
- `next_step.md`.
- `prompts/README.md`, prompts validés, `prompts/reports/decisions-journal.md`.
- Le Core, le SDK ou l'UI au-delà de corrections de bugs réels trouvés par les E2E (justifiées, testées et signalées).
- Aucun commit, push, stash, checkout ou reset.

## 12. Livrables et points de vigilance

Livrables : plugin de référence, tests E2E, documentation développeur, rapport de validation de phase.

Pièges :
- Un plugin d'exemple qui ne s'active pas sur un vrai Core ne prouve rien : l'installer réellement par le pipeline (zip/dossier), pas en important son module à la main.
- Les tests Playwright dans une iframe sandboxée nécessitent `page.frame_locator` / `frame()` : bien cibler le cadre.
- L'isolation se prouve depuis l'iframe elle-même, pas depuis le Host.
- Ne pas laisser un serveur Vite ou un processus Core orphelin après les tests.
- La mise à jour de `docs-dev` doit être exacte par rapport au code livré (pas de promesse non implémentée).
- Un plugin de référence ne doit pas recevoir de privilèges spéciaux du Core.
