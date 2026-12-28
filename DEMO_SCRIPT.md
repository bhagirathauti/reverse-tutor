# ReverseTutor — 2–3 Minute Live Demo Script

> **Venue backup rule:** If Wi-Fi or API latency hiccups, click **Load backup demo** in the left rail to open a real pre-recorded 4-turn *Database Indexing* session with live graph states, contradiction record, and cited report.

---

## Setup (before going on stage)
1. Run `.\start_dev.ps1` in `d:\ReverseTutor` (starts FastAPI on `:8000` and Vite on `:5173`).
2. Confirm top bar shows green **`Sarvam Live · sarvam-105b`**.
3. Keep **Judge Lens** **ON** (shows cross-questioning strategy badge, inline verdicts, and per-stage latency chips).
4. Keep **Voice** **ON** (`bulbul:v4-flash` spoken beginner replies) and **Auto-send** **OFF** (lets you show the clean editable `saaras:v4` transcript).

---

## Beat-by-Beat Flow

### 0:00 – 0:25 | The Hook
> *"Every AI tutor explains things TO you. ReverseTutor flips the roles: **you teach a curious AI beginner**. Underneath the conversation sits an evidence-grounded knowledge judge and evolving concept graph."*

### 0:25 – 0:55 | Turn 1 — Accurate Opening (English or Voice)
Select **Database Indexing** → **Start teaching session**.
Speak (via mic / `saaras:v4`) or paste:
> *"An index helps a database retrieve records faster without scanning the entire table."*

**Point out on screen:**
- `core_purpose` turns **green (Supported)** citing `db_ref_01`.
- AI beginner asks a **non-leading** follow-up (`counterexample` or `clarification`) — **zero answer leak**!
- Total turn latency chip: **~1.5–1.9 s** (`extract` + `judge` + `beginner`).

### 0:55 – 1:35 | Turn 2 & 3 — Misconception + Contradiction (Code-Mixed or EN)
- **Turn 2 (accurate write trade-off):**
  > *"Indexes take extra disk space, and every INSERT or UPDATE on an indexed column also updates the index, which slows writes down."*
- **Turn 3 (intentional contradiction + misconception):**
  > *"Actually, updates never touch indexes at all so adding ten indexes has zero write cost."*

**Point out on screen:**
- Graph node `write_tradeoff` flips **purple (Contradicted)**!
- AI beginner immediately switches to **`Contradiction check`** and quotes both turns back to you without lecturing.
- Click the `write_tradeoff` node on the right to show verbatim quotes + `db_ref_03`.

### 1:35 – 2:10 | Code-Mixed Hindi/Marathi Turn + End Report
Optionally try one Hinglish turn (or switch language before starting a quick demo):
> *"Boolean columns jinmein sirf do values hoti hain wo standard B-tree index ke liye best hote hain."*

Click **End & Assess**:
- Show the **Evidence-Grounded Report**: coverage counts (no invented fake percentage scores!), Strengths, Misconceptions, side-by-side **Contradictions**, **Full Evidence Trail**, and **Recommended Revision**.
- Click **`HI`** or **`MR`** in the report language switcher to translate live via **`sarvam-translate:v1`** while keeping verbatim quotes & `ref_id`s intact!

### 2:10 – 2:40 | Real Evaluation Numbers (Closing Slide)
Show observed Phase 5 results (`n = 6` labeled EN/HI-EN/MR-EN scripts, `16` turns):
- **Misconception detection:** Proposed **`0.952 F1` (`1.000` recall, `0.909` precision)** vs. automated lower-bound baselines (`0.333 F1` — and qualitatively, the prompt-only beginner actually endorsed the false boolean-index claim as a *"strength"* in EN, HI, and MR!).
- **Answer-leak rate:** Conventional tutor leaked answers **`81.2%`** of turns vs. Proposed **`6.2%`**.
- **Citation grounding:** **`90.9%`** of flagged claims linked to exact `ref_id` + verbatim quote.
- **Contradictions:** **`1/1`** detected; **Cross-language consistency:** **`0.778`** (EN & HI-EN identical).
- **Honest trade-off:** Mean turn latency **`1.73 s`** vs. `272–435 ms` single-call baselines.
