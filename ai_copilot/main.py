"""
BandLab Local — Cross-App AI Brain Service (Port 5177).
Runs the RTX 4050-trained PyTorch Neural Intent Classifier, Semantic Music Search Engine,
Procedural Music Composer, Cross-App Action Bus, and Live GPU Retraining API.
"""
from __future__ import annotations

import asyncio
import json
import os
import pickle
import re
import shutil
import subprocess
import time
import urllib.request
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

import numpy as np
import torch
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sklearn.metrics.pairwise import cosine_similarity

from composer import compose_workshop_project
from dataset import INTENTS
from train_model import (
    BASE_DIR,
    MODEL_PATH,
    REPORT_PATH,
    USER_DATA_PATH,
    VECTORIZER_PATH,
    BandLabNeuralBrain,
    train_bandlab_brain,
)

app = FastAPI(title="BandLab Local — AI Brain & Cross-App Copilot", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Runtime model cache
_brain_model: Optional[BandLabNeuralBrain] = None
_brain_intents: list[str] = list(INTENTS)
_intent_vec: Any = None
_search_vec: Any = None
_kb_matrix: Any = None
_kb_rows: list[dict[str, str]] = []
_train_lock = asyncio.Lock()

# Cross-App Command Bus (app_name -> list of pending actions)
PENDING_BUS: dict[str, list[dict[str, Any]]] = defaultdict(list)
CHAT_HISTORY_PATH = BASE_DIR / "chat_history.json"


def _load_chat_history() -> list[dict[str, Any]]:
    if not CHAT_HISTORY_PATH.exists():
        return []
    try:
        raw = json.loads(CHAT_HISTORY_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except Exception:
        return []


def _append_chat_history(user_text: str, ai_reply: str, meta: str = "", target_app: str = "", target_url: str = "", cross_app: bool = False) -> None:
    items = _load_chat_history()
    now = time.time()
    items.append({"role": "user", "content": user_text, "ts": now})
    items.append({
        "role": "assistant",
        "content": ai_reply,
        "meta": meta,
        "target_app": target_app,
        "target_url": target_url,
        "cross_app": cross_app,
        "ts": now,
    })
    CHAT_HISTORY_PATH.write_text(json.dumps(items[-80:], indent=2), encoding="utf-8")

APP_PORTS = {
    "studio": "http://localhost:5173",
    "workshop": "http://localhost:5174",
    "downloader": "http://localhost:5175",
    "player": "http://localhost:5176",
}


def _load_brain() -> None:
    global _brain_model, _brain_intents, _intent_vec, _search_vec, _kb_matrix, _kb_rows
    if not MODEL_PATH.exists() or not VECTORIZER_PATH.exists():
        train_bandlab_brain()

    ckpt = torch.load(MODEL_PATH, map_location="cpu", weights_only=False)
    model = BandLabNeuralBrain(ckpt["input_dim"], len(ckpt["intents"]))
    model.load_state_dict(ckpt["state_dict"])
    model.eval()
    _brain_model = model
    _brain_intents = list(ckpt["intents"])

    with open(VECTORIZER_PATH, "rb") as f:
        bundle = pickle.load(f)
    _intent_vec = bundle["intent_vectorizer"]
    _search_vec = bundle["search_vectorizer"]
    _kb_matrix = bundle["kb_matrix"]
    _kb_rows = bundle["kb_rows"]


def _predict_intent(text: str) -> tuple[str, float, list[tuple[str, float]]]:
    if _brain_model is None or _intent_vec is None:
        _load_brain()
    vec = _intent_vec.transform([text.lower().strip()]).toarray().astype(np.float32)
    with torch.no_grad():
        logits = _brain_model(torch.from_numpy(vec))
        probs = torch.softmax(logits, dim=-1)[0].numpy()
    top_idx = np.argsort(probs)[::-1][:3]
    ranked = [(_brain_intents[int(i)], round(float(probs[int(i)]), 4)) for i in top_idx]
    return ranked[0][0], ranked[0][1], ranked


def enhance_music_query(raw_query: str) -> dict[str, Any]:
    """Semantic char-ngram music search & typo correction using the trained KB index."""
    q = raw_query.strip()
    if not q:
        return {"original": q, "enhanced_query": q, "corrected_artist": None, "related_songs": [], "confidence": 0.0}
    if _search_vec is None or _kb_matrix is None:
        _load_brain()

    # Strip leading & trailing command filler words so "search emanul add to que and play it" -> "emanul"
    cleaned = re.sub(
        r"^(?:please|paki|pakisuyo|hey ai|bandlab|boss|hanap(?:in)?\s*(?:ka|mo)?\s*(?:ng)?\s*(?:kanta|song|music)?\s*(?:ni|ng|by)?|search(?:\s+for)?|find|play|patugtog(?:in)?\s*(?:ka|mo)?\s*(?:ng|si)?|songs?\s*(?:by|ni|ng))\s+",
        "",
        q,
        flags=re.IGNORECASE,
    ).strip()
    trail_re = re.compile(
        r"\s+(?:and|at|tapos|then)?\s*(?:add\s+(?:it\s+)?to\s+(?:the\s+)?que(?:ue)?|lagay\s+sa\s+que(?:ue)?|i\s*add\s+sa\s+que(?:ue)?|que(?:ue)?\s*it|play\s*it|i\s*play|patugtugin|songs?|music|tracks?|please|pls|po|agad|now)\s*$",
        re.IGNORECASE,
    )
    for _ in range(4):
        nxt = trail_re.sub("", cleaned).strip()
        if not nxt or nxt == cleaned:
            break
        cleaned = nxt

    q_vec = _search_vec.transform([cleaned.lower()])
    sims = cosine_similarity(q_vec, _kb_matrix)[0]
    best_idx = int(np.argmax(sims))
    best_score = float(sims[best_idx])

    corrected_artist = None
    related_songs: list[str] = []
    enhanced = cleaned

    if best_score >= 0.25:
        row = _kb_rows[best_idx]
        corrected_artist = row["artist"]
        related_songs = [s.strip() for s in row["top"].split(",") if s.strip()]
        aliases = [a.strip().lower() for a in row["aliases"].split(",")] + [row["artist"].lower()]
        if cleaned.lower() in aliases or (len(cleaned.split()) <= 3 and best_score >= 0.42):
            enhanced = row["artist"]
        else:
            # Also fuzzy-match individual song titles in row["top"] (e.g. "emanul" -> "Emmanuel Hope Filipino Worship")
            song_sims = cosine_similarity(
                _search_vec.transform([cleaned.lower()]),
                _search_vec.transform([s.lower() for s in related_songs]),
            )[0] if related_songs else []
            if len(song_sims) and float(np.max(song_sims)) >= 0.35:
                best_song = related_songs[int(np.argmax(song_sims))]
                enhanced = f"{best_song} {row['artist']}"

    return {
        "original": q,
        "cleaned": cleaned,
        "enhanced_query": enhanced,
        "corrected_artist": corrected_artist,
        "related_songs": related_songs[:8],
        "confidence": round(best_score, 3),
    }


STEM_KEYWORDS: dict[str, list[str]] = {
    "lead_vocals": ["lead vocal", "lead vocals", "dry vocal", "main vocal"],
    "backing_vocals": ["backing vocal", "backing vocals", "back vocal", "harmony"],
    "vocal_fx": ["vocal fx", "vocal effect", "vocal reverb", "reverb vocal"],
    "vocals": ["vocal", "vocals", "boses", "kanta", "voice", "singer"],
    "kick": ["kick", "bass drum"],
    "snare": ["snare"],
    "hihat": ["hihat", "hi-hat", "hi hat"],
    "toms": ["tom", "toms"],
    "drums": ["drum", "drums", "tambol", "percussion"],
    "bass": ["bass", "baho", "low end"],
    "guitar": ["guitar", "gitara"],
    "piano": ["piano", "piyano", "keys", "keyboard"],
    "wind": ["wind", "brass", "horn", "sax", "flute"],
    "other": ["other", "synth", "strings", "pad"],
}


def _extract_stems(text: str) -> list[str]:
    p = text.lower()
    if any(w in p for w in ("all", "lahat", "everything")):
        return ["all"]
    found: list[str] = []
    for stem, kws in STEM_KEYWORDS.items():
        if any(kw in p for kw in kws):
            # Avoid adding generic "vocals" if specific sub-vocal already matched
            if stem == "vocals" and any(s in found for s in ("lead_vocals", "backing_vocals", "vocal_fx")):
                continue
            found.append(stem)
    return found or ["vocals"]


def _extract_preset(text: str) -> str:
    p = text.lower()
    if any(k in p for k in ("karaoke", "minus one", "no vocal", "instrumental")):
        return "karaoke"
    if any(k in p for k in ("drumless", "no drum", "drummer")):
        return "no_drums"
    if any(k in p for k in ("no guitar", "guitarist")):
        return "no_guitar"
    if any(k in p for k in ("no piano", "pianist")):
        return "no_piano"
    if any(k in p for k in ("only lead", "acapella", "vocal practice")):
        return "only_lead"
    if "only vocal fx" in p or "vocal fx" in p:
        return "only_vocal_fx"
    if "rhythm" in p:
        return "rhythm_section"
    return "full_mix"


def _extract_instrument_id(text: str) -> tuple[str, str]:
    p = text.lower()
    mapping = [
        (["rhodes", "electric piano"], "electric_piano_1", "Rhodes Electric Piano"),
        (["piano", "piyano", "keys"], "acoustic_grand_piano", "Acoustic Grand Piano"),
        (["808", "trap drum", "hiphop drum"], "drum_tr808", "TR-808 Drum Machine"),
        (["drum", "kit", "tambol"], "drum_acoustic", "Studio Synth Drum Kit"),
        (["slap bass", "funk bass"], "slap_bass_1", "Funk Slap Bass"),
        (["sub bass", "808 bass"], "synth_bass_2", "808 Sub Synth Bass"),
        (["bass", "baho"], "electric_bass_finger", "Finger Electric Bass"),
        (["acoustic guitar"], "acoustic_guitar_steel", "Steel Acoustic Guitar"),
        (["rock guitar", "distortion", "overdrive"], "overdriven_guitar", "Overdriven Rock Guitar"),
        (["guitar", "gitara"], "electric_guitar_clean", "Clean Electric Guitar"),
        (["violin", "strings", "orchestra"], "string_ensemble_1", "Orchestral Strings"),
        (["pad", "ambient", "warm"], "pad_2_warm", "Warm Analog Pad"),
        (["organ", "hammond"], "drawbar_organ", "Hammond Drawbar Organ"),
        (["brass", "trumpet", "horn"], "brass_section", "Brass Section"),
        (["sax", "saxophone"], "alto_sax", "Alto Saxophone"),
        (["synth", "lead"], "lead_2_sawtooth", "Supersaw Synth Lead"),
    ]
    for kws, inst_id, label in mapping:
        if any(k in p for k in kws):
            return inst_id, label
    return "acoustic_grand_piano", "Acoustic Grand Piano"


class CommandRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=1500)
    current_app: str = "player"
    history: list[dict[str, str]] = Field(default_factory=list)
    app_context: str = ""


OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_MODEL = "gemma3:4b"

BANDLAB_SYSTEM_PROMPT = (
    "You are BandLab Local AI (powered by Google Gemma 3 4B + RTX 4050 Neural Command Brain), "
    "a friendly, sharp Filipino-English (Taglish) musician, audio engineer, worship leader, and music producer assistant.\n"
    "You live inside the BandLab Local 4-app suite:\n"
    "1. Practice Studio (:5173): AI stem separation (Ultra Deep 14-stem, Pro 7-stem, 6-stem, 4-stem), mute/solo/volume, A-B loop, presets.\n"
    "2. Production Workshop (:5174): 57+ instruments, Drum Machine, Piano Roll, FX rack, WAV export.\n"
    "3. Media Downloader (:5175): Zero-ads batch MP3/MP4 downloader to Desktop\\Music.\n"
    "4. Auto-Player & AI DJ (:5176): YouTube IFrame jukebox, screenshot OCR, live charts, artist catalog search.\n"
    "Speak natural, clear, conversational Taglish or English matching the user's language (never use weird literal Tagalog translations). "
    "Be concise, smart, and accurate about chords, music theory, worship setlists, audio mixing/EQ, and BandLab Local."
)


def _ensure_ollama_running() -> None:
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=1.2):
            return
    except Exception:
        pass
    exe = shutil.which("ollama")
    if not exe:
        return
    try:
        env = dict(os.environ)
        if Path("E:/").exists():
            e_models = Path("E:/OllamaModels")
            e_models.mkdir(parents=True, exist_ok=True)
            env.setdefault("OLLAMA_MODELS", str(e_models))
        flags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
        subprocess.Popen(
            [exe, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            creationflags=flags,
        )
        for _ in range(25):
            time.sleep(0.4)
            try:
                with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=1.5):
                    return
            except Exception:
                continue
    except Exception:
        pass


