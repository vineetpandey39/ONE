"""Which local model runs which job, CPU by default, walking the installed fleet instead of one hardcoded name.

The machine has a small GPU that is nearly full, so each scoped VISTA call uses governed admission and unloads
right after. Small structured jobs (chapter names, tags, hashtags) go to the small fast models;
anything that needs real multilingual strength goes to the large ones. If a model is missing or its
answer cannot be used, the next installed model is tried before the caller falls back to plain text.
"""
from __future__ import annotations

import json
import os
import urllib.request
from typing import Callable

OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")

# Preference order per kind of job. Only models that are actually installed are used.
LADDERS = {
    "short": ("ministral-3:3b", "phi4-mini", "ibm/granite4.1:3b", "qwen3:8b", "qwen3.5:9b", "llama3.1:8b"),
    "multilingual": ("qwen3.5:9b", "qwen3:8b", "llama3.1:8b", "ministral-3:3b"),
}
ENV_OVERRIDE = {"short": "ONE_SEO_MODEL", "multilingual": "ONE_TRANSLATE_MODEL"}


def installed(fetch: Callable[[str], dict] | None = None) -> list[str]:
    try:
        if fetch:
            return [m["name"] for m in fetch("/api/tags").get("models", [])]
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=3) as r:
            return [m["name"] for m in json.loads(r.read()).get("models", [])]
    except Exception:  # noqa: BLE001 - no Ollama means no models, not a crash
        return []


def ladder(kind: str, names: list[str] | None = None) -> list[str]:
    """Installed models for this kind of job, best first. An env override goes first but must be installed."""
    have = names if names is not None else installed()
    order = [os.environ[ENV_OVERRIDE[kind]]] if os.environ.get(ENV_OVERRIDE[kind]) else []
    order += list(LADDERS[kind])
    ready = [m for m in dict.fromkeys(order) if m in have or f"{m}:latest" in have]
    return ready


def options(temperature: float, num_ctx: int, *, num_predict: int | None = None) -> dict:
    """CPU-only unless ONE_LLM_ALLOW_GPU=1: a model loaded onto this machine's nearly full 8 GB GPU took the
    whole system down once."""
    opts: dict = {"temperature": temperature, "num_ctx": num_ctx}
    if num_predict is not None:
        opts["num_predict"] = int(num_predict)
    if os.environ.get("ONE_LLM_ALLOW_GPU") != "1":
        opts.update(num_gpu=0, num_thread=int(os.environ.get("ONE_LLM_THREADS", "8")))
    return opts


def chat_json(model: str, system: str, payload: dict, *, temperature: float, num_ctx: int,
              timeout: int = 1800, num_predict: int | None = None) -> dict:
    body = {"model": model, "stream": False, "think": False, "format": "json", "keep_alive": 0,
            "options": options(temperature, num_ctx, num_predict=num_predict),
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]}
    from openjarvis.one_agents import vista_resources
    if vista_resources.enabled():
        from .adaptive_inference import request
        with request(body):
            return _request_json(body, timeout)
    vista_resources.admit(body)
    if body["options"].get("num_gpu") != 0:
        from .resource_governor import gpu_step
        from .render_priority import LocalDeferred
        with gpu_step("ollama", 6144) as reason:
            if reason:
                raise LocalDeferred("GPU capacity: " + reason)
            return _request_json(body, timeout)
    return _request_json(body, timeout)


def _request_json(body, timeout):
    req = urllib.request.Request(OLLAMA + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(json.loads(r.read())["message"]["content"])


def run(kind: str, system: str, payload: dict, *, temperature: float = 0.2, num_ctx: int = 8192,
        chat: Callable[..., dict] = chat_json, names: list[str] | None = None) -> dict:
    """Try each installed model for this kind of job until one returns parseable JSON."""
    from openjarvis.one_agents import render_priority
    from openjarvis.one_agents import vista_resources
    if not vista_resources.enabled() or chat is not chat_json:
        render_priority.require_available()
    from .adaptive_inference import ModelCapacity
    models = ladder(kind, names)
    if not models:
        raise RuntimeError(f"no installed local model for {kind} work")
    last: Exception | None = None
    for model in models:
        try:
            return chat(model, system, payload, temperature=temperature, num_ctx=num_ctx)
        except ModelCapacity as exc:
            if model == models[-1]:
                raise
            last = exc
            continue
        except render_priority.LocalDeferred:
            raise
        except Exception as exc:  # noqa: BLE001 - walk to the next model
            last = exc
    raise RuntimeError(f"every local model failed for {kind} work: {type(last).__name__}: {last}")
