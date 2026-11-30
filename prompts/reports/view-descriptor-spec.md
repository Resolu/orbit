# `orbit.view/1` — Spécification du descriptif déclaratif des vues de plugins

| | |
|---|---|
| **Prompt** | 03-06 (phase 03 — Plugin SDK, conception de contrat) |
| **Statut proposé** | VALIDATED — spécification exploitable par 04-07 sans ambiguïté (validation déléguée à l'orchestrateur) |
| **Prérequis vérifiés** | 03-02 VALIDATED (`ctx.ui.register_view` / `UiBridge` présents dans SDK et Core) · DEC-T10 et DEC-J02 enregistrés dans `prompts/reports/decisions-journal.md` |
| **Décisions appliquées** | DEC-T10, DEC-J01, DEC-J02, DEC-V26, DEC-P10, ARCH-001/002/003, PLUGIN-API-001/002/006, PLUGIN-ISO-001..008, COMP-USE-001/002/006/007, CUI-1501/1504/1505/1508, CUI-207, I18N-001, A11Y-009/010, SEC-006 |
| **Livrables** | Le présent document · propositions ajoutées à `prompts/reports/documentation-corrections.md` (section F) |
| **Documentations de référence** | Aucune modification ; `documentation/` reste source de vérité (DEC-J05) |

## 1. Périmètre et principes

DEC-T10 tranche le rendu des pages de plugins : le plugin **décrit** sa vue, l'UI Host la **rend**. Le descriptif est donc une **donnée transportée par l'API**, jamais du code :

1. **Framework-agnostique** — aucun concept Vue, React ou autre dans le format. Les noms de composants sont ceux du catalogue du design system ; les apparences sont des variantes et des tokens sémantiques, jamais des valeurs CSS. Le Host interprète.
2. **Fermé** — la structure est fermée à tous les niveaux (`additionalProperties: false`). Une propriété, un type de nœud, une variante ou une prop non documentés sont **rejetés** à la validation, pas ignorés silencieusement. Seules les données (`state`, `payloads`) acceptent des clés dynamiques, bornées et typées.
3. **Petit pour la v1** — treize types de nœuds, aucune échappatoire (pas de `html`, `style`, `class`, `onclick`, ni expression évaluée). L'extensibilité passe par de nouvelles versions du format / de nouveaux composants de catalogue, pas par un conteneur « libre ».
4. **Double validation** — côté **Core** à la publication du descriptif, côté **Host** au rendu. Une vue invalide n'atteint jamais le DOM : elle est confinée à sa zone par l'Error Boundary (CUI-1508).
5. **Deux sources distinctes** — `state` est l'instantané faisant foi, servi par GET ; `payloads` contient les résultats d'invocations en cours de vue, corrélés par `invocation_id`. Les événements ne sont que des déclencheurs d'invalidation (§5.5), jamais une source d'état ( technology/07 §4 ).

Le descriptif est le prolongement côté rendu du contrat `orbit.ui` livré en 03-02 : `ctx.ui.register_view` enregistre la **navigation** (CUI-1502), le descriptif décrit le **contenu** de la vue associée. Les deux portent le même `view_id` au format `<plugin-id>.<view-id>` produit par le `UiBridge`.

## 2. Format d'un descriptif

### 2.1 Champs racine

| Champ | Requis | Type | Contrainte | Sémantique |
|---|---|---|---|---|
| `format` | oui | chaîne | `orbit.view/1` (constante) | Identifiant et version majeure du format |
| `view_id` | oui | chaîne | `<plugin-id>.<view-id>`, 192 car. max | Identifiant confirmé par le `UiBridge` (03-02) |
| `revision` | oui | entier | 1 … 2 147 483 647 | Révision du descriptif ; strictement croissante pour un même `view_id` pendant le cycle de vie du plugin |
| `locale` | oui | chaîne | `aa` ou `aa-AA` | Locale du catalogue i18n à utiliser (I18N-001, `en` par défaut) |
| `state` | oui | objet | ≤ 64 clés, JSON borné | Instantané de données servi par le plugin |
| `payloads` | non | objet | ≤ 16 entrées, clés = UUID v4 | Résultats d'invocations indexés par `invocation_id` |
| `root` | oui | nœud | un des 13 types v1 | Racine de l'arbre de rendu |
| `subscriptions` | non | objet | ≤ 3 entrées | Événements Core → nœuds à rafraîchir |
| `actions` | non | objet | ≤ 16 entrées | Actions référencées par les boutons/états |

### 2.2 Règles de fermeture et de taille

- `additionalProperties: false` sur la racine, chaque nœud, chaque sous-objet et chaque variante. Seuls `state` / `payloads` (`dataObject`) et les valeurs JSON qu'ils contiennent (`jsonValue`) dérogent à la règle, pour accepter les clés métier du plugin.
- Les clés de données interdites `__proto__`, `constructor`, `prototype` sont rejetées (aucune mutation de prototype côté Host).
- Profondeur maximale d'un chemin de données : 8 segments ; tableaux : ≤ 200 éléments (au-delà, le Core rejette le descriptif — la virtualisation est alors une affaire de Host, DATA-001).
- Chaînes de données : ≤ 2 048 caractères, aucun caractère de contrôle. Clés i18n : 2 à 6 segments en minuscules.
- Un `nodeId` est unique dans tout l'arbre : le Core vérifie l'unicité à la publication (les `refresh` et `subscriptions.nodes` référencent ces identifiants).
- Versionnage (esprit DEC-P10 / arch. 18) : `format` porte la version **majeure**. Toute modification de l'ensemble fermé (nouveau champ, nouveau type, nouvelle variante, changement de sémantique) exige `orbit.view/2` ; seules des précisions rédactionnelles sans effet sur la validation peuvent corriger v1.

### 2.3 Schéma JSON complet (Draft 2020-12)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://orbit.dev/schemas/orbit.view/1.json",
  "title": "Orbit declarative plugin view descriptor — orbit.view/1",
  "description": "Descriptif de vue déclaratif, framework-agnostique, rendu par l'UI Host (DEC-T10/DEC-J02). Toute la structure est fermée : additionalProperties: false à chaque niveau. Seules les données (state/payloads) acceptent des clés dynamiques, bornées et typées.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "format",
    "view_id",
    "revision",
    "locale",
    "state",
    "root"
  ],
  "properties": {
    "format": {
      "const": "orbit.view/1"
    },
    "view_id": {
      "$ref": "#/$defs/viewId"
    },
    "revision": {
      "type": "integer",
      "minimum": 1,
      "maximum": 2147483647
    },
    "locale": {
      "type": "string",
      "pattern": "^[a-z]{2}(?:-[A-Z]{2})?$",
      "maxLength": 8
    },
    "state": {
      "$ref": "#/$defs/dataObject"
    },
    "payloads": {
      "type": "object",
      "propertyNames": {
        "$ref": "#/$defs/invocationId"
      },
      "additionalProperties": {
        "$ref": "#/$defs/jsonValue"
      },
      "maxProperties": 16
    },
    "root": {
      "$ref": "#/$defs/node"
    },
    "subscriptions": {
      "type": "object",
      "propertyNames": {
        "$ref": "#/$defs/identifier"
      },
      "additionalProperties": {
        "$ref": "#/$defs/subscription"
      },
      "maxProperties": 3
    },
    "actions": {
      "type": "object",
      "propertyNames": {
        "$ref": "#/$defs/identifier"
      },
      "additionalProperties": {
        "$ref": "#/$defs/action"
      },
      "maxProperties": 16
    }
  },
  "$defs": {
    "identifier": {
      "type": "string",
      "pattern": "^[A-Za-z_][A-Za-z0-9_-]{0,63}$",
      "maxLength": 64
    },
    "nodeId": {
      "type": "string",
      "pattern": "^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$",
      "maxLength": 64
    },
    "viewId": {
      "type": "string",
      "pattern": "^[a-z][a-z0-9-]{0,63}\\.[a-z][a-z0-9.-]{0,127}$",
      "maxLength": 192
    },
    "invocationId": {
      "type": "string",
      "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
    },
    "dataPath": {
      "type": "string",
      "pattern": "^[A-Za-z_][A-Za-z0-9_-]*(?:\\.[A-Za-z_][A-Za-z0-9_-]*|\\[(?:0|[1-9][0-9]{0,2})\\]){0,7}$",
      "maxLength": 128
    },
    "i18nKey": {
      "type": "string",
      "pattern": "^[a-z][a-z0-9]*(?:\\.[a-z][a-z0-9-]*){1,5}$",
      "maxLength": 128
    },
    "stateEnum": {
      "enum": [
        "idle",
        "pending",
        "running",
        "paused",
        "completed",
        "failed",
        "cancelled",
        "offline",
        "unknown"
      ]
    },
    "utcTimestamp": {
      "type": "string",
      "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"
    },
    "dataObject": {
      "type": "object",
      "propertyNames": {
        "allOf": [
          {
            "$ref": "#/$defs/identifier"
          },
          {
            "not": {
              "enum": [
                "__proto__",
                "constructor",
                "prototype"
              ]
            }
          }
        ]
      },
      "additionalProperties": {
        "$ref": "#/$defs/jsonValue"
      },
      "maxProperties": 64
    },
    "jsonValue": {
      "anyOf": [
        {
          "type": "null"
        },
        {
          "type": "boolean"
        },
        {
          "type": "integer",
          "minimum": -9007199254740991,
          "maximum": 9007199254740991
        },
        {
          "type": "number",
          "minimum": -1000000000000,
          "maximum": 1000000000000
        },
        {
          "type": "string",
          "maxLength": 2048,
          "pattern": "^[^\\u0000-\\u001F\\u007F]*$"
        },
        {
          "type": "array",
          "maxItems": 200,
          "items": {
            "$ref": "#/$defs/jsonValue"
          }
        },
        {
          "$ref": "#/$defs/dataObject"
        }
      ]
    },
    "binding": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "source",
        "path"
      ],
      "properties": {
        "source": {
          "enum": [
            "state",
            "payload"
          ]
        },
        "path": {
          "$ref": "#/$defs/dataPath"
        },
        "invocation_id": {
          "$ref": "#/$defs/invocationId"
        },
        "fallback_key": {
          "$ref": "#/$defs/i18nKey"
        },
        "format": {
          "enum": [
            "text",
            "number",
            "integer",
            "boolean",
            "state",
            "iso8601"
          ]
        }
      },
      "allOf": [
        {
          "if": {
            "properties": {
              "source": {
                "const": "state"
              }
            },
            "required": [
              "source"
            ]
          },
          "then": {
            "not": {
              "required": [
                "invocation_id"
              ]
            }
          }
        },
        {
          "if": {
            "properties": {
              "source": {
                "const": "payload"
              }
            },
            "required": [
              "source"
            ]
          },
          "then": {
            "required": [
              "invocation_id"
            ]
          }
        }
      ]
    },
    "valueSource": {
      "oneOf": [
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "kind",
            "value"
          ],
          "properties": {
            "kind": {
              "const": "literal"
            },
            "value": {
              "$ref": "#/$defs/jsonValue"
            }
          }
        },
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "kind",
            "binding"
          ],
          "properties": {
            "kind": {
              "const": "binding"
            },
            "binding": {
              "$ref": "#/$defs/binding"
            }
          }
        }
      ]
    },
    "boolSource": {
      "oneOf": [
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "kind",
            "value"
          ],
          "properties": {
            "kind": {
              "const": "literal"
            },
            "value": {
              "type": "boolean"
            }
          }
        },
        {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "kind",
            "binding"
          ],
          "properties": {
            "kind": {
              "const": "binding"
            },
            "binding": {
              "$ref": "#/$defs/binding"
            }
          }
        }
      ]
    },
    "localizedText": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "key"
      ],
      "properties": {
        "key": {
          "$ref": "#/$defs/i18nKey"
        },
        "params": {
          "type": "object",
          "propertyNames": {
            "$ref": "#/$defs/identifier"
          },
          "additionalProperties": {
            "$ref": "#/$defs/valueSource"
          },
          "maxProperties": 8
        }
      }
    },
    "textSource": {
      "oneOf": [
        {
          "$ref": "#/$defs/localizedText"
        },
        {
          "$ref": "#/$defs/binding"
        }
      ]
    },
    "a11y": {
      "type": "object",
      "additionalProperties": false,
      "properties": {
        "name_key": {
          "$ref": "#/$defs/i18nKey"
        },
        "description_key": {
          "$ref": "#/$defs/i18nKey"
        },
        "live": {
          "enum": [
            "off",
            "polite",
            "assertive"
          ]
        }
      }
    },
    "confirm": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "title_key",
        "message_key",
        "confirm_key"
      ],
      "properties": {
        "title_key": {
          "$ref": "#/$defs/i18nKey"
        },
        "message_key": {
          "$ref": "#/$defs/i18nKey"
        },
        "confirm_key": {
          "$ref": "#/$defs/i18nKey"
        },
        "danger": {
          "type": "boolean"
        }
      }
    },
    "actionOutcome": {
      "type": "object",
      "additionalProperties": false,
      "properties": {
        "refresh": {
          "type": "array",
          "minItems": 1,
          "maxItems": 16,
          "uniqueItems": true,
          "items": {
            "$ref": "#/$defs/nodeId"
          }
        },
        "error_key": {
          "$ref": "#/$defs/i18nKey"
        }
      }
    },
    "action": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "kind",
        "invocation_id"
      ],
      "properties": {
        "kind": {
          "enum": [
            "invoke",
            "ui_service",
            "navigate"
          ]
        },
        "invocation_id": {
          "$ref": "#/$defs/invocationId"
        },
        "handler": {
          "$ref": "#/$defs/identifier"
        },
        "service": {
          "enum": [
            "notify.toast",
            "notify.request",
            "dialogs.confirm"
          ]
        },
        "route_ref": {
          "$ref": "#/$defs/viewId"
        },
        "args": {
          "type": "object",
          "propertyNames": {
            "$ref": "#/$defs/identifier"
          },
          "additionalProperties": {
            "$ref": "#/$defs/valueSource"
          },
          "maxProperties": 16
        },
        "confirm": {
          "$ref": "#/$defs/confirm"
        },
        "on": {
          "type": "object",
          "additionalProperties": false,
          "properties": {
            "success": {
              "$ref": "#/$defs/actionOutcome"
            },
            "failure": {
              "$ref": "#/$defs/actionOutcome"
            }
          }
        }
      },
      "allOf": [
        {
          "if": {
            "properties": {
              "kind": {
                "const": "invoke"
              }
            },
            "required": [
              "kind"
            ]
          },
          "then": {
            "required": [
              "handler"
            ],
            "not": {
              "anyOf": [
                {
                  "required": [
                    "service"
                  ]
                },
                {
                  "required": [
                    "route_ref"
                  ]
                }
              ]
            }
          }
        },
        {
          "if": {
            "properties": {
              "kind": {
                "const": "ui_service"
              }
            },
            "required": [
              "kind"
            ]
          },
          "then": {
            "required": [
              "service"
            ],
            "not": {
              "anyOf": [
                {
                  "required": [
                    "handler"
                  ]
                },
                {
                  "required": [
                    "route_ref"
                  ]
                }
              ]
            }
          }
        },
        {
          "if": {
            "properties": {
              "kind": {
                "const": "navigate"
              }
            },
            "required": [
              "kind"
            ]
          },
          "then": {
            "required": [
              "route_ref"
            ],
            "not": {
              "anyOf": [
                {
                  "required": [
                    "handler"
                  ]
                },
                {
                  "required": [
                    "service"
                  ]
                }
              ]
            }
          }
        }
      ]
    },
    "subscription": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "event",
        "nodes"
      ],
      "properties": {
        "event": {
          "type": "string",
          "pattern": "^[a-z][a-z0-9-]*(?:\\.[a-z][a-z0-9-]*){1,5}$",
          "maxLength": 128
        },
        "nodes": {
          "type": "array",
          "minItems": 1,
          "maxItems": 16,
          "uniqueItems": true,
          "items": {
            "$ref": "#/$defs/nodeId"
          }
        }
      },
      "description": "Un événement est un déclencheur d'invalidation ciblée : il ne modifie jamais l'état. Le Host re-fetch le descriptif par GET (source de vérité) puis ne re-rend que `nodes`."
    },
    "nodePanel": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "variant",
        "children"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Panel"
        },
        "variant": {
          "enum": [
            "standard",
            "full-height"
          ]
        },
        "title": {
          "$ref": "#/$defs/localizedText"
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        },
        "children": {
          "type": "array",
          "minItems": 1,
          "maxItems": 32,
          "items": {
            "$ref": "#/$defs/node"
          }
        }
      }
    },
    "nodeText": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "variant",
        "text"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Text"
        },
        "variant": {
          "enum": [
            "body-md",
            "body-sm",
            "caption",
            "label",
            "mono-sm",
            "title-md"
          ]
        },
        "text": {
          "$ref": "#/$defs/textSource"
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        }
      }
    },
    "nodeBadge": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "variant",
        "text"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Badge"
        },
        "variant": {
          "enum": [
            "neutral",
            "state",
            "accent"
          ]
        },
        "text": {
          "$ref": "#/$defs/textSource"
        },
        "state": {
          "$ref": "#/$defs/stateEnum"
        },
        "dot": {
          "type": "boolean"
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        }
      }
    },
    "nodeStatus": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "variant",
        "state",
        "a11y"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Status Indicator"
        },
        "variant": {
          "enum": [
            "dot",
            "dot-label"
          ]
        },
        "state": {
          "$ref": "#/$defs/stateEnum"
        },
        "label": {
          "$ref": "#/$defs/textSource"
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        }
      },
      "allOf": [
        {
          "properties": {
            "a11y": {
              "required": [
                "name_key"
              ]
            }
          },
          "required": [
            "a11y"
          ]
        }
      ]
    },
    "nodeTable": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "variant",
        "columns"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Table"
        },
        "variant": {
          "enum": [
            "contained",
            "full-height"
          ]
        },
        "density": {
          "enum": [
            "compact",
            "default",
            "comfortable"
          ]
        },
        "columns": {
          "type": "array",
          "minItems": 1,
          "maxItems": 8,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "key",
              "label",
              "primary"
            ],
            "properties": {
              "key": {
                "$ref": "#/$defs/identifier"
              },
              "label": {
                "$ref": "#/$defs/localizedText"
              },
              "primary": {
                "type": "boolean"
              },
              "mono": {
                "type": "boolean"
              }
            }
          }
        },
        "rows": {
          "type": "array",
          "maxItems": 50,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "id",
              "cells"
            ],
            "properties": {
              "id": {
                "$ref": "#/$defs/identifier"
              },
              "cells": {
                "type": "object",
                "propertyNames": {
                  "$ref": "#/$defs/identifier"
                },
                "additionalProperties": {
                  "$ref": "#/$defs/valueSource"
                },
                "maxProperties": 8
              }
            }
          }
        },
        "rows_from": {
          "description": "Binding vers un tableau de la source de vérité (state ou payload). Remplace rows ; jamais une expression.",
          "$ref": "#/$defs/binding"
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        }
      },
      "oneOf": [
        {
          "required": [
            "rows"
          ],
          "not": {
            "required": [
              "rows_from"
            ]
          }
        },
        {
          "required": [
            "rows_from"
          ],
          "not": {
            "required": [
              "rows"
            ]
          }
        }
      ]
    },
    "nodeDataList": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "variant"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Data List"
        },
        "variant": {
          "enum": [
            "on-surface"
          ]
        },
        "density": {
          "enum": [
            "compact",
            "default"
          ]
        },
        "items": {
          "type": "array",
          "maxItems": 50,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "id",
              "title"
            ],
            "properties": {
              "id": {
                "$ref": "#/$defs/identifier"
              },
              "title": {
                "$ref": "#/$defs/textSource"
              },
              "meta": {
                "$ref": "#/$defs/textSource"
              },
              "state": {
                "$ref": "#/$defs/stateEnum"
              },
              "action": {
                "$ref": "#/$defs/identifier"
              }
            }
          }
        },
        "items_from": {
          "description": "Binding vers un tableau de la source de vérité (state ou payload). Remplace items ; jamais une expression.",
          "$ref": "#/$defs/binding"
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        }
      },
      "oneOf": [
        {
          "required": [
            "items"
          ],
          "not": {
            "required": [
              "items_from"
            ]
          }
        },
        {
          "required": [
            "items_from"
          ],
          "not": {
            "required": [
              "items"
            ]
          }
        }
      ]
    },
    "nodeKeyValueList": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "variant",
        "rows"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Key Value List"
        },
        "variant": {
          "enum": [
            "two-column",
            "stacked"
          ]
        },
        "rows": {
          "type": "array",
          "minItems": 1,
          "maxItems": 32,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "label",
              "value"
            ],
            "properties": {
              "label": {
                "$ref": "#/$defs/localizedText"
              },
              "value": {
                "$ref": "#/$defs/valueSource"
              },
              "mono": {
                "type": "boolean"
              }
            }
          }
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        }
      }
    },
    "nodeButton": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "variant",
        "label",
        "action",
        "a11y"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Button"
        },
        "variant": {
          "enum": [
            "primary",
            "secondary",
            "tertiary",
            "ghost",
            "danger"
          ]
        },
        "label": {
          "$ref": "#/$defs/localizedText"
        },
        "icon": {
          "$ref": "#/$defs/identifier"
        },
        "action": {
          "$ref": "#/$defs/identifier"
        },
        "disabled": {
          "$ref": "#/$defs/boolSource"
        },
        "loading": {
          "$ref": "#/$defs/boolSource"
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        }
      },
      "allOf": [
        {
          "properties": {
            "a11y": {
              "required": [
                "name_key"
              ]
            }
          },
          "required": [
            "a11y"
          ]
        }
      ]
    },
    "nodeFormLayout": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "variant",
        "fields"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Form Layout"
        },
        "variant": {
          "enum": [
            "one-column",
            "two-column"
          ]
        },
        "fields": {
          "type": "array",
          "minItems": 1,
          "maxItems": 24,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "label",
              "control",
              "value"
            ],
            "properties": {
              "label": {
                "$ref": "#/$defs/localizedText"
              },
              "control": {
                "enum": [
                  "text",
                  "textarea",
                  "select",
                  "checkbox",
                  "toggle"
                ]
              },
              "value": {
                "$ref": "#/$defs/valueSource"
              },
              "help": {
                "$ref": "#/$defs/localizedText"
              },
              "mono": {
                "type": "boolean"
              }
            }
          }
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        }
      }
    },
    "nodeTimeline": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "orientation",
        "items"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Timeline"
        },
        "orientation": {
          "enum": [
            "vertical",
            "horizontal"
          ]
        },
        "items": {
          "type": "array",
          "minItems": 1,
          "maxItems": 12,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "label"
            ],
            "properties": {
              "label": {
                "$ref": "#/$defs/textSource"
              },
              "at": {
                "$ref": "#/$defs/valueSource"
              },
              "state": {
                "$ref": "#/$defs/stateEnum"
              },
              "description": {
                "$ref": "#/$defs/textSource"
              }
            }
          }
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        }
      }
    },
    "nodeEmptyState": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "variant",
        "icon",
        "title",
        "description"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Empty State"
        },
        "variant": {
          "enum": [
            "first-use",
            "no-results",
            "empty"
          ]
        },
        "icon": {
          "$ref": "#/$defs/identifier"
        },
        "title": {
          "$ref": "#/$defs/localizedText"
        },
        "description": {
          "$ref": "#/$defs/localizedText"
        },
        "action": {
          "$ref": "#/$defs/identifier"
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        }
      }
    },
    "nodeErrorState": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "title",
        "description",
        "action",
        "a11y"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Error State"
        },
        "title": {
          "$ref": "#/$defs/localizedText"
        },
        "description": {
          "$ref": "#/$defs/localizedText"
        },
        "cause_key": {
          "$ref": "#/$defs/i18nKey"
        },
        "action": {
          "$ref": "#/$defs/identifier"
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        }
      }
    },
    "nodeSkeleton": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id",
        "type",
        "shape",
        "count",
        "a11y"
      ],
      "properties": {
        "id": {
          "$ref": "#/$defs/nodeId"
        },
        "type": {
          "const": "Skeleton Loader"
        },
        "shape": {
          "enum": [
            "text",
            "circle",
            "row"
          ]
        },
        "count": {
          "type": "integer",
          "minimum": 1,
          "maximum": 8
        },
        "when": {
          "$ref": "#/$defs/boolSource"
        },
        "a11y": {
          "$ref": "#/$defs/a11y"
        }
      }
    },
    "node": {
      "oneOf": [
        {
          "$ref": "#/$defs/nodePanel"
        },
        {
          "$ref": "#/$defs/nodeText"
        },
        {
          "$ref": "#/$defs/nodeBadge"
        },
        {
          "$ref": "#/$defs/nodeStatus"
        },
        {
          "$ref": "#/$defs/nodeTable"
        },
        {
          "$ref": "#/$defs/nodeDataList"
        },
        {
          "$ref": "#/$defs/nodeKeyValueList"
        },
        {
          "$ref": "#/$defs/nodeButton"
        },
        {
          "$ref": "#/$defs/nodeFormLayout"
        },
        {
          "$ref": "#/$defs/nodeTimeline"
        },
        {
          "$ref": "#/$defs/nodeEmptyState"
        },
        {
          "$ref": "#/$defs/nodeErrorState"
        },
        {
          "$ref": "#/$defs/nodeSkeleton"
        }
      ]
    }
  }
}
```

## 3. Sous-ensemble de composants autorisés en v1

Mapping entre le catalogue (`documentation/design-system/components/`) et le champ `type` du descriptif. Les noms sont **exactement** ceux du catalogue, sauf `Text` qui n'est pas un composant mais la fondation typographique (COMP-USE-001 : aucun composant local dupliqué).

| `type` du descriptif | Source catalogue | Variantes admises en v1 | Restrictions et notes |
|---|---|---|---|
| `Panel` | `cards.md` §2 Panel | `standard`, `full-height` | `title` pour `standard` ; pas de side panel ni de redimensionnement en v1 (superposition = API, PLUGIN-ISO-005) |
| `Text` | `foundations/typography.md` | `body-md`, `body-sm`, `caption`, `label`, `mono-sm`, `title-md` | Fondation, pas un composant ; mapping 1:1 vers `type.*` ; `mono-sm` réservé aux données techniques (TYPO-001/002) |
| `Badge` | `data-display.md` §1 | `neutral`, `state`, `accent` | `state` exige `state` ; `dot` active la pastille 6 px |
| `Status Indicator` | `data-display.md` §2 | `dot`, `dot-label` | Les 9 états canoniques (tokens §2.10) ; variante `badge` → `Badge`, glyphe seul reporté |
| `Table` | `tables.md` §1 | `contained`, `full-height` | Densités `compact`/`default`/`comfortable` ; colonnes `primary` (jamais masquées) / secondaires (masquées en compact) ; barre d'outils et tri pilotés par le plugin reportés ; lignes via `rows` **ou** `rows_from` |
| `Data List` | `tables.md` §2 | `on-surface` | Variante `flyout` reportée (superposition) ; éléments via `items` **ou** `items_from` |
| `Key Value List` | `tables.md` §3 | `two-column`, `stacked` | Lignes à clés i18n + `valueSource` ; valeurs longues → `stacked` |
| `Button` | `buttons.md` §1 | `primary`, `secondary`, `tertiary`, `ghost`, `danger` | Une action par bouton ; `a11y.name_key` obligatoire ; `disabled` / `loading` par `boolSource` |
| `Form Layout` | `forms.md` §1 | `one-column`, `two-column` | **Lecture seule** en v1 : `text`, `textarea`, `select`, `checkbox`, `toggle` ; aucune saisie n'est renvoyée au plugin dans v1 |
| `Timeline` | `data-display.md` §9 | `vertical`, `horizontal` | ≤ 12 événements ; un `state` canonique par événement |
| `Empty State` | `data-display.md` §8 | `first-use`, `no-results`, `empty` | Icône du dictionnaire Lucide ; action optionnelle référençant `actions` |
| `Error State` | `feedback.md` §5 | — | Message + cause (`cause_key`) + action de récupération obligatoire ; `a11y.live: assertive` recommandé |
| `Skeleton Loader` | `data-display.md` §7 | `text`, `circle`, `row` | 1 à 8 répétitions ; géométrie `radius.sm` (cohérence avec la proposition C3) |

**Exclus explicitement de v1** (aucun nœud correspondant ; ils sont soit fournis par le chrome du Host, soit reportés) : `Card`, `Metric Card`, `Icon Button`, `Split Button`, `Dropdown Button`, `Button Group`, navigation (Sidebar, Tabs, Menu), `Alert`, `Toast`, `Notification`, `Confirmation Dialog` (obtenu via l'action `dialogs.confirm`), `Tooltip`, `Avatar`, `Progress Bar`, `Progress Ring`, `Activity Feed`, `Log Viewer`, `Code Block`, composants de supervision et composants partagés de niveau 3. Un plugin qui en a besoin doit soit composer les nœuds ci-dessus, soit faire l'objet d'une extension documentée du catalogue.

## 4. Données, bindings et rafraîchissement

### 4.1 Sources

- `state.<clé>` : valeur de l'instantané faisant foi, servi avec le descriptif et rafraîchi par GET. C'est la source par défaut.
- `payload.<invocation_id>.<clé>` : valeur du résultat d'une invocation, stockée par le Host dans `payloads[invocation_id]`. Un binding `source: "payload"` **doit** porter l'`invocation_id` ; un binding `source: "state"` ne doit pas en porter. Les entrées `payloads` sont purgées au changement de `revision` et plafonnées à 16.

### 4.2 Grammaire des chemins

`dataPath = identifiant ( '.' identifiant | '[' index ']' ){0,7}` — par exemple `greeting`, `runs[0].state`, `config.agents[2].label`.

Un chemin est **uniquement** une suite de clés et d'indices entiers. Il n'existe **aucune** grammaire d'expression : `state.x + 1`, `items.filter(...)`, `a?.b`, un template ou un sélecteur CSS sont rejetés par le schéma (Vigilance du prompt 03-06, §12). La résolution est une lecture pure : aucune écriture dans `state`, aucun accès au DOM, aucune évaluation de code.

| Forme | Usage | Exemple |
|---|---|---|
| `binding` | `{source, path, invocation_id?, fallback_key?, format?}` | `{"source":"state","path":"runs","format":"text"}` |
| `valueSource` | `literal` (JSON borné) **ou** `binding` | `{"kind":"literal","value":"failed"}` |
| `boolSource` | `literal: boolean` **ou** `binding` (pour `when`, `disabled`, `loading`) | `{"kind":"binding","binding":{"source":"state","path":"ready"}}` |
| `textSource` | `localizedText` **ou** `binding` | `{"key":"view.main.title"}` |
| `localizedText` | `{key, params?}` ; chaque param est un `valueSource` | `{"key":"view.runs.caption","params":{"count":{"kind":"literal","value":2}}}` |

`format` (optionnel) force l'interprétation d'une valeur pour l'affichage : `text`, `number`, `integer`, `boolean`, `state` (un des 9 états), `iso8601` (UTC `…Z`). Une valeur absente, `null` ou non convertible rend la traduction `fallback_key` si fournie ; sinon une chaîne vide — **jamais** la valeur brute ni un produit de sérialisation de code.

`Table.rows_from` et `Data List.items_from` sont des `binding` vers un **tableau** d'objets (≤ 200 éléments). `rows` et `rows_from` (respectivement `items` et `items_from`) sont mutuellement exclusifs. Le Host mappe les clés de `columns[].key` sur les champs de chaque objet ; le tri et la virtualisation restent au Host.

### 4.3 I18N-001

Toute chaîne destinée à un être humain est une **clé** résolue dans `assets/i18n/<locale>.json` du plugin via `ctx.resources.i18n` (SDK 03-01) : libellés de nœuds, titres, `a11y.name_key` / `description_key`, messages de confirmation, `error_key`, clés de toast. Aucun texte en dur n'est autorisé dans le descriptif, y compris dans les valeurs `literal` (réservées aux données techniques et aux paramètres numériques). Les entrées pluralisées utilisent un paramètre `count` entier, conformément à la signature `I18n.t(key, count=..., **params)`. Une clé manquante est une erreur de rendu confinée à la zone — jamais l'affichage de la clé elle-même.

### 4.4 Rafraîchissement ciblé (CUI-207)

Une `subscription` associe un **événement Core** à une liste de `nodes` :

1. Le Host reçoit l'événement (WebSocket `/api/core/events`) et ne fait **rien d'autre** que d'invalider les nœuds listés.
2. Il re-fetch le descriptif par GET (source de vérité) et réconcilie `state` avec la réponse.
3. Il ne re-rend **que** les nœuds invalidés, sous la racine Shadow DOM de cette vue. Aucun re-render global, aucune animation globale (CUI-207, DASH-008, technology/07 §4).

Le payload de l'événement n'est **jamais** écrit dans `state` et aucun historique d'événements n'est reconstruit côté UI. Le champ `nodes` est obligatoire : un événement sans cible est rejeté. Un maximum de 3 abonnements et 16 nœuds par abonnement borne le coût du mécanisme.

## 5. Actions et invocations

### 5.1 Trois kinds fermés

| `kind` | Champs requis | Effet |
|---|---|---|
| `invoke` | `handler`, `invocation_id` | Appel d'un handler déclaré par le plugin, via le Core (jamais d'appel direct) |
| `ui_service` | `service`, `invocation_id` | Service du Host/`orbit.ui` : `notify.toast`, `notify.request`, `dialogs.confirm` |
| `navigate` | `route_ref`, `invocation_id` | Navigation vers un `view_id` enregistré ; rendu et routage possédés par le Host |

Toute action porte un `invocation_id` **UUID v4** généré par le plugin. C'est la clé de corrélation entre la demande, la réponse, le `payloads[...]` et les journaux. Les trois champs d'effet sont mutuellement exclusifs (`allOf` du schéma) : une action ne peut pas à la fois invoquer un handler, appeler un service et naviguer.

### 5.2 Contrat HTTP proposé (à implémenter en 04-07)

| Route | Verbe | Corps / réponse | Rôle |
|---|---|---|---|
| `/api/plugins/{plugin_id}/ui/views/{view_id}/descriptor` | GET | réponse = descriptif `orbit.view/1` | Source de vérité ; idempotente, sans état caché ( technology/07 §4 ) |
| `/api/plugins/{plugin_id}/ui/invoke` | POST | `{view_id, action, invocation_id, args}` → `{invocation_id, status, payload?}` | Invoque `handler` ou `ui_service` ; le Core contrôle la permission et journalise |
| `/api/plugins/{plugin_id}/ui/views/{view_id}/descriptor` | PUT | descriptif validé | Publication / remplacement par `revision` croissante ; conflit 409 si révision non croissante |

Le Core vérifie à la publication que le `view_id` est enregistré pour ce plugin, que la `revision` est croissante, que le schéma est valide, que les `nodeId` référencés existent et que les `actions` référencées sont déclarées. Le Host revalide le schéma avant tout montage.

### 5.3 Confirmation, résultat, échec

- `confirm` joint à une action déclenche le `dialogs.confirm` du Host **avant** l'invocation (PLUGIN-API-006) : aucun plugin n'implémente sa propre modale. Le bouton `danger` et l'icône sont des métadonnées de la confirmation, pas du HTML.
- `on.success.refresh` et `on.failure.refresh` listent des `nodeId` à rafraîchir (1 à 16, ciblés, jamais `root` par défaut). `on.failure.error_key` affiche un message localisé sans exposer de pile ni de donnée sensible.
- Le `payload` renvoyé par une invocation est stocké dans `payloads[invocation_id]` ; les nœuds rafraîchis peuvent alors le lire par un binding `source: "payload"` avec le même `invocation_id`.
- `notify.request` est référençable dans le format mais reste dépendant de l'avancement UI-EVOL-02 / 09 : si le service n'est pas disponible, le Host échoue **fermé** avec un message localisé et n'invoque rien. Ce point est une décision humaine ouverte (§14).
- `navigate` ne modifie pas `ctx.ui.navigate` (réservé / `CapabilityUnavailable` en 03-02) : la navigation reste une commande Host, sans changement rétrocompatible au SDK 03-02.

## 6. Isolation, sécurité et accessibilité

- **Shadow DOM (DEC-J02, PLUGIN-ISO-001/006)** — chaque vue est montée dans une racine Shadow dédiée au plugin. Le descriptif ne contient aucun sélecteur, aucune feuille de style, aucune classe utilitaire : le Host seul applique les composants et les tokens. Aucune mutation du DOM hors de la racine, aucun listener global issu du descriptif.
- **Variables (PLUGIN-ISO-002/003)** — les `--orbit-*` sont en lecture seule. Le format ne prévoit aucune propriété de style, donc aucun contournement par `!important` ou spécificité. Thème et densité sont hérités du Host (PLUGIN-API-004).
- **Superpositions (PLUGIN-ISO-005)** — une vue ne demande jamais `position: fixed` : toasts, confirmations et panneaux passent par les services `orbit.ui` et héritent de `z.*` (LAYOUT-Z-001). Les variantes de nœud qui impliqueraient une superposition sont exclues de v1 (§3).
- **Contenu = donnée (SEC-006)** — noms de composants et variantes fermés, libellés par clés i18n échappées lors du rendu, `icon` résolu contre le dictionnaire Lucide (`foundations/icons.md` §3 ; une icône inconnue est rejetée). Aucune URL, aucun HTML/Markdown, aucune balise, aucun gestionnaire d'événement, aucune expression ne peut traverser le format. Les noms de clés `state` sont filtrés contre l'empoisonnement de prototype.
- **Error Boundary (CUI-1508)** — un descriptif invalide, une clé i18n manquante, un service indisponible ou une erreur de composant sont confinés à la zone de la vue : écran de remplacement local, le reste de l'application intact. Le nœud `Error State` du descriptif couvre les erreurs métier du plugin ; l'Error Boundary du Host couvre les erreurs de rendu.
- **Accessibilité (A11Y-009/010, COMP-USE-006)** — `a11y.name_key` et `description_key` portent le nom accessible (obligatoires pour `Button` et `Status Indicator`), `a11y.live` (`polite` / `assertive`) marque les zones dynamiques. Le clavier, le focus et la cascade `Escape` sont implémentés par les composants du Host, jamais décrits dans le format.

## 7. Cycle de vie, publication et invalidation

| Phase | Comportement |
|---|---|
| Initialize | `ctx.ui.register_view` enregistre la navigation (CUI-1501) ; le plugin publie son descriptif (`revision` = 1) via le Core, qui valide et associe le `view_id` |
| Consultation | Le Host récupère le descriptif par GET, valide, monte la racine Shadow DOM, résout les clés i18n et abonne les `subscriptions` |
| Mise à jour | Le plugin republie un descriptif avec `revision` croissante ; rafraîchissement ciblé des nœuds concernés (§4.4), jamais de remontage global |
| Pause / reprise | Le descriptif reste publié ; les données `state` sont rafraîchies, les écrans `Skeleton Loader` / `Empty State` / `Error State` sont des nœuds du descriptif |
| Retrait / désactivation | Le `UiBridge` retire la vue, publie `ui.navigation.changed` avec suppression, le Core invalide le descriptif et les abonnements, le Host démonte la racine Shadow : plus de rémanence de style, listener ou DOM orphelin (CUI-504, PLUGIN-ISO-006 test de non-fuite) ; bandeau + redirection proposée si l'utilisateur est dans la page (CUI-1505) |
| Hot-reload (DEC-V26) | Arrêt gracieux → unload → rechargement complet. Le descriptif n'est **pas** patché : la nouvelle instance republie un descriptif complet avec une `revision` réinitialisée à 1 pour son nouveau cycle de vie ; le Host démonte puis remonte la racine |

Écrans de remplacement fournis par le Host indépendamment du descriptif : vue bloquée/erreur de chargement (Error Boundary), plugin désactivé (CUI-1505). Écrans décrits par le plugin : chargement (`Skeleton Loader`), vide (`Empty State`), erreur métier (`Error State`).

## 8. Exemples complets

### 8.1 Page `hello-world` du plugin de démonstration (03-03)

Même `view_id` que celui enregistré par `examples/hello-world/orbit_plugin/plugin.py` (`hello-world.main`), même événement `event.hello-world.started` et mêmes données (`greeting`, `activations`). L'action `refresh` est un handler à ajouter au plugin de démonstration par 03-03 ; les clés i18n `view.main.*` et `state.running` sont à ajouter à `assets/i18n/en.json` par 03-03 — le présent prompt ne modifie ni l'exemple ni ses ressources.

```json
{
  "format": "orbit.view/1",
  "view_id": "hello-world.main",
  "revision": 1,
  "locale": "en",
  "state": {
    "greeting": "Hello from Orbit!",
    "activations": 1,
    "status": "running",
    "ready": true,
    "empty": false,
    "loading": false,
    "error": false
  },
  "subscriptions": {
    "hello-state": {
      "event": "event.hello-world.started",
      "nodes": [
        "details"
      ]
    }
  },
  "actions": {
    "refresh": {
      "kind": "invoke",
      "invocation_id": "9c3f1b2a-4d6e-4a2f-9b41-8f0c2f1e7a55",
      "handler": "refresh",
      "args": {},
      "on": {
        "success": {
          "refresh": [
            "details"
          ]
        },
        "failure": {
          "refresh": [
            "view-error"
          ],
          "error_key": "view.main.error.title"
        }
      }
    }
  },
  "root": {
    "id": "main-panel",
    "type": "Panel",
    "variant": "standard",
    "children": [
      {
        "id": "title",
        "type": "Text",
        "variant": "title-md",
        "text": {
          "key": "view.main.title"
        }
      },
      {
        "id": "status-value",
        "type": "Status Indicator",
        "variant": "dot-label",
        "state": "running",
        "label": {
          "key": "state.running"
        },
        "a11y": {
          "name_key": "view.main.status.label"
        }
      },
      {
        "id": "details",
        "type": "Key Value List",
        "variant": "two-column",
        "when": {
          "kind": "binding",
          "binding": {
            "source": "state",
            "path": "ready"
          }
        },
        "a11y": {
          "live": "polite"
        },
        "rows": [
          {
            "label": {
              "key": "view.main.greeting"
            },
            "value": {
              "kind": "binding",
              "binding": {
                "source": "state",
                "path": "greeting",
                "format": "text"
              }
            }
          },
          {
            "label": {
              "key": "view.main.activations"
            },
            "value": {
              "kind": "binding",
              "binding": {
                "source": "state",
                "path": "activations",
                "format": "integer"
              }
            },
            "mono": true
          }
        ]
      },
      {
        "id": "refresh-button",
        "type": "Button",
        "variant": "secondary",
        "label": {
          "key": "view.main.refresh"
        },
        "icon": "refresh-cw",
        "action": "refresh",
        "a11y": {
          "name_key": "view.main.refresh"
        }
      },
      {
        "id": "view-skeleton",
        "type": "Skeleton Loader",
        "shape": "row",
        "count": 5,
        "when": {
          "kind": "binding",
          "binding": {
            "source": "state",
            "path": "loading"
          }
        },
        "a11y": {
          "live": "polite"
        }
      },
      {
        "id": "view-empty",
        "type": "Empty State",
        "variant": "no-results",
        "icon": "inbox",
        "title": {
          "key": "view.main.empty.title"
        },
        "description": {
          "key": "view.main.empty.description"
        },
        "when": {
          "kind": "binding",
          "binding": {
            "source": "state",
            "path": "empty"
          }
        },
        "a11y": {
          "live": "polite"
        }
      },
      {
        "id": "view-error",
        "type": "Error State",
        "title": {
          "key": "view.main.error.title"
        },
        "description": {
          "key": "view.main.error.description"
        },
        "action": "refresh",
        "when": {
          "kind": "binding",
          "binding": {
            "source": "state",
            "path": "error"
          }
        },
        "a11y": {
          "live": "assertive"
        }
      }
    ]
  }
}
```

### 8.2 Vue de supervision avec table dynamique, confirmation et services

Cet exemple montre `rows_from` (tableau issu de l'état), l'invalidation ciblée par événement, une action `invoke` avec `confirm`, une action `ui_service`, une action `navigate`, et un binding vers le `payload` d'une invocation (non utilisé ici mais rendu possible par `invocation_id`).

```json
{
  "format": "orbit.view/1",
  "view_id": "build-monitor.runs",
  "revision": 4,
  "locale": "fr",
  "state": {
    "runs": [
      {
        "id": "run-1042",
        "state": "completed",
        "duration": 12
      },
      {
        "id": "run-1043",
        "state": "running",
        "duration": 0
      }
    ],
    "paused": false
  },
  "payloads": {},
  "subscriptions": {
    "run-finished": {
      "event": "event.build-monitor.run.finished",
      "nodes": [
        "runs-table",
        "runs-caption"
      ]
    }
  },
  "actions": {
    "rerun": {
      "kind": "invoke",
      "invocation_id": "1f4b9d1e-3a72-4c88-9e10-2b6d5f7a9c03",
      "handler": "rerun_all",
      "args": {
        "scope": {
          "kind": "literal",
          "value": "failed"
        }
      },
      "confirm": {
        "title_key": "view.runs.confirm.title",
        "message_key": "view.runs.confirm.message",
        "confirm_key": "view.runs.confirm.accept",
        "danger": true
      },
      "on": {
        "success": {
          "refresh": [
            "runs-table"
          ]
        },
        "failure": {
          "refresh": [
            "runs-error"
          ],
          "error_key": "view.runs.error.title"
        }
      }
    },
    "ack": {
      "kind": "ui_service",
      "invocation_id": "a2e65b70-9d18-4f31-b0c4-7d8e1f3a5b26",
      "service": "notify.toast",
      "args": {
        "message_key": {
          "kind": "literal",
          "value": "view.runs.toast.queued"
        }
      }
    },
    "open-detail": {
      "kind": "navigate",
      "invocation_id": "c39d8e12-5b40-4a6f-8d21-0e7b4c9f1a58",
      "route_ref": "build-monitor.detail"
    }
  },
  "root": {
    "id": "runs-panel",
    "type": "Panel",
    "variant": "standard",
    "title": {
      "key": "view.runs.title"
    },
    "children": [
      {
        "id": "runs-caption",
        "type": "Text",
        "variant": "body-sm",
        "text": {
          "key": "view.runs.caption",
          "params": {
            "count": {
              "kind": "binding",
              "binding": {
                "source": "state",
                "path": "runs",
                "format": "number"
              }
            }
          }
        }
      },
      {
        "id": "runs-table",
        "type": "Table",
        "variant": "contained",
        "density": "compact",
        "rows_from": {
          "source": "state",
          "path": "runs"
        },
        "columns": [
          {
            "key": "id",
            "label": {
              "key": "view.runs.column.id"
            },
            "primary": true,
            "mono": true
          },
          {
            "key": "state",
            "label": {
              "key": "view.runs.column.state"
            },
            "primary": true
          },
          {
            "key": "duration",
            "label": {
              "key": "view.runs.column.duration"
            },
            "primary": false
          }
        ],
        "a11y": {
          "name_key": "view.runs.table.name"
        }
      },
      {
        "id": "rerun-button",
        "type": "Button",
        "variant": "danger",
        "label": {
          "key": "view.runs.rerun"
        },
        "action": "rerun",
        "disabled": {
          "kind": "binding",
          "binding": {
            "source": "state",
            "path": "paused"
          }
        },
        "a11y": {
          "name_key": "view.runs.rerun"
        }
      },
      {
        "id": "ack-button",
        "type": "Button",
        "variant": "tertiary",
        "label": {
          "key": "view.runs.ack"
        },
        "action": "ack",
        "a11y": {
          "name_key": "view.runs.ack"
        }
      },
      {
        "id": "detail-button",
        "type": "Button",
        "variant": "secondary",
        "label": {
          "key": "view.runs.detail"
        },
        "action": "open-detail",
        "a11y": {
          "name_key": "view.runs.detail"
        }
      },
      {
        "id": "runs-error",
        "type": "Error State",
        "title": {
          "key": "view.runs.error.title"
        },
        "description": {
          "key": "view.runs.error.description"
        },
        "action": "rerun",
        "when": {
          "kind": "literal",
          "value": false
        },
        "a11y": {
          "live": "assertive",
          "name_key": "view.runs.error.title"
        }
      }
    ]
  }
}
```

## 9. Alternatives écartées

| Alternative | Décision | Motivation |
|---|---|---|
| iframe par plugin / micro-frontend web components (DEC-T10) | écartée | Isolation trop forte pour partager tokens, navigation, notifications et clavier ; coût de chargement (TQ-09) |
| Plugin fournissant son propre composant rendu / builder JS impératif (exemple `component-api.md` §3) | écartée | Réintroduit l'exécution de code du plugin dans le Host, contrairement à DEC-T10 et SEC-006 ; remplacée par le descriptif (proposition F2) |
| Templates HTML / CSS injectés | écartée | Contourne COMP-USE-001/002, PLUGIN-ISO-001/002 et ouvre la surface XSS |
| Bindings comme expressions évaluées (`{{ a + b }}`, filtres, méthodes) | écartée | Code déguisé en données ; la vigilance explicite du prompt 03-06 impose des chemins purs |
| Props libres (`additionalProperties: true`) | écartée | Empêche la validation côté Core et rend 04-07 ambigu ; le sous-ensemble fermé est la garantie de compatibilité |
| État déduit de l'historique d'événements (event sourcing UI) | écartée | technology/07 §4 : les GET reconstruisent l'état ; les événements ne font qu'invalider |
| Re-render global à chaque événement | écartée | CUI-207 / DASH-008 : rafraîchissement ciblé obligatoire |
| Schéma ouvert « pour s'adapter aux futures versions » | écartée | L'extensibilité passe par des versions de composants et un nouveau `@major`, pas par une échappatoire |
| Formulaire éditable en v1 | reportée | Nécessite d'abord la validation des entrées, la gestion d'erreurs de champ et le cycle submit/confirm (forms.md) ; `Form Layout` est lecture seule en v1 |

## 10. Impacts sur les prompts en aval (aucun fichier modifié par 03-06)

| Prompt | Impact |
|---|---|
| **03-02** (livré) | Aucune modification de code. `ctx.ui.register_view` reste le producteur du `view_id` ; la publication du descriptif est une **extension** côté Core (endpoint PUT/GET, validation, `ui.view.changed` si retenu par 04-07), rétrocompatible avec `orbit.ui` 1.0.0 |
| **04-07** (rendu Host) | Consomme le schéma comme contrat : validation au rendu, arbre de nœuds fermé, résolution i18n, bindings, Shadow DOM, subscriptions/invalidation ciblée, Error Boundary, services et cycle de vie décrits ici. Les routes HTTP de §5.2 et la correspondance des variantes de §3 sont les points d'implémentation |
| **03-03** (exemple) | Devra publier le descriptif `hello-world.main` de §8.1, ajouter un handler `refresh` et les clés i18n manquantes ; aucune modification apportée ici (périmètre strict 03-06) |

## 11. Propositions documentaires enregistrées

Ajoutées à `prompts/reports/documentation-corrections.md` (section F), **non appliquées** à `documentation/` :

| # | Cible | Proposition | Motivation |
|---|---|---|---|
| F1 | `ui/15-plugin-ui-integration.md` §1/§4 | Compléter la proposition B5 : citer DEC-T10 **et** le livrable `view-descriptor-spec.md` (03-06) comme format du contenu, en précisant que `ui/15` régit l'enregistrement/retrait et que la validation est faite côté Core **et** côté Host | Traçabilité DEC-J01 / 03-06 |
| F2 | `design-system/plugins/component-api.md` §3 | Remplacer l'exemple impératif (builder JS + `dialogs.confirm().then(...)`) par un descriptif `orbit.view/1` équivalent ; préciser que le contrat `orbit.ui` reste réservé à la navigation, aux services (notify/dialogs/search) et aux événements, jamais au rendu | Réconciliation DEC-T10 (AUD-001) |
| F3 | `architecture/07-plugin-sdk.md` §3.10 | Ajouter un renvoi : `ctx.ui` gère la navigation (03-02) ; le contenu des vues est décrit par `orbit.view/1` (03-06), rendu en 04-07 ; aucune méthode de rendu n'est ajoutée au SDK | Cohérence SDK/rendu |
| F4 | `design-system/plugins/isolation.md` §1 et `ui/02-global-layout.md` CUI-207 | Préciser que le descriptif ne transporte aucun CSS/HTML et que les événements déclenchent une invalidation ciblée avec re-fetch par GET, conformément à technology/07 §4 | Alignement SEC-006 / PLUGIN-ISO / CUI-207 |

Ces propositions sont soumises à validation humaine (DEC-J05) ; aucune ligne de `documentation/` n'a été modifiée.

## 12. Vérifications effectuées

- `Draft202012Validator.check_schema` sur le schéma : **OK** (Draft 2020-12 valide).
- Validation des deux exemples complets (§8.1 et §8.2) contre le schéma : **OK**.
- Sept cas négatifs rejetés par le schéma : composant inconnu, props manquantes, chemin de binding contenant une expression, contenu dangereux dans une clé i18n, gestionnaire `onclick` arbitraire, `invocation_id` mal formé, propriété `style` brute.
- Aucun validateur de descriptif n'existe côté Core (03-02 ne livre que le registre de navigation) : aucun test automatisé n'est ajouté par ce prompt documentaire. Les vérifications ci-dessus ont été exécutées localement pendant la rédaction ; leur portée est la conformité du schéma et des exemples, pas l'implémentation du Host (04-07).

## 13. Risques et décisions humaines

1. **Disponibilité de `notify.request`** — référencé dans le format car `component-api.md` §2 le declare VALIDATED, mais UI-EVOL-02 est encore consigné comme question ouverte dans `ui/19` §3. Arbitrage à prendre : service exigé en 04-07 ou retrait du champ de la v1 (ferait basculer le format en `orbit.view/2`).
2. **Rigueur du schéma fermé** — `additionalProperties: false` interdit toute addition SILENCIEUSE : une évolution même optionnelle imposera une nouvelle version majeure du format et un déploiement Core/Host synchronisé. À confirmer comme politique de compatibilité (§2.2).
3. **Sémantique des abonnements** — le choix « événement = invalidation + GET » (conforme à technology/07 §4) est plus strict qu'un patch d'état porté par l'événement ; à valider explicitement car il impose un GET par rafale d'événements (le Host doit le dédupliquer).
4. **Routes HTTP** — les chemins `/api/plugins/{id}/ui/...` de §5.2 sont une proposition de conception, pas une décision VALIDATED : à trancher en 04-07 avec l'API Gateway (DEC-V07).
5. **Périmètre formulaire** — v1 lecture seule ; l'édition (submit, validation de champ, confirmation) reste à spécifier avant d'élargir le catalogue.
6. **Clés i18n de l'exemple** — `view.main.*` et `state.running` doivent être ajoutées au catalogue `en.json` de 03-03 ; sans cela, l'exemple produira une erreur de clé confinée à la zone (comportement attendu, pas un défaut du format).

## 14. Synthèse pour la validation humaine (§10 du prompt)

- **Statut proposé** : VALIDATED — spécification complète et exploitable par 04-07 sans ambiguïté ; aucun blocage.
- **Résumé du format** : descriptif JSON `orbit.view/1` fermé, versionné, framework-agnostique ; racine à 9 champs, arbre de 13 nœuds typés, props sérialisables, bindings par chemins de données uniquement, actions corrélées par `invocation_id`, i18n par clés, a11y par références, Shadow DOM, validation Core + Host.
- **Composants v1 retenus** : Panel, Text, Badge, Status Indicator, Table, Data List, Key Value List, Button, Form Layout (lecture seule), Timeline, Empty State, Error State, Skeleton Loader — mapping exact sur le catalogue, hors liste = rejet.
- **Alternatives écartées** : iframe / micro-frontends, builder JS et HTML/CSS injectés, expressions dans les bindings, schéma ouvert, event sourcing UI, re-render global, formulaire éditable v1.
- **Impacts** : 03-02 inchangé (extension rétrocompatible) ; 04-07 consomme le contrat et les routes proposées ; 03-03 devra publier le descriptif hello-world.
- **Propositions documentaires** : F1..F4 enregistrées dans `documentation-corrections.md`, rien appliqué à `documentation/`.
- **Risques / décisions humaines** : disponibilité de `notify.request`, politique de versionnage strict, sémantique d'invalidation par GET, routes HTTP à confirmer, formulaires en lecture seule, clés i18n de l'exemple à ajouter.
