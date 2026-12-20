# prompts/ — Feuille de route de développement par prompts

Point d'entrée de la chaîne de prompts qui conduit le projet depuis la validation des documentations jusqu'à une première version fonctionnelle. Chaque fichier est un **prompt autonome destiné à Mistral Vibe** : exécuté un par un, dans l'ordre, jamais enchaîné automatiquement — chaque prompt se termine par un compte rendu puis une attente de validation humaine.

Entrée unique : `README.md` (objectifs, règles transverses, gabarit, ordre d'exécution).

| Phase | Dossier | Thème |
|---|---|---|
| 00 | [`00-project-preparation/`](00-project-preparation/AGENTS.md) | Préparation : audit, décisions, roadmap (aucun code) |
| 01 | [`01-foundations/`](01-foundations/AGENTS.md) | Fondations : bootstrap, événements, config, logs, stockage |
| 02 | [`02-plugin-system/`](02-plugin-system/AGENTS.md) | Plugin System : manifeste, registre, loader, lifecycle |
| 03 | [`03-plugin-sdk/`](03-plugin-sdk/AGENTS.md) | Plugin SDK et plugin de démonstration |
| 04 | [`04-core-ui/`](04-core-ui/AGENTS.md) | Core UI : hôte, design system, navigation, dashboard |
| 05 | [`05-permissions/`](05-permissions/AGENTS.md) | Permissions : registres, manager, demandes d'accès |
| 06 | [`06-tools/`](06-tools/AGENTS.md) | Outils : registre, outils natifs, UI |
| 07 | [`07-api-gateway/`](07-api-gateway/AGENTS.md) | Passerelle API : routes plugins, auth |
| 08 | [`08-mcp-gateway/`](08-mcp-gateway/AGENTS.md) | Passerelle MCP : exposition et consommation |
| 09 | [`09-notifications/`](09-notifications/AGENTS.md) | Notifications : centre, demandes d'action, UI |
| 10 | [`10-monitoring/`](10-monitoring/AGENTS.md) | Supervision : santé et UI |
| 11 | [`11-security/`](11-security/AGENTS.md) | Sécurité : identité, secrets, audit |
| 12 | [`12-global-validation/`](12-global-validation/AGENTS.md) | Validation globale : plugin d'exemple, tests, doc dev |
| 15 | [`15-plugin-ui/`](15-plugin-ui/AGENTS.md) | Extensibilité de l'UI des plugins : vues web sandboxées, actions, publication, `orbit.view/2`, configuration éditable |
