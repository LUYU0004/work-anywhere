"""Two-person meetings, explicit consent, isolated invitations and durable dispatch claims."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager, closing
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from meeting_providers import SpeechStream, make_plan
import orgs


def normalize(text):
    return re.sub(r"[\s，。！？,.!?]", "", text)


class MeetingStore:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.streams = {}
        self.seen = {}
        self._ready = False

    @contextmanager
    def db(self, write=True):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock, closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            if not self._ready:
                db.execute("CREATE TABLE IF NOT EXISTS meetings (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
                try:
                    db.execute("PRAGMA journal_mode=WAL")
                except sqlite3.Error:
                    pass
                self._ready = True
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def save(db, room):
        db.execute("INSERT OR REPLACE INTO meetings VALUES (?, ?)",
                   (room["id"], json.dumps(room, ensure_ascii=False)))

    @staticmethod
    def load(db, rid, user=None):
        row = db.execute("SELECT data FROM meetings WHERE id=?", (rid,)).fetchone()
        if not row:
            raise ValueError("会议不存在或已过期")
        room = json.loads(row[0])
        if time.time() > room["expires"] or (user is not None and user not in room["members"]):
            raise ValueError("会议不存在或无权访问")
        return room

    def create(self, user, machine, project, org=None, max_members=None):
        rid, invitation = secrets.token_urlsafe(18), secrets.token_urlsafe(24)
        now = time.time()
        room = dict(id=rid, host=user, machine=machine, project=project, org=org,
                    max_members=max(2, int(max_members or orgs.DEFAULT_MAX_MEETING_MEMBERS)),
                    created=now,
                    invite_hash=hashlib.sha256(invitation.encode()).hexdigest(),
                    expires=now + 4 * 3600, members={user: {"active": False}},
                    signals=[], signal_seq=0, transcript=[], plan=None, revision=0,
                    arm=None, dispatch=None, ended=False)
        with self.db() as db:
            db.execute("DELETE FROM meetings WHERE json_extract(data, '$.expires') < ?", (now - 7 * 86400,))
            count = db.execute("SELECT count(*) FROM meetings WHERE json_extract(data,'$.host')=? AND json_extract(data,'$.expires')>?", (user, now)).fetchone()[0]
            if count >= 5:
                raise ValueError("同时最多保留五个会议，请稍后再试")
            self.save(db, room)
        return {"id": rid, "invite": invitation}

    def join(self, rid, user, invitation, consent, org=None):
        if consent is not True:
            raise ValueError("加入前请同意会议转写")
        with self.db() as db:
            room = self.load(db, rid)
            if room["ended"]:
                raise ValueError("会议已结束")
            if user not in room["members"]:
                limit = room.get("max_members") or orgs.DEFAULT_MAX_MEETING_MEMBERS
                if len(room["members"]) >= limit:
                    raise ValueError("会议已满")
                same_org = bool(org) and org == (room.get("org") or orgs.DEFAULT_ORG_NAME)
                digest = hashlib.sha256(str(invitation).encode()).hexdigest()
                invited = bool(room.get("invite_hash")) and hmac.compare_digest(digest, room["invite_hash"])
                if not same_org and not invited:
                    raise ValueError("邀请无效或仅组织成员可以加入")
                room["members"][user] = {"active": False}
                if not same_org:
                    room["invite_hash"] = ""  # Single guest; invitation cannot be reused by another account.
            room["members"][user] = {"active": True, "seen": time.time()}
            self.seen[(rid, user)] = room["members"][user]["seen"]
            self.save(db, room)

    def transcript(self, rid, user, item, text):
        if not isinstance(text, str) or not text.strip():
            return
        with self.db() as db:
            room = self.load(db, rid, user)
            if len(room["transcript"]) >= 3000:
                raise ValueError("会议记录已达到上限")
            if not any(t["id"] == item for t in room["transcript"]):
                room["transcript"].append({"id": item, "speaker": user, "text": text[:4000], "at": time.time()})
                self.save(db, room)

    def snapshot(self, rid, user, after, transcript_after=None):
        with self.db(write=False) as db:
            room = self.load(db, rid, user)
            now = time.time()
            self.seen[(rid, user)] = now
            for name, member in room["members"].items():
                seen = self.seen.get((rid, name))
                if seen is not None:
                    member["seen"] = seen
            stream = self.streams.get((rid, user))
            transcript = room["transcript"]
            if transcript_after is not None:
                transcript = transcript[max(0, transcript_after):]
            return {"id": rid, "host": room["host"], "self": user,
                    "org": room.get("org") or orgs.DEFAULT_ORG_NAME,
                    "max_members": room.get("max_members") or orgs.DEFAULT_MAX_MEETING_MEMBERS,
                    "members": room["members"], "ended": room["ended"],
                    "signals": [{"seq": s["seq"], "from": s["from"], "payload": s["payload"]}
                                for s in room["signals"]
                                if s["seq"] > after and s["from"] != user
                                and (not s.get("to") or s["to"] == user)],
                    "cursor": room["signal_seq"], "transcript": transcript,
                    "transcript_cursor": len(room["transcript"]),
                    "plan": room["plan"], "revision": room["revision"],
                    "arm": room["arm"], "dispatch": room["dispatch"],
                    "asr_error": stream.error if stream else ""}

    def list_org(self, org):
        now = time.time()
        result = []
        with self.db(write=False) as db:
            rows = db.execute("SELECT data FROM meetings WHERE json_extract(data, '$.expires') > ?", (now,)).fetchall()
        for row in rows:
            room = json.loads(row[0])
            if room.get("ended") or (room.get("org") or orgs.DEFAULT_ORG_NAME) != org:
                continue
            members = room.get("members", {})
            active = sum(1 for uid, m in members.items()
                         if m.get("active") and now - self.seen.get((room["id"], uid), m.get("seen", 0)) < 30)
            result.append({"id": room["id"], "host": room["host"], "org": org,
                           "created": room.get("created", room["expires"] - 4 * 3600),
                           "expires": room["expires"], "member_count": len(members),
                           "active_count": active,
                           "max_members": room.get("max_members") or orgs.DEFAULT_MAX_MEETING_MEMBERS})
        result.sort(key=lambda item: item["created"], reverse=True)
        return result

    def signal(self, rid, user, payload):
        target = payload.get("to", "")
        if target is not None and not isinstance(target, str):
            raise ValueError("无效通话信令")
        if payload.get("type") not in ("offer", "answer", "candidate", "ready") or len(json.dumps(payload)) > 20000:
            raise ValueError("无效通话信令")
        with self.db() as db:
            room = self.load(db, rid, user)
            if room["ended"] or not room["members"][user]["active"]:
                raise ValueError("请先加入会议")
            if target and target not in room["members"]:
                raise ValueError("无效通话信令")
            clean = {k: v for k, v in payload.items() if k != "to"}
            room["signal_seq"] += 1
            room["signals"].append({"seq": room["signal_seq"], "from": user,
                                    "to": target or "", "payload": clean})
            room["signals"] = room["signals"][-200:]
            self.save(db, room)

    def claim(self, rid, user, revision, spoken_id=None, clicked=False):
        with self.db() as db:
            room = self.load(db, rid, user)
            if user != room["host"] or room["ended"]:
                raise ValueError("仅主持人可以执行当前会议方案")
            if room["dispatch"]:
                return room, False
            if not room["plan"] or revision != room["revision"]:
                raise ValueError("方案已变化，请重新查看并确认")
            if not clicked:
                arm = room["arm"]
                match = next((t for t in room["transcript"] if t["id"] == spoken_id), None)
                if not arm or time.time() > arm["expires"] or not match or match["speaker"] != user or match["at"] < arm["at"] or normalize(match["text"]) != normalize(arm["phrase"]):
                    raise ValueError("尚未收到主持人对当前方案的确认口令")
            room["dispatch"] = {"state": "sending", "at": time.time()}
            room["arm"] = None
            self.save(db, room)  # Commit before network I/O: never blindly retry an uncertain send.
            return room, True


_MEETING_CONFIG_CACHE = {"path": None, "sig": None, "data": {}}
_MEETING_CONFIG_LOCK = threading.Lock()


class MeetingMixin:
    meeting_store = MeetingStore(os.environ.get("VOICEIDE_MEETINGS_DB", "/var/lib/voiceide/meetings.sqlite3"))

    def meeting_config(self):
        path = Path(os.environ.get("VOICEIDE_MEETINGS_CONFIG", "/etc/voiceide-meetings.json"))
        try:
            st = path.stat()
            sig = (st.st_mtime_ns, st.st_size)
        except OSError:
            return {}
        key = str(path)
        with _MEETING_CONFIG_LOCK:
            if _MEETING_CONFIG_CACHE["path"] == key and _MEETING_CONFIG_CACHE["sig"] == sig:
                return dict(_MEETING_CONFIG_CACHE["data"])
        try:
            data = json.loads(path.read_text())
            if not isinstance(data, dict):
                data = {}
        except (OSError, ValueError):
            data = {}
        with _MEETING_CONFIG_LOCK:
            _MEETING_CONFIG_CACHE.update(path=key, sig=sig, data=data)
        return dict(data)

    def meeting_max_members(self):
        value = self.meeting_config().get("max_members")
        if type(value) is int:
            return max(2, min(value, 32))
        return orgs.DEFAULT_MAX_MEETING_MEMBERS

    def org_payload(self, user):
        org = orgs.org_for(user)
        people = orgs.members(org)
        names = {member["id"]: member["name"] for member in people}
        meetings = self.meeting_store.list_org(org) if org else []
        for meeting in meetings:
            meeting["host_name"] = names.get(meeting["host"], meeting["host"])
        lookup = getattr(self, "lookup_workspace", None)
        entry = (lookup(user) if callable(lookup) else None) or {}
        return {"org": org, "self": user, "self_name": names.get(user, user),
                "members": people, "meetings": meetings,
                "developer": orgs.is_developer(user),
                "active_invites": orgs.active_invite_count(org) if org else 0,
                "connect_member": bool(entry.get("connect_org_member"))}

    def _org_bridge_authorized(self):
        import hmac
        if getattr(self, "client_address", ("",))[0] not in ("127.0.0.1", "::1"):
            return False
        secret_path = Path(os.environ.get("VOICEIDE_ORG_BRIDGE_SECRET", "/etc/workanywhere-org-bridge.key"))
        try:
            expected = secret_path.read_text(encoding="ascii").strip()
        except OSError:
            return False
        supplied = self.headers.get("X-WorkAnywhere-Org-Secret", "")
        return bool(expected) and hmac.compare_digest(expected, supplied)

    def org_internal_request(self, path, *, post=False):
        if not path.startswith("/api/internal/org/"):
            return False
        if not self._org_bridge_authorized():
            self.send_json(404, {"error": "Not found"})
            return True
        from web_sessions import BROWSER_COOKIE, session_cookie
        if not post and path == "/api/internal/org/status":
            user = parse_qs(urlsplit(self.path).query).get("user", [""])[0]
            if not re.fullmatch(r"connect:[A-Za-z0-9._@-]{1,96}", user):
                self.send_json(400, {"error": "无效的用户标识"})
                return True
            self.send_json(200, {"org": orgs.org_for(user)})
            return True
        if not post or path not in ("/api/internal/org/join", "/api/internal/org/enter", "/api/internal/org/logout"):
            self.send_json(404, {"error": "Not found"})
            return True
        try:
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise ValueError("需要 JSON 请求")
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 4096:
                raise ValueError("请求无效")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("请求无效")
            if path == "/api/internal/org/logout":
                tok = body.get("token", "")
                if isinstance(tok, str) and tok:
                    self.session_store.revoke(tok)
                self.send_json(200, {"ok": True})
                return True
            user_id = body.get("user_id", "")
            if not isinstance(user_id, str) or not re.fullmatch(r"connect:[A-Za-z0-9._@-]{1,96}", user_id):
                raise ValueError("无效的用户标识")
            if path == "/api/internal/org/join":
                display_name = body.get("display_name", "")
                res = orgs.join_with_invite(user_id, body.get("code", ""), display_name=display_name)
                token = self.session_store.create(user_id, True)
                self.send_json(200, {
                    "org": res["org"],
                    "already_member": res["already_member"],
                    "session_cookie": session_cookie(token, True),
                    "browser_cookie": BROWSER_COOKIE,
                })
                return True
            org = orgs.org_for(user_id)
            if not org:
                self.send_json(403, {"error": "你还没有加入组织"})
                return True
            token = self.session_store.create(user_id, True)
            self.send_json(200, {
                "org": org,
                "session_cookie": session_cookie(token, True),
                "browser_cookie": BROWSER_COOKIE,
            })
            return True
        except ValueError as err:
            self.send_json(400, {"error": str(err)})
            return True
        except (OSError, sqlite3.Error):
            self.send_json(503, {"error": "组织服务暂时不可用，请稍后重试"})
            return True

    def meeting_get(self, path, root):
        if path in ("/meetings", "/assets/meetings.js", "/assets/meeting-audio.js",
                    "/org", "/assets/org.js"):
            name = {"/meetings": "meetings.html", "/assets/meetings.js": "meetings.js",
                    "/assets/meeting-audio.js": "meeting-audio.js",
                    "/org": "org.html", "/assets/org.js": "org.js"}[path]
            self.send_file(root / "apps/mobile" / name, "text/html; charset=utf-8" if name.endswith("html") else "text/javascript; charset=utf-8")
            return True
        if not path.startswith("/api/meetings") and path != "/api/org":
            return False
        try:
            user = self.workspace()[0]
            config = self.meeting_config()
            if path == "/api/meetings/config":
                ice = config.get("ice_servers", [])
                self.send_json(200, {"asr": bool(config.get("asr_key_file")),
                    "agent": bool(config.get("agent_key_file") and config.get("agent_endpoint") and config.get("agent_model")),
                    "ice_servers": ice, "relay": any("turn" in str(s.get("urls", "")) for s in ice)})
            elif path == "/api/org":
                self.send_json(200, self.org_payload(user))
            elif path == "/api/meetings":
                org = orgs.org_for(user)
                names = {m["id"]: m["name"] for m in orgs.members(org)}
                meetings = self.meeting_store.list_org(org) if org else []
                for meeting in meetings:
                    meeting["host_name"] = names.get(meeting["host"], meeting["host"])
                self.send_json(200, {"org": org, "meetings": meetings})
            else:
                rid = path.split("/")[-1]
                query = parse_qs(urlsplit(self.path).query)
                after = int(query.get("after", ["0"])[0])
                raw_transcript_after = query.get("transcript_after", [None])[0]
                transcript_after = int(raw_transcript_after) if raw_transcript_after is not None else None
                self.send_json(200, self.meeting_store.snapshot(rid, user, after, transcript_after))
        except (ValueError, TypeError):
            self.send_json(400, {"error": "会议不存在或请求无效"})
        return True

    def meeting_post(self, path, dispatch):
        if not path.startswith("/api/meetings") and path not in ("/api/org/invites", "/api/org/invites/revoke", "/api/org/join"):
            return False
        try:
            if self.headers.get("Origin") != self.allowed_origin:
                raise ValueError("请求来源无效")
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise ValueError("需要 JSON 请求")
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 40000:
                raise ValueError("请求过大")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("请求无效")
            user = self.workspace()[0]
            if path == "/api/org/invites":
                result = orgs.create_invite(user)
                result["active_invites"] = orgs.active_invite_count(result["org"])
                self.send_json(200, result)
                return True
            if path == "/api/org/invites/revoke":
                revoked = orgs.revoke_invites(user)
                self.send_json(200, {"revoked": revoked, "active_invites": 0})
                return True
            if path == "/api/org/join":
                entry = self.lookup_workspace(user) or {}
                label = entry.get("login_name") if isinstance(entry.get("login_name"), str) else user
                result = orgs.join_with_invite(user, body.get("code", ""), display_name=label)
                self.send_json(200, result)
                return True
            store = self.meeting_store
            config = self.meeting_config()
            if path == "/api/meetings":
                project = body.get("project", "")
                if not isinstance(project, str) or not re.fullmatch(r"[0-9a-f-]{36}", project):
                    raise ValueError("请选择执行项目")
                machine, _, error = self.machine_target()
                if error:
                    raise ValueError("所选电脑不可用")
                if machine.get("shared_share"):
                    raise PermissionError("团队共享设备不支持创建会议")
                code, projects = self.bridge_request("/projects")
                if code != 200 or not any(p.get("id") == project for p in projects.get("projects", [])):
                    raise ValueError("项目不可用")
                result = store.create(user, machine["id"], project,
                                      org=orgs.org_for(user), max_members=self.meeting_max_members())
            else:
                match = re.fullmatch(r"/api/meetings/([\w-]{24})/(join|signal|audio|leave|end|plan|arm|execute)", path)
                if not match:
                    raise ValueError("无效会议操作")
                rid, action = match.groups()
                if action == "join":
                    store.join(rid, user, body.get("invite", ""), body.get("consent"),
                               org=orgs.org_for(user))
                    result = {"joined": True}
                else:
                    with store.db() as db:
                        room = store.load(db, rid, user)
                        if room["ended"] and action != "leave":
                            raise ValueError("会议已结束")
                    result = {"ok": True}
                    if action == "signal":
                        store.signal(rid, user, body)
                    elif action == "audio":
                        if not room["members"][user]["active"]:
                            raise ValueError("请先加入会议")
                        audio = base64.b64decode(body.get("audio", ""), validate=True)
                        if not audio or len(audio) > 16000 or len(audio) % 2 or type(body.get("seq")) is not int:
                            raise ValueError("音频格式无效")
                        key = (rid, user)
                        with store.lock:
                            stream = store.streams.get(key)
                            if not stream:
                                stream = SpeechStream(config, lambda item, text: store.transcript(rid, user, item, text))
                                store.streams[key] = stream
                        stream.push(body["seq"], audio)
                    elif action in ("leave", "end"):
                        if action == "end" and user != room["host"]:
                            raise ValueError("只有主持人可以结束会议")
                        with store.db() as db:
                            room = store.load(db, rid, user)
                            people = list(room["members"]) if action == "end" else [user]
                            for person in people:
                                room["members"][person]["active"] = False
                                stream = store.streams.pop((rid, person), None)
                                if stream:
                                    stream.finish()
                            if action == "end":
                                room["ended"] = True
                            room["arm"] = None
                            self.meeting_store.save(db, room)
                    elif action == "plan":
                        if user != room["host"] or room["dispatch"]:
                            raise ValueError("仅主持人在执行前可以生成方案")
                        if not room["transcript"]:
                            raise ValueError("尚无转写记录")
                        if len(json.dumps(room["transcript"]).encode()) > 200000:
                            raise ValueError("会议记录过长，请分段开会")
                        plan = make_plan(config, room["transcript"])
                        with store.db() as db:
                            current = store.load(db, rid, user)
                            if current["dispatch"] or current["ended"] or current["revision"] != room["revision"]:
                                raise ValueError("会议状态已变化，请刷新")
                            current.update(plan=plan, revision=room["revision"] + 1, arm=None)
                            store.save(db, current)
                    elif action == "arm":
                        with store.db() as db:
                            room = store.load(db, rid, user)
                            if user != room["host"] or not room["plan"] or room["dispatch"] or body.get("revision") != room["revision"]:
                                raise ValueError("请先查看当前方案")
                            words = "春夏秋冬山河星月"
                            phrase = "确认执行" + "".join(secrets.choice(words) for _ in range(4))
                            room["arm"] = {"phrase": phrase, "at": time.time(), "expires": time.time() + 60}
                            store.save(db, room)
                    elif action == "execute":
                        room, claimed = store.claim(rid, user, body.get("revision"), body.get("spoken_id"), body.get("confirmed") is True)
                        if claimed:
                            try:
                                code, data = dispatch(room)
                                outcome = {"state": "sent" if 200 <= code < 300 else "uncertain", "result": data if 200 <= code < 300 else None}
                            except Exception:
                                outcome = {"state": "uncertain"}
                            with store.db() as db:
                                room = store.load(db, rid, user)
                                room["dispatch"] = outcome
                                store.save(db, room)
                        result = {"dispatch": room["dispatch"]}
            self.send_json(200, result)
        except (BrokenPipeError, ConnectionError):
            pass  # A closing browser can abort the response after its action was committed.
        except PermissionError as exc:
            self.send_json(403, {"error": str(exc)[:140]})
        except (ValueError, TypeError, KeyError) as exc:
            self.send_json(400, {"error": str(exc)[:140]})
        except Exception:
            self.send_json(503, {"error": "会议服务暂不可用，请检查 API 配置或网络"})
        return True
