"""
PocketBase schema helpers — pure functions, PB v0.40.6 contracts.

Verified against the real 0.40.6 binary:
- POST /api/collections minimal base adds only `id` (no created/updated) -> we auto-append them.
- Field schema is flat (options at top level), relation needs `collectionId`, view needs `viewQuery`
  and derives fields (no field spec on create; PATCH needs the fields array).
- Rule expressions are validated by PB against the schema (e.g. `owner` requires an `owner` field).
- PATCH with `fields` replaces the fields array -> we always send the full merged list.
- DELETE returns 400 when the collection is referenced by a view/relation.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

PB_SCHEMA_VERSION = "0.40.6"

COLLECTION_TYPES = ("base", "auth", "view")
RULE_SLOTS = ("list", "view", "create", "update", "delete")
RULE_FIELDS = {
    "list": "listRule",
    "view": "viewRule",
    "create": "createRule",
    "update": "updateRule",
    "delete": "deleteRule",
}
RULE_FIELD_TO_SLOT = {v: k for k, v in RULE_FIELDS.items()}

NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")
FIELD_NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")

RESERVED_COLLECTION_NAMES = {"media", "posts"}  # reserved for Anita's default collections
SYSTEM_PREFIX = "_"
PROTECTED_FIELDS = {"id", "created", "updated"}  # can never be removed via the builder

# Human-word rule presets -> PocketBase rule expressions.
# `None` = superuser only (null), `""` = public. Extending the vocabulary is one dict entry.
RULE_PRESETS: Dict[str, Dict[str, Any]] = {
    "admin": {
        "label": "Admin only",
        "description": "Only PocketBase superusers (Anita's service account).",
        "expression": None,
    },
    "public": {
        "label": "Public",
        "description": "Anyone — no authentication required.",
        "expression": "",
    },
    "public_create": {
        "label": "Public (form submit)",
        "description": "Anyone — intended for create/update slots such as contact forms.",
        "expression": "",
    },
    "owner": {
        "label": "Owner (logged-in user)",
        "description": "The record belongs to the authenticated PocketBase user.",
        "expression": '@request.auth.id != "" && {ownerField} = @request.auth.id',
        "usesOwnerField": True,
    },
    "custom": {
        "label": "Custom expression…",
        "description": "A raw PocketBase rule expression (validated by PocketBase on save).",
        "expression": None,
        "custom": True,
    },
}

# Field type whitelist (flat PB 0.40 options). Anything else can use {"raw": {...}}.
FIELD_TYPES: Dict[str, Dict[str, Any]] = {
    "text": {"label": "Text", "options": ["required", "presentable", "min", "max", "pattern", "autogeneratePattern"]},
    "number": {"label": "Number", "options": ["required", "presentable", "min", "max", "onlyInt"]},
    "bool": {"label": "Yes / No", "options": ["required", "presentable"]},
    "email": {"label": "Email", "options": ["required", "presentable", "onlyDomains", "exceptDomains"]},
    "url": {"label": "URL", "options": ["required", "presentable"]},
    "date": {"label": "Date", "options": ["required", "presentable", "min", "max"]},
    "select": {"label": "Select", "options": ["required", "presentable", "values", "maxSelect"]},
    "file": {"label": "File", "options": ["required", "presentable", "maxSelect", "maxSize", "mimeTypes"]},
    "relation": {"label": "Relation", "options": ["required", "presentable", "collection", "maxSelect", "minSelect", "cascadeDelete"]},
    "json": {"label": "JSON", "options": ["required", "presentable", "maxSize"]},
    "autodate": {"label": "Auto date", "options": ["onCreate", "onUpdate"]},
}

STANDARD_FIELDS: List[Dict[str, Any]] = [
    {"name": "created", "type": "autodate", "onCreate": True, "onUpdate": False},
    {"name": "updated", "type": "autodate", "onCreate": True, "onUpdate": True},
]


class SchemaError(ValueError):
    """Invalid schema input (mapped to HTTP 400)."""


# ── rules ────────────────────────────────────────────────────────────

def preset_uses_owner(preset: str) -> bool:
    return bool(RULE_PRESETS.get(preset, {}).get("usesOwnerField"))


def translate_rule(value: Any, owner_field: str = "owner") -> Optional[str]:
    """Translate a human rule preset (or {"custom": expr}) into a PB rule expression."""
    if isinstance(value, dict):
        if set(value.keys()) != {"custom"} or not isinstance(value.get("custom"), str):
            raise SchemaError("Custom rule must be {\"custom\": \"<expression>\"}.")
        return value["custom"]

    if not isinstance(value, str) or value not in RULE_PRESETS:
        allowed = ", ".join(sorted(RULE_PRESETS))
        raise SchemaError(f"Unknown rule preset '{value}'. Allowed: {allowed}.")

    meta = RULE_PRESETS[value]
    if meta.get("custom"):
        raise SchemaError("The 'custom' rule needs {\"custom\": \"<expression>\"}.")
    expr = meta.get("expression")
    if meta.get("usesOwnerField"):
        return expr.format(ownerField=owner_field or "owner")
    return expr


def rule_uses_owner(value: Any) -> bool:
    return isinstance(value, str) and preset_uses_owner(value)


def resolve_rules(rules: Dict[str, Any], owner_field: str = "owner") -> Dict[str, Optional[str]]:
    """Map {slot: preset-or-custom} -> {PB rule field: expression}. Unknown slots raise."""
    if not isinstance(rules, dict):
        raise SchemaError("`rules` must be an object keyed by list/view/create/update/delete.")
    out: Dict[str, Optional[str]] = {}
    for slot, value in rules.items():
        if slot not in RULE_FIELDS:
            raise SchemaError(f"Unknown rule slot '{slot}'. Allowed: {', '.join(RULE_SLOTS)}.")
        out[RULE_FIELDS[slot]] = translate_rule(value, owner_field)
    return out


def infer_rule_preset(rule_value: Optional[str], slot: str, owner_field: str = "owner") -> Dict[str, Any]:
    """Reverse-map an existing PB rule expression back to a preset (for UI editing)."""
    if rule_value is None:
        return {"preset": "admin"}
    if rule_value == "":
        return {"preset": "public_create" if slot in ("create", "update") else "public"}
    owner_expr = RULE_PRESETS["owner"]["expression"].format(ownerField=owner_field or "owner")
    if rule_value == owner_expr:
        return {"preset": "owner"}
    # try owner expression with the default field in case ownerField differs
    if rule_value == RULE_PRESETS["owner"]["expression"].format(ownerField="owner"):
        return {"preset": "owner"}
    return {"preset": "custom", "custom": rule_value}


# ── names & payload validation ───────────────────────────────────────

def validate_collection_name(name: Any, *, allow_reserved: bool = False) -> str:
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise SchemaError("Collection name must contain only letters, digits and underscores.")
    if name.startswith(SYSTEM_PREFIX):
        raise SchemaError("Collection names cannot start with an underscore (reserved for PocketBase system collections).")
    if not allow_reserved and name in RESERVED_COLLECTION_NAMES:
        raise SchemaError(f"Collection name '{name}' is reserved by Anita.")
    return name


def validate_field_name(name: Any) -> str:
    if not isinstance(name, str) or not FIELD_NAME_RE.match(name):
        raise SchemaError("Field names must contain only letters, digits and underscores.")
    return name


def _collection_id_index(live_collections: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    index: Dict[str, str] = {}
    for c in live_collections or []:
        if c.get("name") and c.get("id"):
            index[c["name"]] = c["id"]
    return index


def normalize_field(field: Dict[str, Any], live_collections: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Validate + flatten one field spec into a PB 0.40 field payload."""
    if not isinstance(field, dict):
        raise SchemaError("Each field must be an object.")
    name = validate_field_name(field.get("name"))

    # Escape hatch: raw PB field object.
    if isinstance(field.get("raw"), dict):
        payload = dict(field["raw"])
        payload["name"] = name
        return payload

    ftype = field.get("type")
    if ftype not in FIELD_TYPES:
        raise SchemaError(f"Field '{name}' has unsupported type '{ftype}'. Allowed: {', '.join(sorted(FIELD_TYPES))}.")

    payload: Dict[str, Any] = {"name": name, "type": ftype}
    allowed = set(FIELD_TYPES[ftype]["options"])

    for key, value in field.items():
        if key in ("name", "type", "raw", "collection") or value is None:
            continue
        if key not in allowed:
            raise SchemaError(f"Option '{key}' is not valid for a {ftype} field ('{name}').")
        payload[key] = value

    if ftype == "relation":
        target = field.get("collection") or field.get("collectionId")
        if not target:
            raise SchemaError(f"Relation field '{name}' needs a target collection.")
        ids = _collection_id_index(live_collections)
        if target in ids:
            payload["collectionId"] = ids[target]
        elif target in ids.values() or isinstance(target, str) and target.startswith("pbc_"):
            payload["collectionId"] = target
        else:
            raise SchemaError(f"Relation field '{name}' targets unknown collection '{target}'.")

    if ftype == "select":
        values = payload.get("values")
        if not isinstance(values, list) or not values or not all(isinstance(v, str) for v in values):
            raise SchemaError(f"Select field '{name}' needs a non-empty 'values' list of strings.")

    return payload


