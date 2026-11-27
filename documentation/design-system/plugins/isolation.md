# Plugins — Isolation des styles

Objectif : un plugin ne peut pas modifier accidentellement le style global d'Orbit, et l'hôte ne peut pas casser un plugin lors d'une mise à jour du core. L'isolation est bidirectionnelle.

## 1. Règles d'isolation

- **PLUGIN-ISO-001 (MUST)** — Tout CSS d'un plugin est scopé sous la racine du plugin (attribut `[data-plugin="<plugin-id>"]` ou équivalent Shadow DOM). Aucun sélecteur global, aucun style injecté sur `body`, `:root` ou les classes de l'hôte.
- **PLUGIN-ISO-002 (MUST)** — Un plugin ne redéfinit pas une variable `--orbit-*`. La couche sémantique est en lecture seule ; un plugin déclare ses propres variables sous `--plugin-<id>-*` si besoin, alimentées exclusivement par des tokens sémantiques d'Orbit.
- **PLUGIN-ISO-003 (MUST)** — Priorité des styles : tokens de l'hôte > styles du core > styles du plugin (scopés). Un plugin ne peut jamais gagner sur les fondations par spécificité, `!important`, ou couche supérieure.
- **PLUGIN-ISO-004 (MUST)** — Les polices, icônes et librairies tierces du plugin sont encapsulées : si un plugin embarque une police ou une lib d'icônes pour ses Plugin Components, elle est confinée à ses vues et ne peut pas altérer les metrics typographiques des surfaces de l'hôte.
- **PLUGIN-ISO-005 (MUST)** — Interdiction des `position: fixed` non autorisés hors API (toasts, dialogs) : les superpositions passent par `orbit.ui` pour hériter des couches z-index (LAYOUT-Z-001).
- **PLUGIN-ISO-006 (MUST)** — Fuites interdites : pas de mutation du DOM hors de la racine du plugin (pas de montage direct dans `body`, pas de listeners globaux qui modifient le style d'autres zones).

## 2. Test de non-fuite

Chaque PR d'un plugin inclut la vérification suivante (exécutable par l'agent de revue) :

1. Charger une vue native (ex. Agents) à côté d'une vue du plugin : rendu natif pixel-identique avant/après le chargement du plugin.
2. Changer de thème/densité : le plugin suit sans code spécifique (PLUGIN-API-004).
3. Décharger le plugin : aucune rémanence de style, de listener ou de DOM orphelin.
4. Scanner le CSS livré : aucun sélecteur hors racine du plugin, aucune redéfinition `--orbit-*`.

Échec de l'un des quatre points = rejet (V-34).

## 3. Cas des plugins à forte identité

Un plugin peut avoir une identité graphique métier (ex. une visualisation de pipeline avec ses codes couleur de stages). Cadre :

- L'identité s'exprime dans le **contenu** (données colorées par des tokens d'état ou des couleurs déclarées et justifiées), pas dans le **chrome** (fonds, bordures, typographie restent d'Orbit).
- Les couleurs métier (ex. vert Jenkins spécifique) se mappent sur les états canoniques : vert → `state.completed`, rouge → `state.failed`. Le nom d'origine reste dans le libellé ou le tooltip.
- **PLUGIN-ISO-007 (MUST)** — Toute couleur métier d'un plugin est déclarée dans son manifeste avec sa justification et son mapping vers les états canoniques. Une couleur métier non déclarée est un défaut.
- **PLUGIN-ISO-008 (SHOULD)** — Si l'identité métier exige de la couleur de fond (ex. Heatmap), elle utilise des tints ≤ 12 % (COLOR-010) sur des cellules de données, jamais sur les surfaces structurelles.

## 4. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| PLUGIN-ISO-001 | Scoping obligatoire des styles de plugin | MUST |
| PLUGIN-ISO-002 | --orbit-* en lecture seule | MUST |
| PLUGIN-ISO-003 | Priorité : hôte > core > plugin | MUST |
| PLUGIN-ISO-004 | Ressources tierces encapsulées | MUST |
| PLUGIN-ISO-005 | Superpositions via API uniquement | MUST |
| PLUGIN-ISO-006 | Pas de mutation du DOM hors racine | MUST |
| PLUGIN-ISO-007 | Couleurs métier déclarées | MUST |
| PLUGIN-ISO-008 | Couleur métier en tint de donnée uniquement | SHOULD |
