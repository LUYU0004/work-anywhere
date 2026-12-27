"""Revocable browser sessions. Only token hashes are stored on disk."""

import hashlib
import os
import re
import secrets
import sqlite3
import threading
import time
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

COOKIE_NAME = "__Host-workanywhere-session"
# A non-secret mode flag prevents a browser's old HTTP Basic cache from signing
# it back in after logout. This flag grants no access by itself.
BROWSER_COOKIE = "__Host-workanywhere-browser=1; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=31536000"
REMEMBER_SECONDS = 30 * 24 * 60 * 60
SESSION_SECONDS = 8 * 60 * 60
TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")


def cookie_token(header):
    try:
        cookies = SimpleCookie()
        cookies.load(header or "")
        value = cookies[COOKIE_NAME].value if COOKIE_NAME in cookies else ""
        return value if TOKEN.fullmatch(value) else None
    except CookieError:
        return None


def session_cookie(token, remember=False):
    value = f"{COOKIE_NAME}={token}; Path=/; Secure; HttpOnly; SameSite=Lax"
    if not token:
        return value + "; Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT"
    if remember:
        value += f"; Max-Age={REMEMBER_SECONDS}"
    return value


class SessionStore:
    CACHE_TTL = 10.0
    CACHE_MAX = 2048

    def __init__(self, path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self._lock = threading.Lock()
        self._initialized = False
        self._cache: dict[str, tuple[str, float, float]] = {}

    def connect(self):
        if not self._initialized or not self.path.exists():
            with self._lock:
                if not self._initialized or not self.path.exists():
                    self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
                    os.close(fd)
                    self.path.chmod(0o600)
                    init_db = sqlite3.connect(str(self.path), timeout=5)
                    try:
                        init_db.execute("PRAGMA journal_mode=WAL")
                        init_db.execute("CREATE TABLE IF NOT EXISTS sessions "
                                        "(token_hash TEXT PRIMARY KEY, username TEXT NOT NULL, expires REAL NOT NULL)")
                        init_db.commit()
                    finally:
                        init_db.close()
                    self._initialized = True
        return sqlite3.connect(str(self.path), timeout=5)

    @staticmethod
    def digest(token):
        return hashlib.sha256(token.encode("ascii")).hexdigest()

    def _cache_put(self, digest: str, username: str, expires: float, mono: float) -> None:
        with self._lock:
            if len(self._cache) >= self.CACHE_MAX:
                expired = [k for k, (_, _, until) in self._cache.items() if until <= mono]
                for k in expired:
                    self._cache.pop(k, None)
                if len(self._cache) >= self.CACHE_MAX:
                    self._cache.clear()
            self._cache[digest] = (username, expires, mono + self.CACHE_TTL)

    def create(self, username, remember):
        token = secrets.token_urlsafe(32)
        now = self.clock()
        expires = now + (REMEMBER_SECONDS if remember else SESSION_SECONDS)
        digest = self.digest(token)
        db = self.connect()
        try:
            with db:
                db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
                db.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                           (digest, username, expires))
        finally:
            db.close()
        self._cache_put(digest, username, expires, time.monotonic())
        return token

    def user(self, token):
        if not token or not TOKEN.fullmatch(token):
            return None
        if not self.path.exists():
            with self._lock:
                self._cache.clear()
            return None
        digest = self.digest(token)
        now = self.clock()
        mono = time.monotonic()
        with self._lock:
            cached = self._cache.get(digest)
            if cached is not None:
                username, expires, until = cached
                if expires <= now:
                    self._cache.pop(digest, None)
                    return None
                if mono < until:
                    return username
                self._cache.pop(digest, None)
        db = self.connect()
        try:
            row = db.execute("SELECT username, expires FROM sessions WHERE token_hash = ? AND expires > ?",
                             (digest, now)).fetchone()
        finally:
            db.close()
        if not row:
            return None
        self._cache_put(digest, row[0], row[1], mono)
        return row[0]

    def revoke(self, token):
        if not token or not TOKEN.fullmatch(token):
            return
        digest = self.digest(token)
        with self._lock:
            self._cache.pop(digest, None)
        if not self.path.exists():
            return
        db = self.connect()
        try:
            with db:
                db.execute("DELETE FROM sessions WHERE token_hash = ?", (digest,))
        finally:
            db.close()