def ensure_standard_fields(fields: List[Dict[str, Any]], collection_type: str = "base") -> List[Dict[str, Any]]:
    """Append created/updated autodate fields for base/auth collections when missing.

    PocketBase's dashboard template adds these by default, the API does not (verified 0.40.6).
    Views derive their fields from the SQL query — nothing is added there.
    """
    out = [dict(f) for f in fields]
    if collection_type == "view":
        return out
    names = {f.get("name") for f in out}
    for std in STANDARD_FIELDS:
        if std["name"] not in names:
            out.append(dict(std))
    return out


def _clean_indexes(value: Any) -> List[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise SchemaError("`indexes` must be a list of SQL strings.")
    return [v.strip() for v in value if v.strip()]


def _rule_owner_checks(rules: Dict[str, Any], owner_field: str, field_names: Iterable[str]) -> None:
    names = set(field_names)
    for slot, value in rules.items():
        if slot not in RULE_FIELDS:
            continue
        if rule_uses_owner(value) and owner_field not in names:
            raise SchemaError(
                f"Rule '{slot}' uses the owner field '{owner_field}', but the collection has no field with that name. "
                f"Add a text field '{owner_field}' first."
            )


def build_create_payload(data: Dict[str, Any], live_collections: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Build the POST /api/collections payload from a builder/preset spec."""
    if not isinstance(data, dict):
        raise SchemaError("Body must be a JSON object.")

    name = validate_collection_name(data.get("name"))
    ctype = data.get("type") or "base"
    if ctype not in COLLECTION_TYPES:
        raise SchemaError(f"Unsupported collection type '{ctype}'. Allowed: {', '.join(COLLECTION_TYPES)}.")

    owner_field = (data.get("ownerField") or "owner").strip() or "owner"
    rules = data.get("rules") or {}
    payload: Dict[str, Any] = {"name": name, "type": ctype}

    if ctype == "view":
        query = data.get("viewQuery")
        if not isinstance(query, str) or not query.strip():
            raise SchemaError("View collections need a non-empty 'viewQuery'.")
        payload["viewQuery"] = query.strip()
        _rule_owner_checks(rules, owner_field, [])
    else:
        raw_fields = data.get("fields")
        if raw_fields is None:
            raw_fields = []
        if not isinstance(raw_fields, list):
            raise SchemaError("`fields` must be a list.")

        normalized: List[Dict[str, Any]] = []
        for f in raw_fields:
            if not isinstance(f, dict):
                raise SchemaError("Each field must be an object.")
            if f.get("name") == "id":
                continue  # PB owns the primary key field
            normalized.append(normalize_field(f, live_collections))
        normalized = ensure_standard_fields(normalized, ctype)

        names = [f["name"] for f in normalized]
        if len(names) != len(set(names)):
            raise SchemaError("Duplicate field names are not allowed.")
        _rule_owner_checks(rules, owner_field, names)
        payload["fields"] = normalized

    payload.update(resolve_rules(rules, owner_field))
    indexes = _clean_indexes(data.get("indexes"))
    if indexes:
        payload["indexes"] = indexes
    return payload


def build_update_payload(
    data: Dict[str, Any],
    existing: Dict[str, Any],
    live_collections: Iterable[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build a PATCH /api/collections/{id} payload from a builder/preset edit.

    Rules:
    - PocketBase replaces the fields array on PATCH -> always send the full merged list.
    - Fields are merged by name over the live collection: field ids and external/unknown
      field definitions are preserved verbatim.
    - Fields are never removed unless explicitly named in `removeFields`
      (and id/created/updated/system fields are protected from removal).
    """
    if not isinstance(data, dict):
        raise SchemaError("Body must be a JSON object.")

    ctype = existing.get("type") or "base"
    owner_field = (data.get("ownerField") or "owner").strip() or "owner"
    existing_fields = [dict(f) for f in (existing.get("fields") or [])]

    payload: Dict[str, Any] = {}
    rules = data.get("rules") or {}

    if ctype == "view":
        if "viewQuery" in data:
            query = data.get("viewQuery")
            if not isinstance(query, str) or not query.strip():
                raise SchemaError("View collections need a non-empty 'viewQuery'.")
            payload["viewQuery"] = query.strip()
            payload["fields"] = existing_fields  # PB requires the fields array on PATCH
        if rules:
            _rule_owner_checks(rules, owner_field, [f.get("name") for f in existing_fields])
        if rules:
            payload.update(resolve_rules(rules, owner_field))
        return payload

    # ── base / auth: merge fields by name ──
    incoming = data.get("fields")
    remove_names = data.get("removeFields") or []
    if not isinstance(remove_names, list) or not all(isinstance(n, str) for n in remove_names):
        raise SchemaError("`removeFields` must be a list of field names.")
    for n in remove_names:
        if n in PROTECTED_FIELDS:
            raise SchemaError(f"Field '{n}' is system-managed and cannot be removed.")

    if incoming is not None or remove_names:
        if incoming is None:
            incoming = []
        if not isinstance(incoming, list):
            raise SchemaError("`fields` must be a list.")

        merged: List[Dict[str, Any]] = [dict(f) for f in existing_fields]
        by_name = {f.get("name"): f for f in merged}

        for spec in incoming:
            if not isinstance(spec, dict):
                raise SchemaError("Each field must be an object.")
            fname = spec.get("name")
            if fname == "id":
                continue
            if not isinstance(fname, str) or not FIELD_NAME_RE.match(fname):
                raise SchemaError(f"Invalid field name '{fname}'.")
            if fname in PROTECTED_FIELDS:
                # don't let the builder rewrite created/updated/id definitions
                continue

            if fname in by_name:
                current = by_name[fname]
                new_spec = normalize_field(spec, live_collections)
                if new_spec.get("type") != current.get("type"):
                    raise SchemaError(
                        f"Cannot change the type of existing field '{fname}' "
                        f"({current.get('type')} -> {new_spec.get('type')}). Remove it and add a new field instead."
                    )
                updated = dict(current)
                updated.update(new_spec)
                # keep id and unknown existing keys; incoming options replace matching ones
                idx = merged.index(current)
                merged[idx] = updated
                by_name[fname] = updated
            else:
                new_field = normalize_field(spec, live_collections)
                merged.append(new_field)
                by_name[fname] = new_field

        for n in remove_names:
            if n in by_name:
                current = by_name.pop(n)
                merged.remove(current)

        merged = ensure_standard_fields(merged, ctype)
        if any(f.get("name") == "id" for f in merged) is False:
            # PB rejects a fields array without its primary key field
            raise SchemaError("Primary key field 'id' is missing from the live collection definition.")

        _rule_owner_checks(rules, owner_field, [f.get("name") for f in merged])
        payload["fields"] = merged

    elif rules:
        _rule_owner_checks(rules, owner_field, [f.get("name") for f in existing_fields])

    if rules:
        payload.update(resolve_rules(rules, owner_field))

    # indexes are additive: only send the ones the live collection doesn't have yet
    if "indexes" in data and data.get("indexes") is not None:
        want = _clean_indexes(data.get("indexes"))
        have = {" ".join(str(i).split()) for i in (existing.get("indexes") or [])}
        new_idx = [i for i in want if " ".join(i.split()) not in have]
        if new_idx:
            payload["indexes"] = list(existing.get("indexes") or []) + new_idx

    if "rules" in data and not payload.keys() - {"indexes"}:
        # only indexes changed (or nothing changed) — payload might still be valid
        pass

    return payload


def schema_meta() -> Dict[str, Any]:
    """Metadata for the builder UI — generated from the single source of truth above."""
    return {
        "pbVersion": PB_SCHEMA_VERSION,
        "collectionTypes": list(COLLECTION_TYPES),
        "ruleSlots": [{"slot": s, "field": RULE_FIELDS[s]} for s in RULE_SLOTS],
        "rulePresets": {
            name: {
                "label": meta["label"],
                "description": meta["description"],
                "expression": meta.get("expression"),
                "custom": bool(meta.get("custom")),
                "usesOwnerField": bool(meta.get("usesOwnerField")),
            }
            for name, meta in RULE_PRESETS.items()
        },
        "fieldTypes": {
            name: {"label": meta["label"], "options": list(meta["options"])}
            for name, meta in FIELD_TYPES.items()
        },
        "standardFields": ["created", "updated"],
        "protectedFields": sorted(PROTECTED_FIELDS),
    }
