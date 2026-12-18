# Plugins — API de design

L'API de design est le contrat unique entre un plugin et le système visuel d'Orbit. Elle est fournie par l'hôte (Orbit) à chaque plugin au chargement. Un plugin ne lit jamais les styles d'Orbit par effet de bord (sélecteurs, variables globales indocumentées).

## 1. Forme de l'API (contrat conceptuel)

L'implémentation concrète dépend du framework d'exécution ; le contrat, lui, est fixe. L'hôte expose à chaque plugin un objet `orbit.ui` aux capacités suivantes :

```
orbit.ui
├── tokens        // lecture des tokens sémantiques (valeurs résolues du thème courant)
├── components    // catalogue Core Components (niveau 2) + Shared Components (niveau 3)
├── icons         // rendu d'icônes Lucide + registre déclaré du plugin
├── notify        // toasts, notifications et demandes d'action (files gérées par l'hôte)
├── dialogs       // confirmations, formulaires modaux, command palette
├── navigation    // enregistrement de vues, liens internes, état de navigation
├── search        // enregistrement d'éléments recherchables dans la palette (CUI-310)
├── status        // rendu d'états fonctionnels (Status Indicator, états canoniques)
└── theme         // écoute des changements de thème/densité (lecture seule)
```

- **PLUGIN-API-001 (MUST)** — Un plugin accède aux ressources visuelles uniquement via `orbit.ui`. Toute lecture directe du DOM de l'hôte, de ses variables CSS privées ou de ses modules internes est un défaut bloquant.
- **PLUGIN-API-002 (MUST)** — L'API est en lecture seule : un plugin ne mute jamais un token, un thème, une densité ou un composant du core.
- **PLUGIN-API-003 (MUST)** — L'API est versionnée (`orbit.ui.version`). Un plugin déclare sa compatibilité majeure dans son manifeste ; l'hôte refuse le chargement d'un plugin incompatible plutôt que de rendre une interface dégradée.

## 2. Contrats par capacité

### tokens
- Lecture des tokens sémantiques uniquement (`surface.primary`, `text.muted`, `space.4`…). Les primitives ne sont pas exposées.
- **PLUGIN-API-004 (MUST)** — Un plugin résout les tokens au rendu (les consomme comme variables vivantes), jamais en valeur figée au build : un changement de thème doit se propager au plugin sans recompilation.
- `orbit.ui.theme.subscribe(fn)` permet de réagir à un changement de thème ou de densité.

### components
- Le catalogue complet est disponible ; les props sont celles documentées dans components/.
- **PLUGIN-API-005 (MUST)** — Un plugin n'étend pas un Core Component par surcharge de styles internes ; les variantes nécessaires sont demandées en évolution (PLUGIN-002) ou le composant est wrappé sans toucher à son style.

### notify
- `notify.toast({ level: 'success'|'error'|'info'|'warning', message, duration? })` et `notify.push({ title, body, source: pluginId })`.
- `notify.request({ title, body, actions[], priority: 'low'|'normal'|'critical', expires_at?, context? }) → request_id` — **demandes d'action** (UI-EVOL-02, VALIDATED) : persistées par le NotificationCenter du Core, réponse utilisateur relayée au plugin émetteur via l'EventBus (CUI-1308) ; la modale critique (`critical`, UI-DEC-P05) est rendue par le Core, jamais par le plugin (PLUGIN-ISO-005).
- L'hôte gère la file, le quota et le centre de notifications ; le plugin ne crée jamais sa propre couche de toast (voir components/feedback.md et patterns/asynchronous-operations.md).

### dialogs
- `dialogs.confirm({ title, message, confirmLabel, danger? }) → Promise<boolean>`, `dialogs.form(...)`, `dialogs.commandPalette(...)`.
- **PLUGIN-API-006 (MUST)** — Toute confirmation passe par `dialogs.confirm` (UX-005) ; les plugins n'implémentent pas leur propre modale native.

### navigation
- `navigation.register_view({ id, label, icon, route, section?, permission?, title?, description?, shortcuts? })` (contrat `ui/15` §2, UI-EVOL-03), `navigation.navigate(routeId, params?)`, `navigation.onNavigate(fn)`.
- Le breadcrumb, la restauration de contexte (UX-004) et la validation des raccourcis proposés (`shortcuts`, contre KEYB-001) sont gérés par l'hôte.

### status
- `status.render(state, options)` avec les neuf états canoniques de `tokens/README.md` §2.10. Aucun état custom (COLOR-STATE-003).

### search
- `search.register({ id, label, icon, target, keywords? })` — **enregistrement de recherche** (UI-EVOL-02, VALIDATED ; CUI-310) : ajoute l'élément au groupe « Écosystème » de la palette (SEARCH-002, cinq groupes). Résolu par le Core, filtré par permissions (CUI-309) ; `target` doit référencer une page déclarée du manifeste (`ui.navigation`), jamais une URL externe arbitraire (UI-DEC-V07). Le désenregistrement suit le cycle de vie du plugin (UI-DEC-V05).

## 3. Exemple d'intégration type

```ts
// Dans une vue d'un plugin "ci-monitor"
const { components, status, notify, dialogs } = orbit.ui;

function BuildRow({ build }) {
  return components.Row
    .title(`${build.name} #${build.number}`)          // type.body.md, text.primary
    .meta(`#${build.commit.slice(0, 8)}`, 'mono.md')  // mono, text.muted
    .status(status.render(build.state))               // état canonique + glyphe + libellé
    .actions(
      components.IconButton({ icon: 'refresh-cw', label: 'Re-run build' }),
      components.IconButton({ icon: 'trash-2', label: 'Delete build',
        onClick: () =>
          dialogs.confirm({
            title: 'Delete build',
            message: `Delete build ${build.name} #${build.number}? This cannot be undone.`,
            confirmLabel: 'Delete', danger: true,
          }).then(ok => ok && notify.toast({ level: 'success', message: 'Build deleted' })),
      }),
    );
}
```

Ce rendu est automatiquement cohérent : tokens à jour, densités supportées, a11y, états, navigation.

## 4. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| PLUGIN-API-001 | Accès via orbit.ui uniquement | MUST |
| PLUGIN-API-002 | API en lecture seule | MUST |
| PLUGIN-API-003 | Versionning et refus de chargement incompatible | MUST |
| PLUGIN-API-004 | Tokens résolus au rendu | MUST |
| PLUGIN-API-005 | Pas de surcharge de style des Core Components | MUST |
| PLUGIN-API-006 | Confirmations via dialogs.confirm | MUST |
