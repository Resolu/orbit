# PROMPT 04-11 — Page Paramètres

| | |
|---|---|
| **Identifiant** | 04-11 |
| **Phase** | 04 — Core UI |
| **Ordre** | 31 / 55 |
| **Prérequis** | 04-01 VALIDATED · 04-02 VALIDATED · 04-03 VALIDATED · 01-04 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001). Le Core UI fournit les pages natives pour administrer le système. La page **Paramètres** (`/settings`) permet de consulter et modifier la configuration globale du Core et, éventuellement, des paramètres UI.

## 2. Objectif

Implémenter la page `/settings` : configuration globale d'Orbit, avec sections organisées pour les paramètres du Core, les préférences UI, et les informations système. Cette page consomme le ConfigurationManager (01-04) et expose les paramètres modifiables.

## 3. Prérequis à vérifier

- **04-01 VALIDATED** : UI Host et design tokens en place.
- **04-02 VALIDATED** : bibliothèque de composants incluant Form Layout, Select, Toggle, Input, Tabs, Card, Panel.
- **04-03 VALIDATED** : routage interne avec la route `/settings` réservée et navigation fonctionnelle.
- **01-04 VALIDATED** : ConfigurationManager fonctionnel avec schémas pydantic et validation.
- Le Core expose un endpoint d'API pour consulter et modifier la configuration.

Sinon : **BLOCKED** — le ConfigurationManager est une dépendance stricte.

## 4. Documents à consulter

- `documentation/ui/14-settings.md` — **document principal** : structure, sections, règles.
- `documentation/architecture/15-configuration-and-storage.md` — §2.1 (fichier `config/orbit.toml`), §3 (schémas pydantic), §5 (changement à chaud).
- `documentation/design-system/components/forms.md` — FORM-001..006, INPUT-001..004, SELECT-001..005, TOGGLE-001/002.
- `documentation/design-system/components/cards.md` — CARD-001..008.
- `documentation/design-system/patterns/empty-states.md` — EMPTY-001..007.
- `documentation/design-system/patterns/error-handling.md` — gestion des erreurs.

## 5. Tâches à réaliser

1. **Structure de la page** :
   - Sidebar de navigation interne avec sections : **Core**, **UI**, **Système**, **À propos**.
   - Zone de contenu avec le contenu de la section sélectionnée.

2. **Section Core** (paramètres du Core) :
   - **Répertoire des plugins** : chemin `ORBIT_PLUGINS_DIR` (lecture seule avec tooltip explicite).
   - **Répertoire de données** : chemin `ORBIT_HOME` (lecture seule).
   - **Port HTTP** : numéro de port (modifiable, validation : port libre, redémarrage requis).
   - **Niveau de log par défaut** : Select (trace/debug/info/warn/error) pour le Core.
   - **Taille max des logs** : nombre de lignes ou taille en Mo (modifiable, validation).
   - **Timeout des transitions** : valeurs par défaut pour les timeouts de plugin (modifiable).
   - Bouton **[Sauvegarder]** (Primary) + **[Annuler]** (Secondary) pour les modifications.