def _ask_ollama_sync(prompt: str, history: list[dict[str, str]], current_app: str, app_context: str = "") -> tuple[str, str]:
    _ensure_ollama_running()
    ctx_note = f"\nLive app context: {app_context}" if app_context else ""
    messages = [{"role": "system", "content": f"{BANDLAB_SYSTEM_PROMPT}\nUser is currently in app: {current_app}.{ctx_note}"}]
    for h in history[-8:]:
        role = h.get("role")
        content = (h.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": prompt})

    body = json.dumps({
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "options": {"num_ctx": 4096, "temperature": 0.7, "num_predict": 320},
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=75) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            text = (data.get("message", {}).get("content") or "").strip()
            if text:
                return text, OLLAMA_MODEL
    except Exception:
        pass
    return (
        "Kumusta! Pwede mo akong tanungin ng kahit ano about music, chords, mixing, o utusan sa BandLab Local. "
        "(Note: mukhang naglo-load pa o offline si Ollama `qwen2.5:3b` — siguraduhing tapos na ang download at bukas si Ollama!)",
        "fallback",
    )


class TeachRequest(BaseModel):
    text: str = Field(min_length=2, max_length=300)
    intent: str


@app.on_event("startup")
async def _startup() -> None:
    _load_brain()


@app.get("/copilot.js")
async def serve_copilot_js() -> FileResponse:
    return FileResponse(
        BASE_DIR / "copilot.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-store, max-age=0"},
    )


@app.get("/mascot.png")
async def serve_mascot_png() -> FileResponse:
    return FileResponse(BASE_DIR / "mascot.png", media_type="image/png")


@app.get("/api/ai/status")
async def ai_status():
    report = {}
    if REPORT_PATH.exists():
        try:
            report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "status": "ready",
        "model": "BandLabNeuralBrain (PyTorch GPU-Trained)",
        "intents": _brain_intents,
        "report": report,
    }


