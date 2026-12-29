"""
BandLab Local — Multi-Provider Free Cloud AI Router (Neon Bot AI).
Supports automatic failover across top FREE AI providers using Python stdlib urllib:
  1. Google Gemini (gemini-2.5-flash) — Google AI Studio free tier
  2. Groq (llama-3.3-70b-versatile) — ultra-fast free tier
  3. OpenRouter (meta-llama/llama-3.3-70b-instruct:free) — free open models
  4. Mistral AI (mistral-small-latest) — La Plateforme free tier
  5. Cerebras (llama-3.3-70b) — ultra-fast free tier

Keys are stored ONLY in local gitignored `ai_copilot/.env`.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

PROVIDER_DEFS: list[dict[str, str]] = [
    {
        "id": "gemini",
        "name": "Google Gemini 2.5 Flash",
        "env_key": "GEMINI_API_KEY",
        "model": "gemini-2.5-flash",
        "signup_url": "https://aistudio.google.com/apikey",
        "note": "Best Taglish + Music Theory + Beat Blueprints (Free Tier)",
    },
    {
        "id": "groq",
        "name": "Groq (Llama 3.3 70B)",
        "env_key": "GROQ_API_KEY",
        "model": "llama-3.3-70b-versatile",
        "signup_url": "https://console.groq.com/keys",
        "note": "Ultra-fast 300+ tok/s 70B reasoning (Free Tier)",
    },
    {
        "id": "openrouter",
        "name": "OpenRouter (Free Models)",
        "env_key": "OPENROUTER_API_KEY",
        "model": "meta-llama/llama-3.3-70b-instruct:free",
        "signup_url": "https://openrouter.ai/keys",
        "note": "Access to free 70B / Gemma 27B models (Free Tier)",
    },
    {
        "id": "mistral",
        "name": "Mistral AI (Small Latest)",
        "env_key": "MISTRAL_API_KEY",
        "model": "mistral-small-latest",
        "signup_url": "https://console.mistral.ai/api-keys/",
        "note": "Smart multilingual European LLM (Free Tier)",
    },
    {
        "id": "nvidia",
        "name": "NVIDIA NIM (Llama 3.3 70B)",
        "env_key": "NVIDIA_API_KEY",
        "model": "meta/llama-3.3-70b-instruct",
        "signup_url": "https://build.nvidia.com/",
        "note": "NVIDIA NIM free credits · 70B reasoning",
    },
    {
        "id": "cerebras",
        "name": "Cerebras (Llama 3.3 70B)",
        "env_key": "CEREBRAS_API_KEY",
        "model": "llama-3.3-70b",
        "signup_url": "https://cloud.cerebras.ai/",
        "note": "Instant wafer-scale 70B inference (Free Tier)",
    },
]


def load_env_file() -> dict[str, str]:
    values: dict[str, str] = {}
    if ENV_PATH.exists():
        for raw in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k:
                values[k] = v
    # Also inherit any process env vars
    for p in PROVIDER_DEFS:
        ek = p["env_key"]
        if not values.get(ek) and os.environ.get(ek):
            values[ek] = os.environ[ek].strip()
    if not values.get("PREFERRED_PROVIDER") and os.environ.get("PREFERRED_PROVIDER"):
        values["PREFERRED_PROVIDER"] = os.environ["PREFERRED_PROVIDER"].strip()
    return values


def save_env_values(updates: dict[str, str]) -> dict[str, str]:
    cur = load_env_file()
    for k, v in updates.items():
        v_clean = (v or "").strip()
        if v_clean:
            cur[k] = v_clean
        elif k in cur and v == "":
            del cur[k]
    lines = [
        "# BandLab Local — Neon Bot AI Free Cloud Provider Keys (LOCAL ONLY, NEVER COMMITTED)",
        f"PREFERRED_PROVIDER={cur.get('PREFERRED_PROVIDER', 'auto')}",
    ]
    for p in PROVIDER_DEFS:
        ek = p["env_key"]
        lines.append(f"{ek}={cur.get(ek, '')}")
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return cur


def get_provider_status() -> dict[str, Any]:
    env = load_env_file()
    preferred = env.get("PREFERRED_PROVIDER", "auto") or "auto"
    providers = []
    ready_count = 0
    for p in PROVIDER_DEFS:
        val = env.get(p["env_key"], "")
        configured = bool(val and len(val) > 6 and not val.startswith("YOUR_"))
        if configured:
            ready_count += 1
        masked = (val[:4] + "••••" + val[-4:]) if configured and len(val) >= 10 else ("••••" if configured else "")
        providers.append({
            "id": p["id"],
            "name": p["name"],
            "env_key": p["env_key"],
            "model": p["model"],
            "signup_url": p["signup_url"],
            "note": p["note"],
            "configured": configured,
            "masked_key": masked,
        })
    return {
        "preferred": preferred,
        "ready_count": ready_count,
        "providers": providers,
    }


def _call_gemini(api_key: str, model: str, system_prompt: str, messages: list[dict[str, str]], max_tokens: int, temperature: float) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    contents = []
    for m in messages:
        role = "model" if m["role"] == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": m["content"]}]})
    body = json.dumps({
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=22) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        cands = data.get("candidates") or []
        parts = (cands[0].get("content") or {}).get("parts") or [] if cands else []
        return "".join(p.get("text", "") for p in parts).strip()


def _call_openai_compat(
    endpoint: str,
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict[str, str]],
    max_tokens: int,
    temperature: float,
    extra_headers: dict[str, str] | None = None,
) -> str:
    payload_msgs = [{"role": "system", "content": system_prompt}] + messages
    body = json.dumps({
        "model": model,
        "messages": payload_msgs,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "BandLabLocal-NeonBot/1.0",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=22) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        choices = data.get("choices") or []
        return ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""


def chat_with_free_providers(
    system_prompt: str,
    messages: list[dict[str, str]],
    max_tokens: int = 420,
    temperature: float = 0.65,
) -> tuple[str, str]:
    """
    Calls the user's preferred free cloud AI provider, automatically failing over
    to any other configured free provider on rate-limit/timeout/error.
    Returns (reply_text, provider_label).
    """
    env = load_env_file()
    preferred = env.get("PREFERRED_PROVIDER", "auto") or "auto"

    ordered = list(PROVIDER_DEFS)
    if preferred != "auto":
        ordered.sort(key=lambda p: 0 if p["id"] == preferred else 1)

    errors: list[str] = []
    for p in ordered:
        key = env.get(p["env_key"], "").strip()
        if not key or len(key) <= 6 or key.startswith("YOUR_"):
            continue
        pid = p["id"]
        try:
            if pid == "gemini":
                txt = _call_gemini(key, p["model"], system_prompt, messages, max_tokens, temperature)
            elif pid == "groq":
                txt = _call_openai_compat(
                    "https://api.groq.com/openai/v1/chat/completions",
                    key, p["model"], system_prompt, messages, max_tokens, temperature,
                )
            elif pid == "openrouter":
                txt = _call_openai_compat(
                    "https://openrouter.ai/api/v1/chat/completions",
                    key, p["model"], system_prompt, messages, max_tokens, temperature,
                    extra_headers={"HTTP-Referer": "http://localhost:5173", "X-Title": "BandLab Local"},
                )
            elif pid == "mistral":
                txt = _call_openai_compat(
                    "https://api.mistral.ai/v1/chat/completions",
                    key, p["model"], system_prompt, messages, max_tokens, temperature,
                )
            elif pid == "nvidia":
                txt = _call_openai_compat(
                    "https://integrate.api.nvidia.com/v1/chat/completions",
                    key, p["model"], system_prompt, messages, max_tokens, temperature,
                )
            elif pid == "cerebras":
                txt = _call_openai_compat(
                    "https://api.cerebras.ai/v1/chat/completions",
                    key, p["model"], system_prompt, messages, max_tokens, temperature,
                )
            else:
                continue
            if txt:
                return txt, p["name"]
        except urllib.error.HTTPError as he:
            errors.append(f"{pid}: HTTP {he.code}")
        except Exception as exc:
            errors.append(f"{pid}: {type(exc).__name__}")

    if not errors:
        return (
            "Hi! Ako si **Neon Bot AI** ⚡! Ready na ang multi-provider cloud AI engine ko (Gemini, Groq, OpenRouter, Mistral, Cerebras) — "
            "buksan lang ang **⚙ API Keys** tab sa taas para mag-paste ng kahit isang **FREE API key** (recommend ko **Google Gemini** o **Groq**!). "
            "Habang wala pang key, gumagana pa rin ang lahat ng local DAW commands ko (mute, solo, compose beats, search, download)!",
            "Neon Bot (Setup Needed)",
        )
    return (
        f"Nagka-issue sa cloud providers ({'; '.join(errors)}). Paki-check ang API key mo sa **⚙ API Keys** tab o magdagdag ng backup free provider (e.g. Groq + Gemini)!",
        "Neon Bot (Retry)",
    )
