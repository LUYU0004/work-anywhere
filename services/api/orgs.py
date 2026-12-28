"""Organizations and roles.

Accounts are customers. Organization membership is explicit: a workspace
account does not join an organization merely by existing. Backend developer
permissions are a separate role and are never implied by organization
membership.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time

DEFAULT_ORG_ID = "mataria"
DEFAULT_ORG_NAME = "Mataria"
DEFAULT_MAX_MEETING_MEMBERS = 8
INVITE_TTL_SECONDS = 15 * 60
INVITE_MAX_ATTEMPTS = 5
INVITE_FAILURE_WINDOW = 15 * 60
INVITE_MAX_ACTIVE = 10
INVITE_CODE_RE = re.compile(r"^[0-9]{6}$")
WORKSPACES = Path(os.environ.get("VOICEIDE_WORKSPACES", "/etc/voiceide-workspaces.json"))
ORGS_CONFIG = Path(os.environ.get("VOICEIDE_ORGS", "/etc/voiceide-orgs.json"))
# Legacy single-organization name override, kept for existing deployments.
ORG_CONFIG = Path(os.environ.get("VOICEIDE_ORG_CONFIG", "/etc/voiceide-org.json"))
ORG_STATE_DB: Path | None = None
_STATE_LOCK = threading.Lock()


def _state_db_path() -> Path:
    if ORG_STATE_DB is not None:
        return Path(ORG_STATE_DB)
    explicit = os.environ.get("VOICEIDE_ORG_STATE", "").strip()
    if explicit:
        return Path(explicit)
    prefs = os.environ.get("VOICEIDE_PREFERENCES", "/var/lib/voiceide/preferences")
    return Path(prefs) / "orgs-state.sqlite3"


def _connect_state(*, create: bool = False) -> sqlite3.Connection | None:
    path = _state_db_path()
    if not create and not path.is_file():
        return None
    if create:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not path.exists():
            fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
            os.close(fd)
            path.chmod(0o600)
    db = sqlite3.connect(str(path), timeout=5)
    db.execute("PRAGMA journal_mode=WAL")
    if create:
        db.execute(
            "CREATE TABLE IF NOT EXISTS org_members ("
            "org_id TEXT NOT NULL, org_name TEXT NOT NULL, user_id TEXT NOT NULL, "
            "display_name TEXT NOT NULL, joined_at REAL NOT NULL, invited_by TEXT NOT NULL, "
            "PRIMARY KEY (org_id, user_id))"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS org_invites ("
            "code_hash TEXT PRIMARY KEY, org_id TEXT NOT NULL, org_name TEXT NOT NULL, "
            "created_by TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL, "
            "uses INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0, "
            "revoked INTEGER NOT NULL DEFAULT 0)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS org_invite_failures ("
            "user_id TEXT PRIMARY KEY, failures INTEGER NOT NULL, first_at REAL NOT NULL)"
        )
        db.commit()
    return db


def _digest_code(code: str) -> str:
    return hashlib.sha256(code.encode("ascii")).hexdigest()


def _dynamic_members_rows() -> list[tuple[str, str, str, str]]:
    with _STATE_LOCK:
        try:
            db = _connect_state(create=False)
            if db is None:
                return []
            try:
                return db.execute(
                    "SELECT org_id, org_name, user_id, display_name FROM org_members"
                ).fetchall()
            finally:
                db.close()
        except (OSError, sqlite3.Error):
            return []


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
    by_id = {org["id"]: org for org in result}
    by_name = {org["name"]: org for org in result}
    for org_id, org_name_row, user_id, _display in _dynamic_members_rows():
        target = by_id.get(org_id) or by_name.get(org_name_row)
        if target is None:
            target = {"id": org_id, "name": org_name_row, "members": []}
            result.append(target)
            by_id[org_id] = target
            by_name[org_name_row] = target
        if user_id and user_id not in target["members"]:
            target["members"].append(user_id)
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


def _org_record_for(user: str) -> dict | None:
    if not isinstance(user, str) or not user:
        return None
    for org in _organizations():
        if user in org["members"]:
            return org
    return None


def dynamic_member_entry(user: str) -> dict | None:
    """Return a machine-less workspace entry for a Connect user who joined an org via invite."""
    if not isinstance(user, str) or not user.startswith("connect:") or len(user) > 128:
        return None
    with _STATE_LOCK:
        try:
            db = _connect_state(create=False)
            if db is None:
                return None
            try:
                row = db.execute(
                    "SELECT display_name, org_name FROM org_members WHERE user_id = ? LIMIT 1",
                    (user,),
                ).fetchone()
            finally:
                db.close()
        except (OSError, sqlite3.Error):
            return None
    if not row:
        return None
    display_name = row[0] if isinstance(row[0], str) and row[0].strip() else user
    return {"machines": [], "login_name": display_name, "connect_org_member": True}


def members(org=None):
    if not isinstance(org, str) or not org:
        return []
    target = next((item for item in _organizations() if item["name"] == org), None)
    if target is None:
        return []
    account_map = accounts()
    dynamic_names = {user_id: display_name for _oid, _oname, user_id, display_name in _dynamic_members_rows()
                     if display_name}
    result = []
    for key in target["members"]:
        entry = account_map.get(key)
        if isinstance(entry, dict) and isinstance(entry.get("login_name"), str) and entry.get("login_name"):
            name = entry["login_name"]
        elif key in dynamic_names:
            name = dynamic_names[key]
        else:
            name = key
        result.append({"id": key, "name": name})
    return sorted(result, key=lambda member: member["name"])


def create_invite(actor: str, *, ttl_seconds: int = INVITE_TTL_SECONDS) -> dict:
    """Create a short-lived, single-use 6-digit invite code for the actor's organization."""
    org = _org_record_for(actor)
    if org is None:
        raise PermissionError("加入组织后才能生成邀请码")
    now = time.time()
    expires = now + max(60, min(int(ttl_seconds), 3600))
    code = f"{secrets.randbelow(1_000_000):06d}"
    code_hash = _digest_code(code)
    with _STATE_LOCK:
        db = _connect_state(create=True)
        try:
            with db:
                db.execute(
                    "DELETE FROM org_invites WHERE expires_at <= ? OR revoked = 1 OR uses >= 1",
                    (now,),
                )
                active = db.execute(
                    "SELECT code_hash FROM org_invites WHERE org_id = ? AND expires_at > ? "
                    "AND revoked = 0 AND uses = 0 ORDER BY created_at ASC",
                    (org["id"], now),
                ).fetchall()
                while len(active) >= INVITE_MAX_ACTIVE:
                    oldest = active.pop(0)[0]
                    db.execute("UPDATE org_invites SET revoked = 1 WHERE code_hash = ?", (oldest,))
                db.execute(
                    "INSERT OR REPLACE INTO org_invites "
                    "(code_hash, org_id, org_name, created_by, created_at, expires_at, uses, attempts, revoked) "
                    "VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0)",
                    (code_hash, org["id"], org["name"], actor, now, expires),
                )
        finally:
            db.close()
    return {
        "code": code,
        "org": org["name"],
        "org_id": org["id"],
        "expires_at": int(expires),
        "ttl_seconds": int(expires - now),
    }


