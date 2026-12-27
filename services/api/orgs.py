"""Organizations and roles.

Accounts are customers. Organization membership is explicit: a workspace
account does not join an organization merely by existing. Backend developer
permissions are a separate role and are never implied by organization
membership.
"""
import json
import os
from pathlib import Path

DEFAULT_ORG_ID = "mataria"
DEFAULT_ORG_NAME = "Mataria"
DEFAULT_MAX_MEETING_MEMBERS = 8
WORKSPACES = Path(os.environ.get("VOICEIDE_WORKSPACES", "/etc/voiceide-workspaces.json"))
ORGS_CONFIG = Path(os.environ.get("VOICEIDE_ORGS", "/etc/voiceide-orgs.json"))
# Legacy single-organization name override, kept for existing deployments.
ORG_CONFIG = Path(os.environ.get("VOICEIDE_ORG_CONFIG", "/etc/voiceide-org.json"))


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _config():
    data = _read(ORGS_CONFIG)
    if not data:
        legacy = _read(ORG_CONFIG)
        name = legacy.get("name")
        name = name.strip() if isinstance(name, str) and name.strip() else DEFAULT_ORG_NAME
        return {
            "organizations": [{"id": DEFAULT_ORG_ID, "name": name, "members": []}],
            "developers": [],
        }
    return data


def _organizations():
    raw = _config().get("organizations")
    entries = []
    if isinstance(raw, dict):
        for key, value in raw.items():
            if isinstance(value, dict):
                entries.append({"id": value.get("id") or key,
                                "name": value.get("name") or key,
                                "members": value.get("members") or []})
            elif isinstance(value, list):
                entries.append({"id": key, "name": key, "members": value})
    elif isinstance(raw, list):
        entries = raw
    result = []
    seen = set()
    for item in entries:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("id")
        if not isinstance(name, str) or not name.strip():
            continue
        name = name.strip()
        if name in seen:
            continue
        seen.add(name)
        raw_members = item.get("members")
        members = [m for m in raw_members if isinstance(m, str) and m] if isinstance(raw_members, list) else []
        result.append({"id": str(item.get("id") or name), "name": name,
                       "members": list(dict.fromkeys(members))})
    return result


def organizations():
    return [dict(org, members=list(org["members"])) for org in _organizations()]


def org_name():
    orgs = _organizations()
    return orgs[0]["name"] if orgs else DEFAULT_ORG_NAME


def accounts():
    return _read(WORKSPACES)


def org_for(user):
    """Return the explicitly assigned organization name, or None for a customer without one."""
    if not isinstance(user, str) or not user:
        return None
    for org in _organizations():
        if user in org["members"]:
            return org["name"]
    return None


def members(org=None):
    if not isinstance(org, str) or not org:
        return []
    target = next((item for item in _organizations() if item["name"] == org), None)
    if target is None:
        return []
    account_map = accounts()
    result = []
    for key in target["members"]:
        entry = account_map.get(key)
        name = (entry.get("login_name") if isinstance(entry, dict) and
                isinstance(entry.get("login_name"), str) and entry.get("login_name") else key)
        result.append({"id": key, "name": name})
    return sorted(result, key=lambda member: member["name"])


def developers():
    raw = _config().get("developers")
    if not isinstance(raw, list):
        raw = _config().get("admins")
    if not isinstance(raw, list):
        return []
    return list(dict.fromkeys(item for item in raw if isinstance(item, str) and item))


def is_developer(user):
    return isinstance(user, str) and user in developers()
