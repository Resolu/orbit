# Shared Components — niveau 3

Les Shared Components (niveau 3 de l'architecture du design system, `plugins/integration.md` §2) sont des compositions récurrentes documentées au format COMP-USE-003, consommables par le Core UI et les plugins comme le catalogue de niveau 2. Ces trois compositions sont issues de la documentation du Core UI (`documentation/ui/16-design-system.md` §2) et ont été **validées pour entrée au catalogue** (UI-EVOL-04, commanditaire 2026-11-28). Chaque composant suit les 11 sections du format ; les points non chiffrés (dimensions exactes, tokens candidats) sont figés à l'implémentation dans le respect des tokens existants.

## Règles transverses

- **SHARED-001 (MUST)** — Un Shared Component est consommé comme un composant du catalogue (COMP-USE-001/002) : pas de re-style local, variations par props/variantes documentées uniquement.
- **SHARED-002 (MUST)** — Les trois compositions sont documentées et implémentées **une seule fois** (ce fichier) ; toute implémentation divergente dans une page du Core UI ou un plugin est un défaut bloquant (CUI-1602).

## 1. Ref Display

1. **Objectif** : affichage standard d'une référence technique (`tool:core.http-request@1`, `gr_01H…`, route).
2. **Cas d'utilisation** : détails d'outil, de capacité, de grant, de route, de notification (03 §3, 06, 07, 08, 13).
3. **Variantes** : inline (dans une ligne de texte) ; bloc (ligne dédiée d'un Key Value List) ; avec badge de version.
4. **Dimensions** : hauteur alignée sur la densité courante (28/36/44) ; largeur max du conteneur, jamais de débordement.
5. **Espacements** : gaps tokenisés (`space.1`/`space.2`) entre les segments.
6. **Couleurs** : fond `surface.secondary`, texte `text.primary`, méta `text.muted`.
7. **Typographie** : `mono.md` (TYPO-001) ; troncature centrale (`…` au milieu) si débordement (TYPO-007).
8. **États** : default, hover (révèle l'action de copie), focus (tabbable), copié (confirmation temporaire « Copied »).
9. **Interactions** : copie au hover (bouton icône), tooltip complet au focus/hover prolongé (TIP-*) montrant la référence intégrale.
10. **Comportement responsive** : la troncature centrale s'adapte à la largeur ; jamais de retour à la ligne en variante inline.
11. **Erreurs d'utilisation à éviter** : coder la référence en texte brut mono sans copie ni troncature ; couper par la fin (préfixe seul) quand la partie discriminante est au milieu ; utiliser une police proportionnelle.

Base : TYPO-001/007, KV-002.

## 2. Consumer Access List

1. **Objectif** : tableau « consommateur × état d'autorisation × action » réutilisé à l'identique par plusieurs pages.
2. **Cas d'utilisation** : Outils (`documentation/ui/06` §3), Capacités (07 §3), Permissions (08).
3. **Variantes** : avec filtre par état ; avec actions groupées (accorder/révoquer en lot) ; lecture seule (contexte plugin désactivé, UI-DEC-V05).
4. **Dimensions** : densités Table 28/36/44 (TABLE-001..008) ; colonnes : consommateur (Ref Display), capacité/outil (Ref Display), état (Status Indicator), actions (Icon Button / Dropdown).
5. **Espacements** : ceux de la Table ; cellules d'action alignées à droite.
6. **Couleurs** : états via `color.state.*` uniquement (COLOR-STATE-001) ; lignes sélectionnées SURF-005.
7. **Typographie** : `type.body.md` ; références en `mono.md` via Ref Display.
8. **États** : loading (Skeleton Loader), empty (EMPTY-003 avec action contextuelle « Accorder un accès »), erreur (ERR-*), ligne désactivée si plugin source désactivé.
9. **Interactions** : chaque changement d'état passe par confirmation si révocatoire (CONFIRM-*) ; actions vérifiées par le Core, jamais par l'UI (CUI-004).
10. **Comportement responsive** : sur étroit, colonne état réduite au glyphe + tooltip (A11Y-003).
11. **Erreurs d'utilisation à éviter** : dupliquer une table maison par page ; masquer une ligne au lieu de la désactiver avec explication (UI-DEC-P04) ; inventer un état hors matrice.

Base : TABLE-*, CUI-104.

## 3. Request Card

1. **Objectif** : carte de demande d'action interactive émise par un plugin et rendue par le Core.
2. **Cas d'utilisation** : centre de notifications (13 §4), modale critique (13 §4.2, UI-DEC-P05), réconciliation après reconnexion.
3. **Variantes** : inline (dans la liste du centre de notifications) ; modale critique (priorité `critical`, focus trap CONFIRM-003) ; expirée (lecture seule, décision figée).
4. **Dimensions** : largeur du conteneur ; zone actions en bas ; compte à rebours en `mono.md`.
5. **Espacements** : `space.3` entre corps et actions ; `space.2` entre actions.
6. **Couleurs** : fond `surface.primary`, bordure selon priorité (warning pour `critical`) ; états `color.state.*`.
7. **Typographie** : titre `type.heading.sm`, corps `type.body.md`, payload technique en Code Block replié (CODE-001..003).
8. **États** : pending (actions actives, compte à rebours), answered (décision affichée, `answered_at/by`), expired (disabled + libellé), cancelled.
9. **Interactions** : la décision est relayée au plugin émetteur via l'EventBus (CUI-1308), jamais exécutée par le Core (UI-DEC-V06) ; pas de fermeture muette d'une demande `critical` (UI-DEC-P05) ; réponse unique garantie par le NotificationCenter (CUI-1311).
10. **Comportement responsive** : en `< 1024 px`, non concerné en v1 (LAYOUT-018, DEC-T12) ; la carte reste lisible en densité compacte.
11. **Erreurs d'utilisation à éviter** : rendre les actions côté plugin (PLUGIN-ISO-005) ; permettre plusieurs réponses ; masquer le compte à rebours ; traiter l'expiration côté UI plutôt que côté Core.

Base : NOTIF-*, CONFIRM-*, STREAM-*.

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| SHARED-001 | Consommation identique aux composants du catalogue (COMP-USE-001/002) | MUST |
| SHARED-002 | Une seule implémentation par composition, documentée ici | MUST |
