# BandLab Local — AI Stem Practice Studio & Music Production Suite

> **Local-first, GPU-accelerated Audio Stem Separator, Practice Trimmer, Multi-Instrument DAW Workshop, and Zero-Ads Media Downloader — built to run 100% locally on Windows with NVIDIA CUDA.**

[![License: Proprietary / All Rights Reserved](https://img.shields.io/badge/License-All%20Rights%20Reserved-red.svg)](./LICENSE)
[![Terms & Policy](https://img.shields.io/badge/Policy-Terms%20%26%20Legal%20Notice-blueviolet.svg)](./TERMS_AND_POLICY.md)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![Node.js 20+](https://img.shields.io/badge/Node.js-20%2B-green.svg)](https://nodejs.org/)
[![CUDA 12.4](https://img.shields.io/badge/PyTorch-CUDA%2012.4-76B900.svg)](https://pytorch.org/)

---

## Suite Overview (3 Modular Local Apps)

Each tool is isolated in its own directory for clean maintenance and fast debugging:

| App | Folder | Default URL | Description |
|---|---|---|---|
| **1. Practice Studio (Stem Separator & Trimmer)** | `backend/` + `frontend/` | `http://localhost:5173` | Drop any `.mp4`/`.mp3`/`.wav` track to split into **up to 14 stems** locally on GPU, solo/mute/loop A–B sections with sample-accurate Web Audio API sync, and export trimmed practice mixes. |
| **2. Production Workshop (Browser DAW)** | `workshop/` | `http://localhost:5174` | Full browser DAW powered by **Tone.js + `smplr`** with **57+ multi-sampled instruments** across 9 categories, 16-step Drum Machine, Piano Roll, Studio FX Rack (EQ3, Filter, Distortion, Chorus, Delay, Reverb, Compressor, Limiter), live QWERTY/keyboard pads, and WAV export. |
| **3. Media Downloader (Zero-Ads)** | `downloader/` | `http://localhost:5175` | Local `yt-dlp` + FFmpeg media fetcher with format (`MP3`/`WAV`/`M4A`/`FLAC`/`MP4`) and quality/resolution selectors, saving directly into your auto-scanned `Desktop\Music` folder. |

---

## Key Features

### Practice Studio (`:5173`)
- **4 AI Separation Modes (RTX GPU Accelerated with FP16 Tensor Cores):**
  - **Ultra Deep (14 Stems):** 5-stage cascade (`BS-Roformer-SW` + `Mel-Band De-Reverb` + `Mel-Band Karaoke` + `MDX23C DrumSep` + `VR Wind`) → *Lead Vocals (Dry), Backing Vocals, Vocal FX, Kick, Snare, Hi-Hat, Toms, Ride, Crash, Bass, Guitar, Piano, Wind/Brass, Synth/Other*.
  - **Pro 7-Stem:** `BS-Roformer-SW` + `Mel-Band De-Reverb` → *Lead Vocals (Dry), Vocal FX, Drums, Bass, Guitar, Piano, Other*.
  - **6-Stem Fast:** Meta Demucs v4 (`htdemucs_6s`).
  - **4-Stem:** Meta Demucs v4 (`htdemucs`).
- **Sample-Accurate Web Audio Engine:** Single `AudioContext` master clock with click-free `GainNode` ramping, gapless A–B loop handles, speed control (`0.5× – 1.25×`), and FFmpeg stem trim/mixdown export (`.mp3` / `.wav`).
- **Studio UX:** Full-screen `100vh` layout, collapsible sidebar (`Ctrl + B`) with auto-docking right-side Stem Mixer, expandable **Recent Sessions** (with model badges & session delete), auto-scanned **`Desktop\Music`** & **`Downloads`** folders with drag-and-drop, Hold & Pick Model modal, **24 categorized Practice Presets**, and **Customize UI** (5 accent themes, density, layout, custom scan folders).

### Production Workshop (`:5174`)
- **57+ Instruments (9 Categories):** Keyboards/Piano, Drums (TR-808, LinnDrum, CR-78, Synth Kit), Bass, Guitars, Strings & Choir, Brass, Woodwinds, Synths & Pads, Mallet & World.
- **Sequencing & Live Performance:** 16-step Drum Sequencer with beat presets, 4–8 bar Piano Roll, live virtual keyboard (mouse + QWERTY `A–K`), drum pads, 4 starter demo sessions, Save/Load JSON, and `.wav` master export.

---

## System Requirements

| Requirement | Minimum / Recommended |
|---|---|
| **OS** | Windows 10 / 11 (64-bit) |
| **GPU** | NVIDIA RTX GPU with **6 GB+ VRAM** (tested on RTX 4050 Laptop GPU 6 GB with CUDA 12.4) |
| **Python** | Python **3.12** (with `venv` and `pip`) |
| **Node.js** | Node.js **20+** (tested on v24.x) |
| **FFmpeg** | `ffmpeg` & `ffprobe` installed and available on system `PATH` |
| **Disk Space** | ~6–8 GB (PyTorch CUDA + cached AI model checkpoints) |

---

## Installation & Setup

### 1. Clone the Repository
```powershell
git clone <YOUR_REPO_URL>
cd bandlab
```

### 2. Backend Setup (Python 3.12 + PyTorch CUDA + AI Models)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install "torch==2.6.0+cu124" "torchaudio==2.6.0+cu124" "torchvision==0.21.0+cu124" --index-url https://download.pytorch.org/whl/cu124
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -U "yt-dlp[default]"
cd ..
```
*(Pretrained AI model checkpoints are downloaded automatically on first run and cached locally in `backend/models_cache/`.)*

### 3. Frontend & Workshop Setup
```powershell
cd frontend
npm install
cd ..\workshop
npm install
cd ..
```

---

## Running the Suite

### Option A — 1-Click Windows Launcher (Recommended)
Double-click **`start.bat`** in the project root. It launches all 4 local services and opens the apps in your browser:
- Backend API: `http://127.0.0.1:8000`
- Practice Studio: `http://localhost:5173`
- Production Workshop: `http://localhost:5174`
- Media Downloader: `http://localhost:5175`

### Option B — Manual Launch (Separate Terminals)
```powershell
# Terminal 1 — Backend API (:8000)
cd backend && .\.venv\Scripts\uvicorn.exe main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Practice Studio (:5173)
cd frontend && npm run dev

# Terminal 3 — Production Workshop (:5174)
cd workshop && npm run dev

# Terminal 4 — Media Downloader (:5175)
cd downloader && ..\backend\.venv\Scripts\uvicorn.exe main:app --host 127.0.0.1 --port 5175
```

---

## Project Structure

```text
bandlab/
├── backend/              # FastAPI + FFmpeg + Demucs + RoFormer / DrumSep GPU pipeline
├── frontend/             # Practice Studio UI (React + TypeScript + Vite + Web Audio API)
├── workshop/             # Music Production DAW (React + TypeScript + Tone.js + smplr)
├── downloader/           # Zero-Ads Media Downloader (FastAPI + yt-dlp + FFmpeg)
├── start.bat             # 1-click launcher for all 4 local services
├── AGENTS.md             # Shared API contract & engineering rules
├── LICENSE               # All Rights Reserved proprietary license
└── TERMS_AND_POLICY.md   # Terms of Use, Anti-Resale & Legal Enforcement Policy
```

---

## Legal & Usage Notice

This software is **Proprietary — All Rights Reserved** and strictly restricted to **personal, non-commercial educational and music practice use**. Commercial resale, unauthorized redistribution, copying/cloning for sale, or distributing modified copies without prior written permission from the author is **strictly prohibited** and subject to legal action.

Please read **[LICENSE](./LICENSE)** and **[TERMS_AND_POLICY.md](./TERMS_AND_POLICY.md)** before using or viewing this repository.
