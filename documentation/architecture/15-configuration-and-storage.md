# 15 — Configuration et stockage

## 1. Les cinq familles de données (mandat §14)

| Famille | Emplacement | Propriétaire | Survit à la désinstallation du plugin |
|---|---|---|---|
| Configuration globale d'Orbit | `config/orbit.toml` | Core | — |
| Configuration d'un plugin | `data/plugins/<id>/config.toml` | Core (écriture UI) / plugin (lecture) | oui |
| Données persistantes d'un plugin | `data/plugins/<id>/storage.db` | Plugin (via SDK) | oui (DEC-V17) |
| Données temporaires | `data/plugins/<id>/tmp/` | Plugin | purgeables |
| Données internes du Core | `data/core/orbit.db` | Core | — |

Règle d'or (04§4) : **le dossier du plugin est jetable, l'espace de données est durable.**

## 2. Configuration

### 2.1 Format et emplacements (VALIDATED — DEC-P06)

TOML, pour la lisibilité des fichiers édités par des humains et `tomllib` en stdlib (Python ≥ 3.11).

```toml
# config/orbit.toml — configuration globale
[server]
host = "127.0.0.1"
port = 8420

[plugins]
auto_activate = true            # défaut ; surchargeable par plugin
stop_timeout_seconds = 20

[plugins.overrides.github-connector]
auto_activate = false

[events]
subscriber_buffer = 1000

[logs]
level = "info"
retention_days = 14
```

```toml
# data/plugins/github-connector/config.toml — configuration du plugin
poll_interval_seconds = 30
repositories = ["org/repo-a", "org/repo-b"]
[filters]
include_drafts = false
```

### 2.2 Validation par schéma

- Chaque plugin déclare `config.schema` (JSON Schema) + `config.defaults` dans son manifeste ([05](05-plugin-manifest.md)).
- Le ConfigurationManager valide au chargement : configuration invalide → plugin **chargé en échec de config** (`InstalledInvalid` cause config) avec les détails, jamais démarré avec une config partiellement valide.
- La configuration globale d'Orbit a son propre schéma interne (versionné).

### 2.3 Cycle de vie de la configuration

| Opération | Comportement |
|---|---|
| Lecture (plugin) | `ctx.config` — valeurs fusionnées : defaults (manifeste) < fichier du plugin < overrides globaux |
| Écriture (plugin sur sa propre config) | Autorisée via SDK (`ctx.config.save()`), bornée à `data/plugins/<id>/` |
| Édition par l'utilisateur | Via l'UI d'Orbit (formulaires générés du schéma — design system §forms) ou édition directe du fichier |
| Changement à chaud | Le ConfigurationManager détecte la modification, revalide, publie `core.config.changed` / `plugin.<id>.config.changed` ; le plugin réagit via `config.on_change` (07§3.2). Configuration invalide à chaud : **l'ancienne config reste active** + notification d'erreur |
| Secrets | Pas dans les fichiers de configuration : `ctx.secrets` (chiffrés au repos, DEC-V25) |

## 3. Stockage des plugins

### 3.1 Choix (VALIDATED — DEC-P05)

**SQLite, un fichier par plugin**, exposé au SDK sous forme d'API **document/KV** (pas SQL brut en v1).

