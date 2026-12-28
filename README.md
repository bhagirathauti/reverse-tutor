# ReverseTutor

> **The AI that learns from you.** Teach a simulated beginner, face adaptive cross-questions across 6 strategies, and receive an evidence-grounded assessment trail.

Built for the **Sarvam AI Year-End Hackathon 2026 — Learn a New Skill** track.

## Sarvam AI Stack
| Capability | Model ID | Role in ReverseTutor |
| --- | --- | --- |
| Speech-to-Text | `saaras:v4` | Code-mixed EN/HI/MR input with topic `keyterms` boosting |
| Extraction, Judge & Report | `sarvam-105b` | Atomic claim extraction, reference-grounded verdicts, contradiction detection, report synthesis |
| AI Beginner Agent | `sarvam-105b-conversations` | Low-latency, reference-blinded follow-up questions |
| Text-to-Speech | `bulbul:v4-flash` (`bulbul:v3` fallback) | Persona voices for EN, HI, and MR spoken questions |
| Translation | `sarvam-translate:v1` | Optional EN/HI/MR translation of the final assessment report |
| Document AI *(stretch)* | `sarvam-vision-v1` | Optional PDF/notes markdown extraction (`POST /api/topics/extract-doc`) |

## Quick Start

```powershell
# 1. Configure API key (if not already done)
Copy-Item d:\ReverseTutor\.env.example d:\ReverseTutor\.env
# Add your SARVAM_API_KEY in d:\ReverseTutor\.env

# 2. Launch backend (:8000) and frontend (:5173) together
.\start_dev.ps1
```

Then open **http://localhost:5173**.

## Verification & Evaluation Commands

```powershell
cd d:\ReverseTutor\backend

# Offline unit & pipeline safety tests (7 tests)
.\.venv\Scripts\python.exe -m unittest tests\test_phase1_core.py -v

# Live Sarvam AI smoke test
.\.venv\Scripts\python.exe scripts\smoke_test.py

# Live 2-turn pipeline check
.\.venv\Scripts\python.exe scripts\live_e2e_check.py

# Phase 5 comparative evaluation (Baseline A vs B vs Proposed)
.\.venv\Scripts\python.exe eval\run_eval.py
```

## Phase 5 Observed Pilot Results (`n = 6` scripts, `16` turns)

| System | Misconception P | R | F1 | Coverage | Answer-Leak ↓ | Grounding ↑ | Contradiction | Cross-Lang ↑ | Latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: |
| Baseline A (Conv. Tutor) | 1.000 | 0.200 | 0.333 | 0.139 | 0.812 | 0.000 | 0/1 | n/a | 435 ms |
| Baseline B (Prompt Beginner) | 1.000 | 0.200 | 0.333 | 0.071 | 0.000 | 0.000 | 0/1 | 0.000 | 272 ms |
| **Proposed (ReverseTutor)** | **0.909** | **1.000** | **0.952** | **0.476** | **0.062** | **0.909** | **1/1** | **0.778** | 1,733 ms |

See [eval_summary.md](backend/eval/results/eval_summary.md) for methodology and caveats, and [DEMO_SCRIPT.md](DEMO_SCRIPT.md) for the live pitch walkthrough.

## Layout
```text
ReverseTutor/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI routes (sessions, STT, TTS, translate, replay, doc-AI)
│   │   ├── config.py            # Env & Sarvam model IDs
│   │   ├── schemas.py           # Strict Pydantic v2 contracts
│   │   ├── sarvam_client.py     # Async Sarvam SDK wrapper
│   │   ├── pipeline/            # extractor, judge, graph, selector, beginner, report, orchestrator, doc_extractor
│   │   └── baselines/           # Baseline A (conv tutor) & Baseline B (prompt-only beginner)
│   ├── data/
│   │   ├── topics/              # database_indexing.json & http_caching.json
│   │   └── demo_replay.json     # Real pre-recorded backup demo session
│   ├── eval/                    # Labeled dataset, run_eval.py, results/
│   └── tests/                   # Offline unit & safety tests
├── frontend/                    # React + Vite + TS (chat + live SVG graph + voice + report)
├── DEMO_SCRIPT.md               # 2-3 min pitch walkthrough
└── start_dev.ps1                # One-command dev launcher
```