def active_invite_count(org_name_val: str | None) -> int:
    if not isinstance(org_name_val, str) or not org_name_val:
        return 0
    now = time.time()
    with _STATE_LOCK:
        try:
            db = _connect_state(create=False)
            if db is None:
                return 0
            try:
                row = db.execute(
                    "SELECT COUNT(*) FROM org_invites WHERE org_name = ? AND expires_at > ? "
                    "AND revoked = 0 AND uses = 0 AND attempts < ?",
                    (org_name_val, now, INVITE_MAX_ATTEMPTS),
                ).fetchone()
                return int(row[0]) if row else 0
            finally:
                db.close()
        except (OSError, sqlite3.Error):
            return 0


def revoke_invites(actor: str) -> int:
    """Revoke all active invite codes for the actor's organization."""
    org = _org_record_for(actor)
    if org is None:
        raise PermissionError("加入组织后才能管理邀请码")
    with _STATE_LOCK:
        db = _connect_state(create=False)
        if db is None:
            return 0
        try:
            with db:
                cur = db.execute(
                    "UPDATE org_invites SET revoked = 1 WHERE org_id = ? AND revoked = 0 AND uses = 0",
                    (org["id"],),
                )
                return cur.rowcount
        finally:
            db.close()


def join_with_invite(user_id: str, code: str, *, display_name: str | None = None) -> dict:
    """Verify a 6-digit invite code atomically and add user_id to the organization."""
    if not isinstance(user_id, str) or not 1 <= len(user_id) <= 128 or not user_id.isprintable():
        raise ValueError("无效的用户标识")
    cleaned = code.strip() if isinstance(code, str) else ""
    if not INVITE_CODE_RE.fullmatch(cleaned):
        raise ValueError("请输入 6 位数字邀请码")
    existing = org_for(user_id)
    if existing:
        return {"org": existing, "already_member": True}
    label = (display_name.strip()[:80] if isinstance(display_name, str) and display_name.strip() else user_id)
    now = time.time()
    code_hash = _digest_code(cleaned)
    error = ""
    org_id = ""
    target_org = ""
    already = None
    with _STATE_LOCK:
        db = _connect_state(create=True)
        try:
            with db:
                # Re-check inside the write transaction: two concurrent joins could
                # otherwise pass the unlocked check above and create two memberships.
                member = db.execute(
                    "SELECT org_name FROM org_members WHERE user_id = ? LIMIT 1", (user_id,)
                ).fetchone()
                if member:
                    already = member[0]
                else:
                    failure = db.execute(
                        "SELECT failures, first_at FROM org_invite_failures WHERE user_id = ?",
                        (user_id,),
                    ).fetchone()
                    if (failure and now - failure[1] < INVITE_FAILURE_WINDOW
                            and failure[0] >= INVITE_MAX_ATTEMPTS):
                        error = "尝试次数过多，请稍后再试"
                    else:
                        row = db.execute(
                            "SELECT org_id, org_name, created_by FROM org_invites "
                            "WHERE code_hash = ? AND expires_at > ? AND revoked = 0 AND uses = 0 AND attempts < ?",
                            (code_hash, now, INVITE_MAX_ATTEMPTS),
                        ).fetchone()
                        if not row:
                            # Rate-limit the guessing account only; never revoke other
                            # organizations' active invites for someone else's guesses.
                            if failure and now - failure[1] < INVITE_FAILURE_WINDOW:
                                db.execute(
                                    "UPDATE org_invite_failures SET failures = failures + 1 WHERE user_id = ?",
                                    (user_id,),
                                )
                            else:
                                db.execute(
                                    "INSERT INTO org_invite_failures (user_id, failures, first_at) VALUES (?, 1, ?) "
                                    "ON CONFLICT(user_id) DO UPDATE SET failures = 1, first_at = excluded.first_at",
                                    (user_id, now),
                                )
                            error = "邀请码无效或已过期，请向组织成员重新获取"
                        else:
                            db.execute("DELETE FROM org_invite_failures WHERE user_id = ?", (user_id,))
                            org_id, target_org, created_by = row
                            db.execute(
                                "UPDATE org_invites SET uses = uses + 1, revoked = 1 WHERE code_hash = ?",
                                (code_hash,),
                            )
                            db.execute(
                                "INSERT OR REPLACE INTO org_members "
                                "(org_id, org_name, user_id, display_name, joined_at, invited_by) "
                                "VALUES (?, ?, ?, ?, ?, ?)",
                                (org_id, target_org, user_id, label, now, created_by),
                            )
        finally:
            db.close()
    if already:
        return {"org": already, "already_member": True}
    if error:
        raise ValueError(error)
    return {"org": target_org, "org_id": org_id, "already_member": False}


def developers():
    raw = _config().get("developers")
    if not isinstance(raw, list):
        raw = _config().get("admins")
    if not isinstance(raw, list):
        return []
    return list(dict.fromkeys(item for item in raw if isinstance(item, str) and item))


def is_developer(user):
    return isinstance(user, str) and user in developers()