| Critère | SQLite par plugin | JSON files | Postgres embarqué |
|---|---|---|---|
| Transactions | Oui | Non (à construire) | Oui |
| Requêtes | Oui (via l'API query) | Non | Oui |
| Isolation par plugin | Triviale (1 fichier = 1 plugin) | Triviale | Complexe |
| Opérationnel (sauvegarde = copie de fichier) | Trivial | Trivial | Lourd |
| Risque de dépendance croisée | Nul | Nul | Nécessite un serveur |

Justification : un plugin n'a typiquement pas besoin d'un vrai SGBD client-serveur ; SQLite offre transactions et requêtes sans exploitation. Un fichier par plugin simplifie radicalement l'isolation, la sauvegarde, la purge et la portabilité. L'API SDK reste **de haut niveau** (document/KV) pour permettre d'échanger le moteur sans casser les plugins (18) ; un accès SQL direct pour les besoins avancés est une extension possible en v2 (OPEN mineur).

**Lecture par contrats (VALIDATED — DEC-P13)** : le stockage est le fournisseur par défaut d'un contrat technique générique ([11§1.1](11-capability-system.md)) ; l'API de haut niveau ci-dessus est déjà conçue pour que l'implémentation puisse évoluer, voire être remplacée, sans casser les consommateurs.

### 3.2 API SDK (07§3.3)

```python
class PluginStorage:
    def get(self, collection: str, key: str) -> Document | None
    def set(self, collection: str, key: str, doc: Mapping) -> None
    def delete(self, collection: str, key: str) -> bool
    def query(self, collection: str, filter: Mapping, *,
              limit: int = 100, cursor: str | None = None) -> Page[Document]
    def transaction(self) -> Transaction          # contexte atomique local
    def blobs(self) -> BlobStore                  # gros binaires (fichiers)
    def tmp(self) -> TmpSpace                     # data/plugins/<id>/tmp/ — purgeables

class BlobStore:
    def put(self, name: str, data: bytes | Path) -> BlobRef
    def get(self, ref: BlobRef) -> bytes
    def path(self, ref: BlobRef) -> Path          # lecture seule, sandboxée
```

Règles :

- **STOR-001 (MUST)** — Un plugin ne peut accéder qu'à son propre espace (`data/plugins/<son-id>/`) ; toute tentative d'échappement de chemin est refusée et journalisée.
- **STOR-002 (MUST)** — Les opérations sont atomiques par transaction ; le stockage d'un plugin en subprocess passe par l'IPC (09§4.1) — **jamais** par un accès direct au fichier SQLite depuis deux processus (verrouillage fragile).
- **STOR-003 (SHOULD)** — Les blobs volumineux sont stockés hors SQLite (fichiers + référence), l'API gère la mise en scène.
- **STOR-004 (MUST)** — `tmp/` est purgé au Stop du plugin si configuré, et au moins à chaque démarrage d'Orbit.

## 4. Sauvegarde et suppression

| Opération | Mécanisme |
|---|---|
| Sauvegarde d'un plugin | Copie cohérente de `data/plugins/<id>/` (SQLite backup API pour storage.db) ; déclenchable par l'UI ou avant une opération risquée (mise à jour majeure) |
| Sauvegarde globale | Copie de `data/` + `config/` (arrêt des écritures recommandé) |
| Suppression (purge) | `uninstall(purge_data: true)` ou action dédiée ; **double confirmation** (UX-005, CONFIRM-002) ; l'UI montre la taille des données avant purge |

## 5. Désinstallation et réinstallation (VALIDATED — LC-008)

```mermaid
flowchart TD
    U["uninstall"] --> S["Dossier plugins/<id> supprimé"]
    S --> D{"purge_data ?"}
    D -- "non (défaut)" --> K["data/plugins/<id>/ conservé\nétat UninstalledData"]
    D -- oui --> P["data/plugins/<id>/ supprimé\n(double confirmation)"]
    K --> R{"réinstallation\ndu même id"}
    R -- "oui + confirmation" --> M["Données ré-associées :\nconfig, storage, secrets restaurés"]
    R -- "oui sans confirmation" --> N["Nouvel espace vierge\nanciennes données archivées"]
```

- À la réinstallation du même identifiant avec données existantes, l'utilisateur choisit : **ré-associer** (reprendre config, stockage, secrets et grants suspendues) ou **repartir de zéro** (anciennes données archivées puis purgées après délai).
- Les **grants d'autorisation** suivent la ré-association (12§6).

## 6. Données internes du Core (`data/core/orbit.db`)

Contient : PluginRegistry, CapabilityRegistry, AuthorizationRegistry, AuditLog, historique de santé, **notifications et demandes d'action du NotificationCenter** (UI-EVOL-01, UI-DEC-P07 ; rétention configurable — CUI-1315 : défaut 30 jours pour les informatives, décisions humaines conservées jusqu'à purge explicite), **préférences UI** (LAYOUT-014, décision DEC-J03). Migrées par un mécanisme de migrations versionnées internes. Sauvegardée avec `data/`. Ne contient **jamais** de données applicatives de plugins.

## 7. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| CFG-001 | Configuration validée par schéma ; invalide ⇒ pas de démarrage | MUST | PROPOSED |
| CFG-002 | Changement de config invalide à chaud : ancienne config conservée + notification | MUST | PROPOSED |
| CFG-003 | Secrets hors fichiers de configuration | MUST | VALIDATED (OQ-07, DEC-V25) |
| STOR-001 | Accès stockage limité à l'espace du plugin, échappements refusés + journalisés | MUST | PROPOSED |
| STOR-002 | Accès SQLite mono-processus ; subprocess passe par l'IPC | MUST | PROPOSED |
| STOR-003 | Blobs volumineux stockés hors SQLite (fichiers + référence) | SHOULD | PROPOSED |
| STOR-004 | tmp/ purgeable à tout moment, le plugin ne doit rien y persister d'important | MUST | PROPOSED |
| DATA-001 | Désinstallation conserve les données ; purge = action séparée double-confirmée | MUST | VALIDATED |
