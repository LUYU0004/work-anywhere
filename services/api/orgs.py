"""Organizations: every workspace account belongs to the default organization (Mataria)."""
import json
import os
from pathlib import Path

DEFAULT_ORG_NAME = "Mataria"
WORKSPACES = Path(os.environ.get("VOICEIDE_WORKSPACES", "/etc/voiceide-workspaces.json"))
ORG_CONFIG = Path(os.environ.get("VOICEIDE_ORG_CONFIG", "/etc/voiceide-org.json"))
DEFAULT_MAX_MEETING_MEMBERS = 8


def _config():
    try:
        data = json.loads(ORG_CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def org_name():
    name = _config().get("name")
    return name.strip() if isinstance(name, str) and name.strip() else DEFAULT_ORG_NAME


def accounts():
    try:
        entries = json.loads(WORKSPACES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return entries if isinstance(entries, dict) else {}


def org_for(user):
    """An existing workspace account belongs to the organization; unknown accounts do not."""
    if not isinstance(user, str) or not user:
        return None
    return org_name() if user in accounts() else None


def members(org=None):
    if org is not None and org != org_name():
        return []
    result = []
    for key, entry in accounts().items():
        if not isinstance(entry, dict):
            continue
        name = entry.get("login_name") if isinstance(entry.get("login_name"), str) and entry.get("login_name") else key
        result.append({"id": key, "name": name})
    return sorted(result, key=lambda member: member["name"])
