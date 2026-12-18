# PROMPT 01-03 — Bus d'événements interne

| | |
|---|---|
| **Identifiant** | 01-03 |
| **Phase** | 01 — Fondations |
| **Ordre** | 6 / 51 |
| **Prérequis** | 00-03 VALIDATED · 01-02 VALIDATED · décisions de `prompts/reports/decisions-journal.md` disponibles (DEC-P04) |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) tournant sur une boucle asyncio unique (DEC-P02). Les échanges internes — notifications du Core vers les plugins, événements de plugins vers d'autres plugins **via le Core** (ARCH-003 : aucune communication directe entre plugins) — transitent par un bus d'événements. Choix recommandé : pub/sub **en mémoire, typé, hiérarchique, sans broker externe en v1** (DEC-P04, CORE-004), avec une sémantique au-moins-une-fois pour les abonnés sains et best-effort en cas de crash ; l'interface doit rester compatible avec une persistance future (OQ-06).

## 2. Objectif

Implémenter `IEventBus` : pub/sub mémoire typé et hiérarchique, avec événements structurés (`meta` + `data` validée), files par abonné non bloquantes pour les producteurs, ordre total par producteur, et registre borné d'événements pour le diagnostic.

## 3. Prérequis à vérifier

- Les prompts **00-03** et **01-02** sont VALIDATED : le bootstrap, le registre de services interne et l'état de l'application existent.
- `prompts/reports/decisions-journal.md` : **DEC-P04** (bus mémoire) et, le cas échéant, **OQ-06** (persistance des événements — non tranchée acceptable : v1 = mémoire + journal borné, DEC-P04).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/03-core-components.md` — §5 (Event System : besoins, choix DEC-P04, conception du bus : typage, motifs, sections `meta`/`data`, ordre, saturation), §1 (contrat `IEventBus` en pseudo-code), §9 (CORE-004, CORE-005).
- `documentation/architecture/02-global-architecture.md` — §2 (modèle d'exécution asyncio, DEC-P02), §6 (dépendances unidirectionnelles).
- `documentation/architecture/12-permissions-and-authorization.md` — §5 (autorisation par type d'événement : contexte pour la future publication via SDK ; **ne pas implémenter ici**, la publication plugin passe par le SDK en phase 03).
- `documentation/architecture/19-open-questions.md` — OQ-06 (persistance : recommandation v1 = bus mémoire + journal borné).
- `prompts/reports/development-conventions.md` — conventions de tests.

## 5. Tâches à réaliser

1. **Modèle d'événement** : classe `OrbitEvent` avec deux sections —
   - `meta` : identifiant unique d'événement, horodatage ISO 8601 UTC, producteur (identifiant vérifié, fourni par l'éditeur du bus, jamais auto-déclaré par l'appelant) ;
   - `data` : payload validé par le schéma du type d'événement (modèles pydantic pour les types connus du Core).
   Les types d'événements sont déclarés dans un catalogue typé (ex. `plugin.<id>.state.changed`, `core.config.changed`, `tool.invoked`) avec leur schéma de payload.
2. **Interface `IEventBus`** : `publish(event)` et `subscribe(pattern, handler, *, consumer)` retournant une fonction de désabonnement, conformes au contrat de arch. 03 §1. Le paramètre `consumer` (principal) est accepté dès maintenant mais l'autorisation par type (phase 05) n'est pas implémentée : le documenter explicitement comme extension prévue.
3. **Motifs hiérarchiques** : abonnement par motif de type `plugin.<id>.state.changed`, avec wildcards par segment (ex. `plugin.*.state.changed`). Un wildcard ne traverse jamais les frontières de segments (pas de glob `**`).
4. **File par abonné** : chaque abonné a sa propre file bornée ; en saturation, politique **drop-oldest** avec contre-performance journalisée (compteur d'événements écartés) ; **un abonné lent ne bloque jamais un producteur** (CORE-005).
5. **Ordre** : ordre total des événements **par producteur** ; aucune garantie d'ordre entre producteurs différents.
6. **Exécution des handlers** : chaque handler est exécuté avec un garde-fou — une exception d'un abonné est isolée (journalisée, n'affecte ni le producteur ni les autres abonnés, ne remonte pas à `publish`) ; handler sync exécuté via l'executor encadré, handler async sur la boucle.
7. **Registre borné pour diagnostic** : mémoire circulaire bornée (taille configurable, défaut de l'ordre de 1 000 événements) des derniers événements, consultable pour le diagnostic (elle alimentera les diagnostics du PluginManager en 02-06).
8. **Intégration au registre de services** de 01-02 : démarrage/arrêt du bus avec le Core ; à l'arrêt, les files en attente sont journalisées (comptes) puis abandonnées (sémantique best-effort assumée).

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est signalée, jamais appliquée.
- **Modifications imprévues** : toute modification d'un composant de phase précédente (bootstrap 01-02) suit la procédure : expliquer, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- **Git** : état vérifié avant modification ; **aucun commit ni push automatique**.
- CORE-004 (pas de broker externe en v1), CORE-005 (abonné lent non bloquant), CORE-001 (une seule responsabilité), DEC-P04 (bus mémoire, interface compatible avec une persistance future — OQ-06).
- Ne pas implémenter : autorisation par type d'événement (phase 05, publication plugin via SDK en phase 03), persistance/rejeu des événements (OQ-06), livraison garantie.
- Les événements émis par un plugin passeront toujours par le Core (ARCH-003) : l'API du bus n'est jamais exposée directement aux plugins dans ce prompt.

## 7. Fichiers et composants concernés

```text
core/…/events/
├── bus.py          (IEventBus, implémentation mémoire)
├── model.py        (OrbitEvent, meta, data, catalogue de types)
└── patterns.py     (motifs hiérarchiques, matching par segment)
tests/unit/…        (bus, motifs, saturation, isolation)
tests/integration/… (bus démarré via le registre de services)
```

## 8. Tests attendus

Tests unitaires (pytest-asyncio) :

- **Nominal** : publication puis réception par un abonné au motif exact ; désabonnement effectif.
- **Motifs** : `plugin.a.state.changed` reçoit la publication exacte ; `plugin.*.state.changed` reçoit les deux plugins ; un événement hors motif n'est pas délivré ; un wildcard ne matche pas à travers plusieurs segments.
- **Saturation** : un abonné qui ne consomme pas pendant qu'un producteur publie au-delà de la taille de file — le producteur n'est jamais bloqué, les événements les plus anciens sont écartés, la contre-performance est comptabilisée (CORE-005).
- **Abonné en échec** : un handler qui lève une exception n'affecte ni le producteur, ni les autres abonnés ; l'exception est journalisée.
- **Ordre par producteur** : un producteur publie N événements — l'abonné les reçoit dans l'ordre d'émission ; deux producteurs concurrents — aucun ordre global garanti mais pas d'interleaving intra-producteur.
- **meta** : chaque événement porte un id unique, un horodatage UTC et le producteur fourni par le bus (un appelant ne peut pas usurper le champ producteur).
- **Validation de data** : un payload invalide pour le type d'événement est rejeté à la publication.
- **Cas d'échec** : abonnement à un motif malformé → erreur explicite ; publication d'un type non catalogué → erreur explicite (ou mécanisme d'enregistrement de type, selon le design retenu, documenté dans le compte rendu).

## 9. Critères d'acceptation

1. `IEventBus` est implémenté et câblé au registre de services, démarré/arrêté avec le Core.
2. Le pub/sub est typé et hiérarchique ; les événements portent `meta` (id, horodatage, producteur vérifié) et `data` validée.
3. Un abonné lent ne bloque jamais un producteur ; la politique de saturation drop-oldest est testée.
4. L'ordre total par producteur est garanti et testé ; l'absence d'ordre inter-producteurs est documentée.
5. Une exception d'abonné est isolée et journalisée.
6. Le registre de diagnostic borné conserve les derniers événements consultables.
7. Aucune fonctionnalité hors périmètre (autorisation, persistance, publication par plugins) n'est implémentée.
8. Commande unique de vérification verte ; aucune documentation modifiée ; aucun commit ni push.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés/supprimés, composants concernés (EventBus, registre de services), tests exécutés et résultats (y compris cas d'échec : saturation, abonné en échec), critères d'acceptation avec preuve, risques identifiés, décisions nécessitant une intervention humaine (ex. valeurs de bornes par défaut si non fixées par les conventions).

- **VALIDATED** : bus conforme à arch. 03 §5, tests verts y compris cas d'échec.
- **PARTIAL** : travail partiel, restes listés.
- **BLOCKED** : prérequis manquant ou décision DEC-P04 contestée par le commanditaire.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Le bootstrap de 01-02 hors du strict point d'ancrage du bus (procédure « modifications imprévues » sinon).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas confondre bus d'événements et AuditLog : le registre de diagnostic est borné, rotatif, et n'a aucune valeur de preuve (l'audit append-only arrive en phase 05).
- Le champ « producteur vérifié » doit être posé par le bus lui-même, pas par l'appelant : c'est la condition future de l'injection d'identité par les proxys SDK (DEC-P08).
- Un motif wildcard trop permissif (matching multi-segments) casserait les garanties de filtrage : rester au matching par segment.
- La boucle asyncio ne doit jamais être bloquée par le bus : tout point d'attente est asynchrone, les files sont bornées.
- Ne pas oublier le cas de l'abonné qui se désabonne pendant qu'un événement lui est destiné : aucune erreur, livraison abandonnée silencieusement.
