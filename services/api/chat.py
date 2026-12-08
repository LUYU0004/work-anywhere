"""Cloud-side plain chat (no local project or code execution tools)."""
import json
import os
import re
import threading
import time
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlsplit

CHATS_DIR = Path(os.environ.get("VOICEIDE_CHATS", "/var/lib/voiceide/chats"))
CHAT_SLOTS = threading.BoundedSemaphore(6)
RATE_LOCK = threading.Lock()
STORE_LOCK = threading.Lock()
RATES: dict[str, tuple[int, float]] = {}

MAX_THREADS = 60
MAX_MESSAGES = 100
MAX_CONTEXT_MESSAGES = 30
MAX_TEXT_LEN = 12000

DEFAULT_CHAT_MODEL = "gpt-4.1-mini"
CHAT_MODELS = [
    {"slug": "gpt-4.1-mini", "label": "GPT-4.1 mini", "description": "快速、便宜、日常首选"},
    {"slug": "gpt-4.1", "label": "GPT-4.1", "description": "综合能力强"},
    {"slug": "gpt-5-mini", "label": "GPT-5 mini", "description": "轻量推理"},
    {"slug": "gemini-2.5-flash", "label": "Gemini 2.5 Flash", "description": "极速响应"},
    {"slug": "gemini-2.5-pro", "label": "Gemini 2.5 Pro", "description": "深度分析"},
    {"slug": "deepseek-v4.1-flash", "label": "DeepSeek Flash", "description": "高性价比中文"},
    {"slug": "claude-sonnet-4-6", "label": "Claude Sonnet 4.6", "description": "写作与理解"},
]
VALID_MODEL_SLUGS = {m["slug"] for m in CHAT_MODELS}

SYSTEM_PROMPT = (
    "你是一个高效、准确、友好的通用 AI 助手。请使用与用户相同的语言回答，"
    "保持结构清晰、重点突出，必要时使用简洁的 Markdown 格式。"
)

UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _user_file(user: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", user)[:64] or "user"
    path = CHATS_DIR / f"{safe}.json"
    if path.parent != CHATS_DIR:
        raise ValueError("invalid user path")
    return path


def _load_threads(user: str) -> list[dict]:
    path = _user_file(user)
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        threads = data.get("threads", [])
        return threads if isinstance(threads, list) else []
    except (OSError, ValueError):
        return []


def _save_threads(user: str, threads: list[dict]) -> None:
    CHATS_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = _user_file(user)
    trimmed = sorted(threads, key=lambda t: t.get("updated_at", 0), reverse=True)[:MAX_THREADS]
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps({"threads": trimmed}, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _thread_summary(thread: dict) -> dict:
    return {
        "id": thread["id"],
        "title": thread.get("title") or "新对话",
        "model": thread.get("model") or DEFAULT_CHAT_MODEL,
        "created_at": thread.get("created_at", 0),
        "updated_at": thread.get("updated_at", 0),
        "provider": "chat",
        "message_count": len(thread.get("messages") or []),
    }


def _make_title(text: str) -> str:
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    if len(first) > 40:
        return first[:40] + "…"
    return first or "新对话"


def call_chat_completion(model: str, messages: list[dict]) -> str:
    config = json.loads(
        Path(os.environ.get("VOICEIDE_REWRITE_CONFIG", "/etc/voiceide-rewrite.json")).read_text(encoding="utf-8")
    )
    endpoint = config["endpoint"]
    if urlsplit(endpoint).scheme != "https":
        raise ValueError("invalid endpoint")
    key = Path(config["key_file"]).read_text(encoding="utf-8").strip()
    api_messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for item in messages[-MAX_CONTEXT_MESSAGES:]:
        role = item.get("role")
        content = item.get("text")
        if role in ("user", "assistant") and isinstance(content, str) and content:
            api_messages.append({"role": role, "content": content})
    payload = {
        "model": model if model in VALID_MODEL_SLUGS else DEFAULT_CHAT_MODEL,
        "messages": api_messages,
        "max_tokens": 4096,
    }
    request = urllib.request.Request(
        endpoint,
        json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        {"Content-Type": "application/json", "Authorization": "Bearer " + key},
    )

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    with urllib.request.build_opener(NoRedirect).open(request, timeout=90) as response:
        data = json.loads(response.read(500000))
    choices = data.get("choices") or []
    if not choices:
        raise ValueError("empty choices")
    result = choices[0].get("message", {}).get("content")
    if not isinstance(result, str) or not result.strip():
        raise ValueError("empty content")
    return result.strip()


class ChatMixin:
    def _chat_check_post_guards(self, max_len: int = 40000):
        if self.headers.get("Origin") not in (None, self.allowed_origin):
            self.send_json(403, {"error": "Invalid origin"})
            return None
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            self.send_json(415, {"error": "JSON required"})
            return None
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.headers.get("Transfer-Encoding") or not 1 <= length <= max_len:
                raise ValueError()
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError()
            return body
        except (ValueError, TypeError):
            self.send_json(400, {"error": "请求格式无效"})
            return None

    def _chat_check_rate(self, user: str) -> bool:
        now = time.monotonic()
        with RATE_LOCK:
            for name in list(RATES):
                if RATES[name][1] <= now:
                    del RATES[name]
            count, expiry = RATES.get(user, (0, now + 60))
            if count >= 30:
                self.send_json(429, {"error": "发送过于频繁，请稍后再试。"})
                return False
            RATES[user] = (count + 1, expiry)
        return True

    def chat_get(self, path: str) -> bool:
        if path == "/api/chat/models":
            self.send_json(200, {"default": DEFAULT_CHAT_MODEL, "models": CHAT_MODELS})
            return True
        if path == "/api/chat/threads":
            user = self.workspace()[0]
            with STORE_LOCK:
                threads = _load_threads(user)
            summaries = [_thread_summary(t) for t in sorted(threads, key=lambda x: x.get("updated_at", 0), reverse=True)]
            self.send_json(200, {"threads": summaries})
            return True
        match = re.fullmatch(r"/api/chat/threads/([0-9a-f-]{36})", path)
        if match:
            thread_id = match.group(1)
            if not UUID_RE.fullmatch(thread_id):
                self.send_json(400, {"error": "Invalid thread"})
                return True
            user = self.workspace()[0]
            with STORE_LOCK:
                threads = _load_threads(user)
            thread = next((t for t in threads if t.get("id") == thread_id), None)
            if not thread:
                self.send_json(404, {"error": "会话不存在"})
                return True
            self.send_json(200, {
                "thread": _thread_summary(thread),
                "messages": thread.get("messages") or [],
                "has_more": False,
                "next_cursor": None,
            })
            return True
        return False

    def chat_post(self, path: str) -> bool:
        if path == "/api/chat/threads":
            body = self._chat_check_post_guards()
            if body is None:
                return True
            text = body.get("text")
            model = body.get("model") or DEFAULT_CHAT_MODEL
            if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_LEN:
                self.send_json(400, {"error": "请输入 1 到 12000 字的内容。"})
                return True
            if model not in VALID_MODEL_SLUGS:
                model = DEFAULT_CHAT_MODEL
            user = self.workspace()[0]
            if not self._chat_check_rate(user):
                return True
            if not CHAT_SLOTS.acquire(blocking=False):
                self.send_json(429, {"error": "对话服务正忙，请稍后再试。"})
                return True
            now = int(time.time())
            user_msg = {"role": "user", "text": text.strip(), "timestamp": now}
            try:
                reply = call_chat_completion(model, [user_msg])
            except Exception:
                self.send_json(502, {"error": "暂时无法获取回复，请稍后重试。"})
                return True
            finally:
                CHAT_SLOTS.release()
            reply_ts = int(time.time())
            assistant_msg = {"role": "assistant", "text": reply, "timestamp": reply_ts, "model": model}
            thread = {
                "id": str(uuid.uuid4()),
                "title": _make_title(text.strip()),
                "model": model,
                "created_at": now,
                "updated_at": reply_ts,
                "messages": [user_msg, assistant_msg],
            }
            with STORE_LOCK:
                threads = _load_threads(user)
                threads.insert(0, thread)
                _save_threads(user, threads)
            self.send_json(200, {"thread": _thread_summary(thread), "messages": thread["messages"]})
            return True

        turn_match = re.fullmatch(r"/api/chat/threads/([0-9a-f-]{36})/turns", path)
        if turn_match:
            thread_id = turn_match.group(1)
            body = self._chat_check_post_guards()
            if body is None:
                return True
            text = body.get("text")
            if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_LEN:
                self.send_json(400, {"error": "请输入 1 到 12000 字的内容。"})
                return True
            user = self.workspace()[0]
            with STORE_LOCK:
                threads = _load_threads(user)
                existing = next((t for t in threads if t.get("id") == thread_id), None)
                if not existing:
                    self.send_json(404, {"error": "会话不存在"})
                    return True
                history = list(existing.get("messages") or [])
                model = body.get("model") or existing.get("model") or DEFAULT_CHAT_MODEL
                if model not in VALID_MODEL_SLUGS:
                    model = existing.get("model") or DEFAULT_CHAT_MODEL
            if not self._chat_check_rate(user):
                return True
            if not CHAT_SLOTS.acquire(blocking=False):
                self.send_json(429, {"error": "对话服务正忙，请稍后再试。"})
                return True
            now = int(time.time())
            user_msg = {"role": "user", "text": text.strip(), "timestamp": now}
            try:
                reply = call_chat_completion(model, history + [user_msg])
            except Exception:
                self.send_json(502, {"error": "暂时无法获取回复，请稍后重试。"})
                return True
            finally:
                CHAT_SLOTS.release()
            reply_ts = int(time.time())
            assistant_msg = {"role": "assistant", "text": reply, "timestamp": reply_ts, "model": model}
            with STORE_LOCK:
                threads = _load_threads(user)
                target = next((t for t in threads if t.get("id") == thread_id), None)
                if not target:
                    self.send_json(404, {"error": "会话不存在"})
                    return True
                msgs = list(target.get("messages") or [])
                msgs.extend([user_msg, assistant_msg])
                target["messages"] = msgs[-MAX_MESSAGES:]
                target["model"] = model
                target["updated_at"] = reply_ts
                _save_threads(user, threads)
                summary = _thread_summary(target)
                saved_msgs = target["messages"]
            self.send_json(200, {"thread": summary, "messages": saved_msgs})
            return True

        rename_match = re.fullmatch(r"/api/chat/threads/([0-9a-f-]{36})/rename", path)
        if rename_match:
            thread_id = rename_match.group(1)
            body = self._chat_check_post_guards(max_len=4096)
            if body is None:
                return True
            title = body.get("title", "")
            if not isinstance(title, str) or not title.strip() or len(title) > 200:
                self.send_json(400, {"error": "请输入 1 至 200 字的会话名称"})
                return True
            user = self.workspace()[0]
            with STORE_LOCK:
                threads = _load_threads(user)
                target = next((t for t in threads if t.get("id") == thread_id), None)
                if not target:
                    self.send_json(404, {"error": "会话不存在"})
                    return True
                target["title"] = title.strip()
                target["updated_at"] = int(time.time())
                _save_threads(user, threads)
                summary = _thread_summary(target)
            self.send_json(200, {"thread": summary})
            return True

        delete_match = re.fullmatch(r"/api/chat/threads/([0-9a-f-]{36})/delete", path)
        if delete_match:
            thread_id = delete_match.group(1)
            body = self._chat_check_post_guards(max_len=1024)
            if body is None:
                return True
            user = self.workspace()[0]
            with STORE_LOCK:
                threads = _load_threads(user)
                kept = [t for t in threads if t.get("id") != thread_id]
                if len(kept) == len(threads):
                    self.send_json(404, {"error": "会话不存在"})
                    return True
                _save_threads(user, kept)
            self.send_json(200, {"ok": True})
            return True

        return False
