# Identité — Developer Control Center

## 1. Positionnement

Orbit est un **Developer Control Center** : 70 % Developer/Engineering, 30 % Mission Control. Références : Linear (sobriété, vitesse), Vercel (élégance, clarté), Grafana (densité de supervision maîtrisée).

L'interface doit donner l'impression de maîtrise, de précision et de professionnalisme. L'utilisateur passe des heures dans Orbit : l'identité doit rester confortable à longue exposition — peu de couleurs vives, peu de bruit visuel, une densité maîtrisée.

## 2. Ce qu'Orbit est

- Un poste de pilotage précis : chaque donnée visible est actionnable ou diagnostique.
- Un système cohérent : un agent, un build ou un ticket en échec se ressemblent.
- Un outil rapide : le feedback visuel arrive avant la réflexion.
- Une plateforme qui accueille des plugins comme des citoyens de premier ordre.

## 3. Ce qu'Orbit n'est jamais

- **VIS-ID-001 (MUST)** — Jamais un tableau de bord surchargé : pas de grille de widgets décoratifs, chaque zone affichée répond à une question de l'utilisateur.
- **VIS-ID-002 (MUST)** — Jamais un terminal déguisé : pas d'UI intégralement monospace, pas d'esthétique phosphore vert, pas de fond noir pur.
- **VIS-ID-003 (MUST)** — Jamais futuriste : pas de glow, pas de néon, pas d'effets lumineux, pas de glassmorphisme.
- **VIS-ID-004 (MUST)** — Jamais un assemblage de plugins : chaque plugin passe par les fondations d'Orbit (voir plugins/), aucun style étranger ne doit être perceptible.
- **VIS-ID-005 (MUST)** — Jamais un SaaS générique : pas d'illustrations décoratives de type marketing, pas de pages hero, pas d'emphase émotionnelle. L'accueil d'une vue est son contenu utile, pas un message de bienvenue.

## 4. Les dix principes fondateurs

| # | Principe | Conséquence mesurable |
|---|---|---|
| 1 | Sobriété visuelle | Budget de couleurs par vue (COLOR-008), pas de dégradés (COLOR-005) |
| 2 | Lisibilité avant décoration | Toute donnée informative ≥ 4.5:1, troncature documentée (TYPO-007) |
| 3 | Densité maîtrisée | Trois densités tokenisées (SPACE-006), pas de hauteur arbitraire |
| 4 | Hiérarchie évidente | Sauts typographiques ≥ 2 niveaux (TYPO-005) |
| 5 | Fonction avant esthétique | Pas d'encart sans fonction (SURF-006), pas d'icône sans sens (ICON-006) |
| 6 | Cohérence inter-interfaces | Composants du catalogue obligatoires (COMP-USE-001) |
| 7 | Couleur mesurée | Un accent dominant par vue (COLOR-002) |
| 8 | Animations utiles | Patrons nommés fermés (ANIM-004) |
| 9 | Moderne sans effet de mode | Interdictions ANIM-009, VIS-ID-003 |
| 10 | Simplicité malgré la richesse | Progressive disclosure (UX-013) |

## 5. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| VIS-ID-001 | Pas de dashboard surchargé | MUST |
| VIS-ID-002 | Pas de terminal déguisé | MUST |
| VIS-ID-003 | Pas d'effets futuristes/lumineux | MUST |
| VIS-ID-004 | Pas d'assemblage de plugins | MUST |
| VIS-ID-005 | Pas de SaaS générique/marketing | MUST |