@app.get("/api/ai/enhance-search")
async def api_enhance_search(q: str):
    return enhance_music_query(q)


@app.get("/api/ai/bus/{app_name}")
async def poll_bus(app_name: str):
    items = list(PENDING_BUS.get(app_name, []))
    PENDING_BUS[app_name] = []
    return {"app": app_name, "actions": items}


@app.get("/api/ai/history")
async def get_chat_history():
    return {"messages": _load_chat_history()}


@app.delete("/api/ai/history")
async def clear_chat_history():
    if CHAT_HISTORY_PATH.exists():
        CHAT_HISTORY_PATH.unlink(missing_ok=True)
    return {"status": "cleared"}


@app.post("/api/ai/teach")
async def teach_ai(req: TeachRequest):
    if req.intent not in INTENTS:
        raise HTTPException(status_code=400, detail=f"Invalid intent. Allowed: {INTENTS}")
    existing = []
    if USER_DATA_PATH.exists():
        try:
            existing = json.loads(USER_DATA_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = []
    existing.append({"text": req.text.strip(), "intent": req.intent, "ts": time.time()})
    USER_DATA_PATH.write_text(json.dumps(existing, indent=2), encoding="utf-8")

    async with _train_lock:
        report = await asyncio.to_thread(train_bandlab_brain)
        _load_brain()
    return {"status": "retrained", "report": report}


@app.post("/api/ai/retrain")
async def retrain_ai():
    async with _train_lock:
        report = await asyncio.to_thread(train_bandlab_brain)
        _load_brain()
    return {"status": "retrained", "report": report}


@app.post("/api/ai/command")
async def handle_command(req: CommandRequest):
    prompt = req.prompt.strip()
    p_low = prompt.lower()
    intent, confidence, ranked = _predict_intent(prompt)

    # Direct high-precision DAW / Mixer / Composer / Player action guards so short Taglish/English commands NEVER misfire to chat!
    has_stem_word = any(any(kw in p_low for kw in kws) for kws in STEM_KEYWORDS.values()) or any(w in p_low for w in ("all", "lahat"))
    forced_action = False

    if not p_low.endswith("?"):
        if re.search(r"\b(gawan\s+mo|gawa\s+ka|gumawa|produce|compose|generate|create\s+(?:a|an|me)|make\s+(?:a|an|me))\b", p_low) and intent not in ("workshop_add_instrument", "workshop_set_bpm", "workshop_fx"):
            intent, confidence, forced_action = "workshop_generate_track", 0.96, True
        elif has_stem_word and re.search(r"\b(only|lang|lng|solo|isolate|focus)\b", p_low):
            intent, confidence, forced_action = "studio_solo", 0.97, True
        elif has_stem_word and re.search(r"\b(unmute|ibalik|buksan|restore|bring\s+back)\b", p_low):
            intent, confidence, forced_action = "studio_unmute", 0.97, True
        elif has_stem_word and re.search(r"\b(mute|alisin|tanggalin|walang|no\s+|silence|off\s+mo|patayin)\b", p_low):
            intent, confidence, forced_action = "studio_mute", 0.97, True
        elif has_stem_word and (re.search(r"\b(lakasan|hinaan|bawasan|taasan|ibaba|boost|louder|lower|volume)\b", p_low) or re.search(r"\b\d{1,3}\s*%", p_low)):
            intent, confidence, forced_action = "studio_volume", 0.96, True
        elif re.search(r"\b(karaoke|minus\s+one|drumless|acapella|full\s+mix|reset\s+mixer)\b", p_low):
            intent, confidence, forced_action = "studio_preset", 0.97, True
        elif re.search(r"\b(download\s+all|download\s+mo|i\s*download)\b", p_low):
            intent, confidence, forced_action = "downloader_queue", 0.96, True

    # Route conversational questions, greetings, or low-confidence prompts to local Gemma 3 4B LLM!
    looks_like_question = (
        not forced_action
        and (
            intent == "general_chat"
            or confidence < 0.78
            or (prompt.endswith("?") and confidence < 0.90)
            or (len(prompt.split()) <= 2 and p_low in ("hi", "hi?", "hello", "hey", "yo", "kamusta", "kumusta", "sino ka", "thanks", "salamat"))
        )
    )
    if looks_like_question:
        server_hist = [{"role": m["role"], "content": m["content"]} for m in _load_chat_history()[-10:] if m.get("role") in ("user", "assistant")]
        llm_reply, llm_model = await asyncio.to_thread(_ask_ollama_sync, prompt, req.history or server_hist, req.current_app, req.app_context)
        meta_label = f"🤖 {llm_model} · Local RTX 4050"
        _append_chat_history(prompt, llm_reply, meta=meta_label)
        return {
            "intent": "general_chat",
            "confidence": confidence,
            "top_intents": ranked,
            "target_app": req.current_app,
            "target_url": "",
            "cross_app": False,
            "action": "general_chat",
            "payload": {"llm_model": llm_model},
            "reply": llm_reply,
            "smart_search": None,
        }

    target_app = req.current_app
    action = intent
    payload: dict[str, Any] = {}
    reply = ""
    smart_search = None

    if intent == "studio_mute":
        target_app = "studio"
        stems = _extract_stems(prompt)
        payload = {"stems": stems}
        reply = f"Muted **{', '.join(stems)}** in Practice Studio!"

    elif intent == "studio_unmute":
        target_app = "studio"
        stems = _extract_stems(prompt)
        payload = {"stems": stems}
        reply = f"Unmuted **{', '.join(stems)}** in Practice Studio!"

    elif intent == "studio_solo":
        target_app = "studio"
        stems = _extract_stems(prompt)
        payload = {"stems": stems}
        reply = f"Soloed **{', '.join(stems)}** in Practice Studio!"

    elif intent == "studio_volume":
        target_app = "studio"
        stems = _extract_stems(prompt)
        m_pct = re.search(r"(\d{1,3})\s*%?", p_low)
        if m_pct:
            vol = max(0.0, min(2.0, int(m_pct.group(1)) / 100.0))
            payload = {"stems": stems, "volume": vol}
            reply = f"Set **{', '.join(stems)}** volume to **{int(vol * 100)}%**!"
        elif any(w in p_low for w in ("lakas", "taas", "boost", "loud", "up", "increase")):
            payload = {"stems": stems, "delta": 0.35}
            reply = f"Boosted **{', '.join(stems)}** volume (+35%)!"
        else:
            payload = {"stems": stems, "delta": -0.35}
            reply = f"Lowered **{', '.join(stems)}** volume (-35%)!"

    elif intent == "studio_preset":
        target_app = "studio"
        preset = _extract_preset(prompt)
        payload = {"preset": preset}
        reply = f"Applied **{preset.replace('_', ' ').title()}** preset in Practice Studio!"

    elif intent == "studio_playback":
        target_app = "studio"
        if any(w in p_low for w in ("pause", "stop")):
            payload = {"cmd": "pause"}
            reply = "Paused Practice Studio playback."
        elif "loop" in p_low:
            payload = {"cmd": "loop"}
            reply = "Toggled A–B Loop in Practice Studio!"
        elif any(w in p_low for w in ("rewind", "umpisa", "start")):
            payload = {"cmd": "rewind"}
            reply = "Rewound track to start."
        else:
            payload = {"cmd": "play"}
            reply = "Playing stem mix in Practice Studio!"

    elif intent == "workshop_generate_track":
        target_app = "workshop"
        project, desc = await asyncio.to_thread(compose_workshop_project, prompt)
        payload = {"project": project, "autoplay": True}
        reply = desc

    elif intent == "workshop_add_instrument":
        target_app = "workshop"
        inst_id, label = _extract_instrument_id(prompt)
        payload = {"instrumentId": inst_id, "label": label}
        reply = f"Added **{label}** track to Production Workshop!"

    elif intent == "workshop_set_bpm":
        target_app = "workshop"
        m = re.search(r"(\d{2,3})", p_low)
        bpm = max(55, min(190, int(m.group(1)))) if m else 100
        payload = {"bpm": bpm}
        reply = f"Set Production Workshop tempo to **{bpm} BPM**!"

    elif intent == "workshop_fx":
        target_app = "workshop"
        if any(w in p_low for w in ("dry", "clean", "bypass", "off", "no fx")):
            payload = {"reverb": 0.0, "delay": 0.0, "chorus": 0.0, "distortion": 0.0}
            reply = "Cleared track FX for a clean dry sound!"
        elif "delay" in p_low or "echo" in p_low:
            payload = {"delay": 0.42}
            reply = "Boosted Delay / Echo on active track!"
        elif "distortion" in p_low or "warm" in p_low:
            payload = {"distortion": 0.35}
            reply = "Added warm drive/distortion to active track!"
        else:
            payload = {"reverb": 0.58}
            reply = "Added lush Reverb to active track!"

    elif intent == "workshop_playback":
        target_app = "workshop"
        if "metronome" in p_low:
            payload = {"cmd": "metronome"}
            reply = "Toggled Metronome in Production Workshop!"
        elif "stop" in p_low or "pause" in p_low:
            payload = {"cmd": "stop"}
            reply = "Stopped Production Workshop playback."
        else:
            payload = {"cmd": "play"}
            reply = "Playing beat in Production Workshop!"

    elif intent == "player_search_play":
        target_app = "player"
        smart_search = enhance_music_query(prompt)
        q = smart_search["enhanced_query"]
        wants_play = bool(re.search(r"\b(play|patugtog|patugtugin)\b", p_low))
        wants_queue = wants_play or bool(re.search(r"\b(add\s+to\s+que|queue|que|lagay)\b", p_low))
        payload = {"query": q, "smart_search": smart_search, "autoplay": wants_play, "enqueue": wants_queue}
        fix_note = (
            f" *(auto-corrected from \"{smart_search['cleaned']}\")*"
            if smart_search["cleaned"].lower() != q.lower()
            else ""
        )
        verb = "Adding to Queue & playing" if wants_play else ("Adding to Queue" if wants_queue else "Searching YouTube catalog for")
        reply = f"{verb} **{q}**{fix_note}!"

    elif intent == "player_ai_dj":
        target_app = "player"
        if "auto dj" in p_low or "auto-dj" in p_low:
            payload = {"cmd": "toggle_autodj"}
            reply = "Toggled **Auto-DJ** in Auto-Player!"
        else:
            mood = re.sub(r"^(?:suggest|recommend|ai dj|mag suggest ka ng|ano magandang)\s*", "", p_low).strip()
            payload = {"cmd": "suggest", "mood": mood or "worship soaking"}
            reply = f"Asking AI DJ for **{payload['mood']}** recommendations!"

    elif intent == "player_control":
        target_app = "player"
        if any(w in p_low for w in ("next", "sunod", "skip")):
            payload = {"cmd": "next"}
            reply = "Skipped to next track!"
        elif any(w in p_low for w in ("prev", "balik", "nakaraang")):
            payload = {"cmd": "prev"}
            reply = "Went back to previous track!"
        elif "shuffle" in p_low:
            payload = {"cmd": "shuffle"}
            reply = "Toggled Shuffle mode!"
        elif "clear" in p_low:
            payload = {"cmd": "clear"}
            reply = "Cleared the Auto-Player queue."
        else:
            payload = {"cmd": "toggle_play"}
            reply = "Toggled Play/Pause on Auto-Player!"

    elif intent == "downloader_queue":
        target_app = "player" if req.current_app == "player" else "downloader"
        payload = {"cmd": "download_all"}
        reply = "Triggering 320 kbps MP3 download → `Desktop\\Music`!"

    else:
        # navigate_app or help
        if "studio" in p_low or "practice" in p_low:
            target_app = "studio"
            payload = {"url": APP_PORTS["studio"]}
            reply = "Opening **Practice Studio (:5173)**!"
        elif "workshop" in p_low or "produce" in p_low:
            target_app = "workshop"
            payload = {"url": APP_PORTS["workshop"]}
            reply = "Opening **Production Workshop (:5174)**!"
        elif "download" in p_low:
            target_app = "downloader"
            payload = {"url": APP_PORTS["downloader"]}
            reply = "Opening **Media Downloader (:5175)**!"
        elif "player" in p_low:
            target_app = "player"
            payload = {"url": APP_PORTS["player"]}
            reply = "Opening **Auto-Player (:5176)**!"
        else:
            payload = {"cmd": "help"}
            reply = (
                "Kaya kong kontrolin lahat ng 4 BandLab apps! Subukan mo:\n"
                "• Practice Studio: *\"i mute yung vocals\"*, *\"solo drums\"*, *\"karaoke mode\"*\n"
                "• Production Workshop: *\"gawa ka ng worship song sa G major 74 bpm\"*, *\"gawa ka ng hiphop beat\"*\n"
                "• Auto-Player: *\"hanap ka ng kanta ni bruno marz\"*, *\"next song\"*, *\"download all\"*"
            )

    cross_app = target_app != req.current_app and action != "navigate_app"
    if cross_app:
        PENDING_BUS[target_app].append({
            "id": uuid.uuid4().hex[:8],
            "intent": intent,
            "action": action,
            "payload": payload,
            "prompt": prompt,
            "ts": time.time(),
        })
        PENDING_BUS[target_app] = PENDING_BUS[target_app][-10:]

    _append_chat_history(
        prompt,
        reply,
        meta=f"🧠 {intent} ({int(confidence * 100)}%)",
        target_app=target_app,
        target_url=APP_PORTS.get(target_app, ""),
        cross_app=cross_app,
    )

    return {
        "intent": intent,
        "confidence": confidence,
        "top_intents": ranked,
        "target_app": target_app,
        "target_url": APP_PORTS.get(target_app, ""),
        "cross_app": cross_app,
        "action": action,
        "payload": payload,
        "reply": reply,
        "smart_search": smart_search,
    }
