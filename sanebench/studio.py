"""Client für die lokale Unsloth-Studio-API.

Vorhandene Endpunkte (Auszug, verifiziert gegen Studio 2026.12.3):
  POST /api/auth/desktop-login      Login per Desktop-Secret -> Bearer-Token
  GET  /api/inference/status        aktives Modell, Offload-, Speicher-Infos
  GET  /api/inference/load-progress {phase: downloading|loading|ready}
  POST /api/inference/load          Modell mit Parametern laden
  POST /api/inference/unload        aktives Modell entladen
  GET  /v1/models                   geladene Modelle (OpenAI-kompatibel)
  POST /v1/chat/completions         Chat, optional stream=True
  GET  /api/system/hardware         CPU/GPU/RAM-Snapshot
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Iterable

import requests

from . import config
from .config import SECRET_FILE, TOKEN_FILE


class StudioError(RuntimeError):
    pass


@dataclass
class ChatResult:
    text: str = ""
    reasoning: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    finish_reason: str | None = None
    usage: dict = field(default_factory=dict)
    latency_s: float = 0.0
    ttft_s: float | None = None
    model: str = ""
    raw: dict | None = None
    aborted: str | None = None

    @property
    def completion_tokens(self) -> int:
        return int(self.usage.get("completion_tokens") or 0)

    @property
    def prompt_tokens(self) -> int:
        return int(self.usage.get("prompt_tokens") or 0)

    @property
    def tok_per_s(self) -> float:
        if not self.completion_tokens or not self.latency_s:
            return 0.0
        # Generierungszeit ohne Prefill, wenn TTFT bekannt
        gen = max(self.latency_s - (self.ttft_s or 0.0), 0.001)
        return self.completion_tokens / gen

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "reasoning": self.reasoning,
            "tool_calls": self.tool_calls,
            "finish_reason": self.finish_reason,
            "usage": self.usage,
            "latency_s": round(self.latency_s, 3),
            "ttft_s": None if self.ttft_s is None else round(self.ttft_s, 3),
            "tok_per_s": round(self.tok_per_s, 2),
            "model": self.model,
            "aborted": self.aborted,
        }


def _looks_repetitive(text: str, block: int = 80, repeats: int = 3) -> bool:
    """Erkennt Endlosschleifen: derselbe Block wiederholt sich mehrfach."""
    if len(text) < block * repeats * 2:
        return False
    tail = text[-block * repeats * 2:]
    return tail.count(tail[-block:]) >= repeats


class Studio:
    def __init__(self, base: str | None = None, timeout: int = 900):
        # Basis-URL zur Laufzeit lesen, damit --base-url/ENV greifen.
        self.base = (base or config.STUDIO_URL).rstrip("/")
        self.timeout = timeout
        self._token: str | None = None
        self.session = requests.Session()

    # ---------------------------------------------------------------- Auth
    def _login(self) -> str:
        if not SECRET_FILE.exists():
            raise StudioError(f"Desktop-Secret fehlt: {SECRET_FILE}")
        secret = SECRET_FILE.read_text(encoding="utf-8").strip()
        r = self.session.post(f"{self.base}/api/auth/desktop-login",
                              json={"secret": secret}, timeout=20)
        if r.status_code != 200:
            raise StudioError(f"Login fehlgeschlagen: HTTP {r.status_code}")
        token = r.json()["access_token"]
        try:
            TOKEN_FILE.write_text(token, encoding="ascii")
        except OSError:
            pass
        self._token = token
        return token

    def _headers(self) -> dict:
        token = self._token
        if not token and TOKEN_FILE.exists():
            token = TOKEN_FILE.read_text(encoding="ascii").strip() or None
        if not token:
            token = self._login()
        self._token = token
        return {"Authorization": f"Bearer {token}"}

    def request(self, method: str, path: str, *, retry_auth: bool = True, **kw) -> requests.Response:
        url = f"{self.base}{path}"
        kw.setdefault("timeout", self.timeout)
        r = self.session.request(method, url, headers=self._headers(), **kw)
        if r.status_code == 401 and retry_auth:
            # Cached Token verwerfen, sonst schickt _headers() denselben abgelaufenen Token erneut.
            self._token = None
            try:
                TOKEN_FILE.unlink()
            except OSError:
                pass
            r = self.session.request(method, url, headers=self._headers(), **kw)
        return r

    def api(self, method: str, path: str, **kw) -> Any:
        r = self.request(method, path, **kw)
        if r.status_code >= 400:
            raise StudioError(f"{method} {path} -> HTTP {r.status_code}: {r.text[:300]}")
        if not r.text:
            return None
        try:
            return r.json()
        except ValueError:
            return r.text

    # ------------------------------------------------------------- Status
    def status(self) -> dict:
        return self.api("GET", "/api/inference/status")

    def load_progress(self) -> dict:
        return self.api("GET", "/api/inference/load-progress")

    def loaded_models(self) -> list[dict]:
        data = self.api("GET", "/v1/models") or {}
        return data.get("data", [])

    def hardware(self) -> dict:
        try:
            return self.api("GET", "/api/system/hardware")
        except StudioError:
            return {}

    # --------------------------------------------------------- Modell laden
    def load(self, model_path: str, *, variant: str | None = None, context: int = 131072,
             n_cpu_moe: int = 41, gpu_layers: int = 99, gpu_memory_mode: str = "manual",
             load_mode: str = "mmap", force: bool = True, wait: bool = True,
             timeout_s: int = 1200) -> dict:
        body = {
            "model_path": model_path,
            "load_mode": load_mode,
            "gpu_memory_mode": gpu_memory_mode,
            "gpu_layers": gpu_layers,
            "n_cpu_moe": n_cpu_moe,
            "max_seq_length": context,
            "force_reload": force,
        }
        if variant:
            body["gguf_variant"] = variant
        self.api("POST", "/api/inference/load", json=body, timeout=180)
        if not wait:
            return {}
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            time.sleep(5)
            prog = self.load_progress()
            phase = str(prog.get("phase", "")).lower()
            if phase == "ready":
                return prog
            if phase in {"failed", "error", "cancelled"}:
                raise StudioError(f"Laden fehlgeschlagen: {prog}")
        raise StudioError("Timeout beim Laden")

    def unload(self) -> None:
        self.api("POST", "/api/inference/unload", json={})

    # ------------------------------------------------------------- Chat
    def chat(self, messages: Iterable[dict], *, model: str, stream: bool = True,
             tools: list[dict] | None = None, tool_choice: Any = None,
             **params) -> ChatResult:
        body: dict[str, Any] = {
            "model": model,
            "messages": list(messages),
            "stream": stream,
        }
        body.update({k: v for k, v in params.items() if v is not None})
        if tools:
            body["tools"] = [self._normalize_tool(t) for t in tools]
            body["tool_choice"] = tool_choice or "auto"
        if not stream:
            t0 = time.perf_counter()
            data = self.api("POST", "/v1/chat/completions", json=body)
            dt = time.perf_counter() - t0
            return self._parse(data, dt)
        return self._stream(body)

    @staticmethod
    def _normalize_tool(tool: dict) -> dict:
        """Akzeptiert flache YAML-Tools und OpenAI-Format.

        llama-server lehnt flache Tools ab ("Missing tool type"), deshalb wird
        hier immer auf {"type": "function", "function": {...}} normalisiert.
        """
        if "function" in tool:
            return tool
        return {"type": "function", "function": tool}

    def _stream(self, body: dict) -> ChatResult:
        url = f"{self.base}/v1/chat/completions"
        payload = dict(body)
        payload["stream"] = True
        payload.setdefault("stream_options", {"include_usage": True})
        t0 = time.perf_counter()
        max_seconds = float(body.pop("_max_seconds", 0) or 300)
        ttft = None
        aborted: str | None = None
        text_parts: list[str] = []
        reason_parts: list[str] = []
        tool_calls: dict[int, dict] = {}
        usage: dict = {}
        finish = None
        with self.session.post(url, headers={**self._headers(), "Accept": "text/event-stream"},
                               json=payload, stream=True, timeout=self.timeout) as r:
            if r.status_code >= 400:
                raise StudioError(f"Chat HTTP {r.status_code}: {r.text[:300]}")
            for raw in r.iter_lines(decode_unicode=True):
                if not raw or not raw.startswith("data:"):
                    continue
                chunk = raw[5:].strip()
                if chunk == "[DONE]":
                    break
                try:
                    data = json.loads(chunk)
                except ValueError:
                    continue
                if data.get("usage"):
                    usage = data["usage"]
                if max_seconds and (time.perf_counter() - t0) > max_seconds:
                    aborted = "timeout"
                    break
                for choice in data.get("choices") or []:
                    delta = choice.get("delta") or {}
                    piece = delta.get("content")
                    if piece:
                        if ttft is None:
                            ttft = time.perf_counter() - t0
                        text_parts.append(piece)
                    if delta.get("reasoning_content"):
                        if ttft is None:
                            ttft = time.perf_counter() - t0
                        reason_parts.append(delta["reasoning_content"])
                    for tc in delta.get("tool_calls") or []:
                        idx = tc.get("index", 0)
                        slot = tool_calls.setdefault(idx, {"id": tc.get("id", ""), "type": "function",
                                                           "function": {"name": "", "arguments": ""}})
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            slot["function"]["name"] += fn["name"]
                        if fn.get("arguments"):
                            slot["function"]["arguments"] += fn["arguments"]
                        if tc.get("id"):
                            slot["id"] = tc["id"]
                    if choice.get("finish_reason"):
                        finish = choice["finish_reason"]
                    if len(text_parts) % 20 == 0:
                        so_far = "".join(text_parts) + "".join(reason_parts)
                        if _looks_repetitive(so_far):
                            aborted = "repetition"
                            break
                if aborted:
                    break
        dt = time.perf_counter() - t0
        calls = []
        for idx in sorted(tool_calls):
            slot = tool_calls[idx]
            args = slot["function"].get("arguments") or ""
            try:
                slot["function"]["arguments"] = json.loads(args) if args.strip() else {}
            except ValueError:
                slot["function"]["arguments_raw"] = args
            calls.append(slot)
        return ChatResult(
            text="".join(text_parts),
            reasoning="".join(reason_parts),
            tool_calls=calls,
            finish_reason=finish,
            usage=usage,
            latency_s=dt,
            ttft_s=ttft,
            model=body.get("model", ""),
            aborted=aborted,
        )

    @staticmethod
    def _parse(data: dict, dt: float) -> ChatResult:
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        calls = msg.get("tool_calls") or []
        for c in calls:
            fn = c.get("function") or {}
            if isinstance(fn.get("arguments"), str):
                try:
                    fn["arguments"] = json.loads(fn["arguments"])
                except ValueError:
                    fn["arguments_raw"] = fn.pop("arguments")
        return ChatResult(
            text=msg.get("content") or "",
            reasoning=msg.get("reasoning_content") or "",
            tool_calls=calls,
            finish_reason=choice.get("finish_reason"),
            usage=data.get("usage") or {},
            latency_s=dt,
            model=data.get("model", ""),
            raw=data,
        )