3. **Section UI** (préférences d'interface) :
   - **Thème** : aucun contrôle de thème en v1 (UI-DEC-V09, TRANCHÉE) — le contrôle apparaîtra dans cette section avec le thème clair post-v1.
   - **Langue** : Select des langues disponibles (I18N-001).
   - **Densité** : Select (Compacte/Par défaut/Confortable) — mappe sur les tokens de spacing.
   - **Notifications** :
     - Activer/désactiver les toasts (Toggle).
     - Durée des toasts : Slider (1–10 secondes, TOAST-002).
     - Niveau minimal pour les toasts : Select (info/warn/error/critical).
   - **Comportement** :
     - Follow par défaut dans les logs (Toggle, DATA-005).
     - Virtualisation activée (Toggle, TABLE-001).
   - Bouton **[Sauvegarder]** pour les préférences UI (stockées dans localStorage ou profil utilisateur).

4. **Section Système** (informations et actions) :
   - **Version d'Orbit** : affichage de la version du Core (lecture seule).
   - **Version du SDK** : affichage de la version (lecture seule).
   - **Environnement** : Python version, OS, architecture (lecture seule).
   - **Actions** :
     - [Redémarrer Orbit] (bouton Danger avec confirmation CONFIRM-001..004).
     - [Vérifier les mises à jour] (bouton Secondary).

5. **Section À propos** :
   - Nom et version d'Orbit.
   - Lien vers la documentation.
   - Lien vers le dépôt GitHub (si configuré).
   - Licence.
   - Crédits et mentions légales.

6. **Gestion des modifications** :
   - Détection des changements non sauvegardés (indicateur visuel, CUI-003).
   - Validation côté frontend avant envoi (ex. : port valide, taille max > 0).
   - Messages de confirmation après sauvegarde réussie (Toast, TOAST-001).
   - Messages d'erreur explicites en cas d'échec (ALERT-001..004).

7. **Gestion des états** :
   - **Loading** : skeletons sur les sections en chargement.
   - **Empty** : non applicable — la page affiche toujours au moins les informations système.
   - **Error** : Error State + Retry pour les sections dynamiques.
   - **Success** : Toast de confirmation après sauvegarde.

8. **Sécurité** :
   - Les paramètres sensibles (ex. : secrets) ne sont **jamais** affichés ni modifiables via cette page (CUI-004, SEC-004).
   - Les modifications de configuration Core nécessitent une confirmation explicite si elles impactent le fonctionnement (CONFIRM-001..004).

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** — toute correction nécessaire est signalée, jamais appliquée.
- **Pas de logique métier dans le Core UI** (ARCH-001, CUI-002) : cette page modifie uniquement la configuration, jamais le comportement métier.
- **Configuration validée** : toutes les modifications passent par le ConfigurationManager avec validation pydantic (arch. 15 §3).
- **Changement à chaud** : si supporté par le Core (arch. 15 §5), les modifications sont appliquées immédiatement ; sinon, un redémarrage est requis (indiqué dans l'UI).
- **Préférences UI** : stockées séparément de la configuration Core (localStorage ou endpoint dédié).

## 7. Fichiers et composants concernés

```text
ui/src/pages/SettingsPage.vue              (page principale)
ui/src/pages/settings/SettingsSidebar.vue   (sidebar de navigation)
ui/src/pages/settings/CoreSettings.vue     (section Core)
ui/src/pages/settings/UIPreferences.vue    (section UI)
ui/src/pages/settings/SystemInfo.vue       (section Système)
ui/src/pages/settings/AboutPage.vue        (section À propos)
ui/src/api/settings.ts                     (appels API vers le Core)
ui/src/api/preferences.ts                  (préférences UI)
ui/src/router/index.ts                      (route /settings)
```

## 8. Tests attendus

- **Nominal** : page chargée, toutes les sections accessibles, navigation entre sections.
- **Modification Core** : changer le port → validation → sauvegarde → confirmation.
- **Modification UI** : changer le thème → sauvegarde → UI mise à jour.
- **Validation** : port invalide → erreur affichée, sauvegarde bloquée.
- **Actions système** : redémarrage → confirmation → action exécutée.
- **États** : loading, success, error affichent les messages corrects.
- **Responsive** : sidebar devient overlay en compact.
- **Cas d'échec** : erreur réseau → Error State + Retry.

## 9. Critères d'acceptation

1. La page `/settings` est accessible via la navigation et l'URL directe.
2. Toutes les sections (Core, UI, Système, À propos) sont implémentées et fonctionnelles.
3. Les paramètres du Core sont modifiables et validés côté frontend.
4. Les préférences UI sont sauvegardées et appliquées.
5. Les informations système sont affichées correctement.
6. Les actions (redémarrage, vérification des mises à jour) fonctionnent avec confirmation.
7. Les modifications nécessitant un redémarrage sont indiquées.
8. Tous les états (loading, success, error) sont conformes.
9. La page est conforme WCAG 2.2 AA.
10. Aucune documentation modifiée.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, captures d'écran des sections, tests exécutés et résultats, critères d'acceptation avec preuve, risques identifiés.

- **VALIDATED** : page fonctionnelle, critères 1–10 vérifiés.
- **PARTIAL** : sections partielles, restes listés.
- **BLOCKED** : dépendances manquantes (ConfigurationManager non VALIDATED).

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Le ConfigurationManager de 01-04.
- La configuration `config/orbit.toml` directement (toujours via API).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- La section Thème dépend de UI-OQ-01 (sélecteur de thème) — vérifier dans `prompts/reports/decisions-journal.md` si cette décision est VALIDATED ou RESTE-OPEN. Si RESTE-OPEN, implémenter un placeholder et documenter la dépendance.
- Les paramètres de notification (durée, niveau minimal) doivent être cohérents avec TOAST-002 (3 niveaux : low/normal/critical → 5 s / 8 s / persistante).
- Le redémarrage d'Orbit doit être implémenté via l'API du Core (si disponible) ou une commande CLI — à documenter dans le compte rendu.
- Les préférences UI stockées en localStorage ne survivent pas à un changement de navigateur — c'est acceptable en v1 (mono-utilisateur).
- La page ne doit **jamais** exposer de secrets ou de données sensibles (SEC-004, CUI-004).
