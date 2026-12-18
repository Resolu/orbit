# prompts/15-plugin-ui/ — Phase 15 : extensibilité de l'UI des plugins

Objectif : permettre à un plugin d'exposer l'interface visuelle qu'il veut, au-delà du catalogue fermé `orbit.view/1`, sans jamais exécuter son code dans l'UI Host.

Décision du commanditaire (2026-12-18) : modèle **hybride**.
- Les vues **déclaratives** (`orbit.view/N`) restent le mode par défaut : le Host rend le descriptif avec les composants du design system.
- Une vue peut être **web** : le plugin livre ses propres assets HTML/CSS/JS, le Core les sert, le Host les monte dans une **iframe sandboxée** (origine opaque, pas d'accès au Host) reliée aux services du Core par le pont `orbit.ui.bridge/1`.
- Le périmètre inclut les besoins déjà identifiés par un plugin réel (`next_step.md` à la racine) : boutons qui agissent, publication de vue par le SDK, graphiques, configuration éditable.

Cette décision précise DEC-T10 sans l'annuler : le Host n'exécute toujours aucun code de plugin ; le code web du plugin s'exécute isolé dans l'iframe.

- `15-01-plugin-web-ui-spec.md` — Conception, modèle de menace, contrat du pont, propositions de correction documentaire.
- `15-02-manifest-and-sdk-web-view.md` — Manifeste et SDK : déclaration d'une vue web.
- `15-03-web-asset-serving.md` — Ticket de session et service statique des assets de plugin.
- `15-04-ui-web-view-host.md` — Hôte UI sandboxé et pont côté parent.
- `15-05-bridge-services.md` — Services du pont et permissions.
- `15-06-view-actions.md` — Registre d'actions de vue et dispatch `invoke`.
- `15-07-sdk-view-publication.md` — Publication de vue par le SDK, payloads, reprise.
- `15-08-view-descriptor-v2-schema.md` — `orbit.view/2` : schéma et validation Core.
- `15-09-view-descriptor-v2-ui.md` — Rendu UI de `orbit.view/2` et composants DS.
- `15-10-plugin-config-editing.md` — Configuration éditable des plugins.
- `15-11-reference-plugin-and-validation.md` — Plugin de référence, E2E réels, documentation développeur, validation globale.

Règles de la phase :
- `documentation/` reste intouchable (DEC-J05) : toute divergence est proposée dans `prompts/reports/documentation-corrections.md` (section H) et soumise au commanditaire.
- Aucun commit par les agents : l'orchestrateur valide puis commite.
- Toute vue web est isolée par iframe sandboxée à origine opaque : jamais de jeton loopback, cookie ou accès DOM du Host exposé au plugin.
