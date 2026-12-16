# FINTRIX M5 — Phase 2: Hybrid Voice Architecture Assessment & Proposal

> **Status:** Assessment & Proposal Only (Not Implemented).  
> **Strict Boundary:** Current `voice/` implementation uses browser Web Speech API & SpeechSynthesis only. No offline models or dependencies have been downloaded or added.

---

## 1. Epistemic Classification (Verified vs. Documentation-Based vs. Untested)

| Category | Items |
|---|---|
| **1. Verified Capabilities** | - `voice/` ESM module (`listen`, `speak`, `stopListening`, `stopSpeaking`, `codeSwitch.js`) implemented and verified in Node `v24.16.0` across **27 automated unit tests** (`voice/voice.test.mjs`, 27/27 passing with deterministic Web Speech API / SpeechSynthesis mocks).<br>- Verified language mapping (`en`→`en-IN`, `te`→`te-IN`, `hi`→`hi-IN`, `ta`→`ta-IN`), `maxAlternatives=5` mixed-script candidate selection, exact `rawTranscript` preservation, opt-in financial term suggestion guardrails (never mutating names/places/amounts/dates/IDs), STT concurrency/stop-settlement safety, permission-denial handling, empty-transcript handling, typed-input preservation, closest-voice selection, missing-voice rejection (`possible: false`, `keepTextVisible: true`), and playback cancellation. |
| **2. Documentation-Based Expectations** | - **Web Speech API (`SpeechRecognition`):** Supported on Windows Chrome, Windows Edge, and Android Chrome over HTTPS/`localhost`; streams audio to browser vendor cloud servers by default (Google for Chrome, Microsoft/Azure for Edge). On Android Chrome, offline `SpeechRecognition` is **not reliably available** across devices or regional languages (requires OS-downloaded Google speech packs and browser support for `processLocally` / local speech packs).<br>- **Web `SpeechSynthesis`:** Supported on all three target browsers; Windows Edge adds cloud-backed `"Microsoft ... Online (Natural)"` voices alongside local Windows SAPI/WinRT voices; Android Chrome uses the OS TTS engine (Google Speech Services).<br>- **Vosk (`alphacephei.com`):** Official small models exist for `en-in` (36 MB), `hi` (42 MB), and `te` (`vosk-model-small-te-0.42`, 58 MB), with ~300–400 MB WASM runtime RAM. Critically, **`vosk-model-small-te-0.42` has a published 87.9% WER on the Fleurs test dataset**, and **no official pre-compiled Tamil (`ta`) model** is hosted on Alpha Cephei's main catalog.<br>- **whisper.cpp WASM:** Multilingual `tiny` (~75 MiB / ~31 MiB `q5_1`, ~273 MB RAM), `base` (~142 MiB / ~57 MiB `q5_1`, ~388 MB RAM), `small` (~466 MiB / ~180–200 MiB `q5_1`, ~852 MB RAM); multi-threaded WASM requires `SharedArrayBuffer` with COOP/COEP headers. Mobile memory/RTF behavior on Android devices is unverified on target hardware.<br>- **Piper TTS (`rhasspy/piper-voices` ONNX/WASM):** `medium` quality models (~60–75 MB `.onnx` + `.onnx.json`) exist for `hi_IN` (`pratham`, `priyamvada`, `rohan`), `te_IN` (`maya`, `padmavathi`, `venkatesh`), `ta_IN` (`google`), plus `en_US`/`en_GB` (no official `en_IN` in `rhasspy/piper-voices`). |
| **3. Untested Assumptions** | - Live microphone recognition accuracy for code-mixed Hyderabad financial queries (e.g. `"రవి కుమార్ గారి SIP వివరాలు చెప్పండి"`) on this specific Windows laptop and target Android phones (no live browser/microphone tests or physical Android hardware tests were executed).<br>- Real-world Android WASM inference latency (RTF), thermal throttling, and OOM stability of `whisper.cpp` (`base`/`small`) or `Piper` ONNX on budget Android phones (2–4 GB RAM) — **all mobile Whisper.cpp WASM memory and performance estimates are documentation-based projections, unverified on target devices**.<br>- Exact regional TTS voice availability on end-user Windows laptops without manual Windows Speech language pack installation, and intelligibility of Piper `te_IN`/`ta_IN`/`hi_IN` voices on FINTRIX mixed-script output (e.g. `"SIP"`, `"₹5,000"`). |

---

## 2. Recommended Hybrid Architecture

Preserve the existing public M5 ↔ M2 contract (`listen`, `speak`, `stopListening`, `stopSpeaking`) and keep **STT** and **TTS** strictly decoupled behind clean engine interfaces:

```text
M2 React UI (frontend/)
  │
  │  listen(language, options)
  │  speak(text, language, options)
  │  stopListening() / stopSpeaking()
  ▼
M5 Voice Facade (voice/index.js) + Capability & Mode Policy
  ├── Mode: 'online' (default) | 'offline' | 'auto-fallback' (explicit UI badge)
  │
  ├── STT Engine Interface (listen / stop / cancel / isSupported)
  │     ├── BrowserOnlineSttEngine   (current: Web Speech API)
  │     └── FutureOfflineSttEngine   (lazy-loaded Web Worker: Whisper WASM or Hybrid Vosk/Whisper)
  │
  └── TTS Engine Interface (speak / stop / getVoices / isSupported)
        ├── BrowserSystemTtsEngine   (current: SpeechSynthesis API)
        └── FutureOfflineTtsEngine   (lazy-loaded Web Worker: Piper ONNX/WASM)
```

### Key Design Rules
1. **Explicit Voice Mode (`online` vs. `offline`):** The UI displays whether voice is running in *Cloud Browser Voice* mode or *On-Device Offline Voice* mode, plus a one-click toggle and clear model-download prompt (never silently download 60–400 MB over mobile data).
2. **Never Silently Stream Audio to Cloud in Offline Mode:** If the user selects `offline` mode and the local model is unavailable or fails, **do not silently fall back to cloud `SpeechRecognition`**. Fall back to **typed text input** and inform the user clearly.
3. **Never Claim Offline Financial Intelligence:** Offline STT/TTS only converts speech ↔ text locally. Customer lookups, Gemini intent parsing, Evidence Capsule, and Financial Safety Engine still require the M3 FastAPI backend (`POST /api/ask`) and network connectivity (or M3's server-side deterministic fallback when Gemini quota is exhausted).
4. **Separate Engine Selection for STT vs. TTS:** For example, an agent on Windows Edge might use *Online Browser STT* + *Local Windows TTS*, or *Offline Whisper/Vosk STT* + *Browser OS TTS* without forcing both halves onto the same engine.

---

## 3. STT & TTS Engine Comparison

### 3.1 Speech-to-Text (STT) Engines

| Criterion | Browser Web Speech API (`SpeechRecognition`) | `whisper.cpp` (WASM in Web Worker) | `vosk-browser` (Kaldi WASM in Web Worker) |
|---|---|---|---|
| **Execution** | Browser vendor cloud (default); optional `processLocally` where supported | 100% client-side in browser WASM | 100% client-side in browser WASM |
| **App Download Size** | 0 MB | `tiny-q5_1`: ~31 MiB; `base-q5_1`: ~57 MiB; `small-q5_1`: ~180–200 MiB (unquantized: 75 / 142 / 466 MiB) | `en-in`: 36 MB; `hi`: 42 MB; `te`: 58 MB (`vosk-model-small-te-0.42`, **87.9% Fleurs WER**); `ta`: **no official model** |
| **Runtime RAM** | Negligible in JS | ~273 MB (`tiny`), ~388 MB (`base`), ~852 MB (`small`) — *doc estimate; unverified on target Android devices* | ~300–400 MB per loaded model |
| **Code-Mixing (`te`/`hi`/`ta` + `en` terms like "SIP")** | **Limited in browser API:** `SpeechRecognition.lang` accepts only 1 locale; Chrome often transliterates English loanwords into Indic script. M5 inspects `maxAlternatives=5` (where supported; Android Chrome often returns only 1) and offers conservative opt-in financial term suggestions without modifying names/numbers/dates. | Moderate–Good on `small`+; weak on `tiny`/`base` for Dravidian scripts | Weak (monolingual acoustic/vocab models) |
| **Required HTTP Headers** | HTTPS / `localhost` | COOP (`same-origin`) + COEP (`require-corp`) for multi-threaded `SharedArrayBuffer` | Standard HTTPS (Web Worker; IndexedDB cache) |
| **Telugu & Tamil Support** | Supported via Google/Microsoft cloud backends (untested here) | Multilingual models support `te`/`ta`, but `tiny`/`base` suffer high error rates | Official `te` (58 MB, **87.9% Fleurs WER**); **missing official `ta` model** |

### 3.2 Text-to-Speech (TTS) Engines

| Criterion | Browser `SpeechSynthesis` API | Piper TTS (ONNX Runtime Web WASM) | eSpeak-NG (WASM) |
|---|---|---|---|
| **Execution** | OS local voices or browser cloud voices (e.g. Edge Natural) | 100% client-side neural VITS in WASM | 100% client-side formant synthesis in WASM |
| **Download Size** | 0 MB (user may need OS language pack) | ~60–75 MB per `medium` voice + WASM runtime (~15–25 MB) | ~5–10 MB total |
| **Supported FINTRIX Languages** | `en`, `hi`, `te`, `ta` (depends on OS/browser packs) | `hi_IN` (`pratham`, `priyamvada`, `rohan`), `te_IN` (`maya`, `padmavathi`, `venkatesh`), `ta_IN` (`google`), `en_US`/`en_GB` (no `en_IN`) | All 4 (`en`, `hi`, `te`, `ta`) |
| **Voice Naturalness** | High for cloud/Natural voices; moderate for OS local voices | High (22.05 kHz neural speech) | Low (robotic; unsuitable for client-facing audio, okay as last-resort alert) |
| **Latency** | Instant (local) or ~200–600 ms (cloud stream) | ~3–5× faster than real-time on modern CPUs (slower on budget mobile) | Sub-50 ms |

---

## 4. Target Device & Browser Compatibility Matrix

| Browser / Device | Online STT (`SpeechRecognition`) | Online / OS TTS (`SpeechSynthesis`) | Offline WASM (`whisper.cpp` / `Piper`) Feasibility |
|---|---|---|---|
| **Windows Laptop — Chrome** | Supported via `webkitSpeechRecognition` (Google cloud; requires network & HTTPS/`localhost`). | Supported; exposes Windows SAPI/OneCore voices + Google cloud voices (often `en-*` & `hi-IN`; `te-IN`/`ta-IN` may require Windows Speech packs or be missing). | **Feasible:** 8+ GB laptop RAM handles `base`/`small` Whisper + Piper WASM easily when COOP/COEP headers are enabled. |
| **Windows Laptop — Edge** | Supported via `SpeechRecognition` / `webkitSpeechRecognition` (Microsoft speech backend; newer builds support on-device packs where installed). | Supported; exposes Windows local voices plus `"Microsoft ... Online (Natural)"` cloud voices for `en-IN`, `hi-IN`, `te-IN`, `ta-IN` when online. | **Feasible:** Same Chromium WASM/SIMD & `SharedArrayBuffer` support as Chrome. |
| **Android Phone — Chrome** | Supported via Google Voice Typing / Play Services speech backend (requires mic permission & network; offline `SpeechRecognition` is not reliably available across Android devices or regional languages without OS packs and browser `processLocally` support). | Supported; delegates to Android system TTS (Google Speech Services supports downloading `en-IN`, `hi-IN`, `te-IN`, `ta-IN` offline packs at OS level). | **Constrained (Unverified on Hardware):** Documentation estimates indicate budget Android phones (2–4 GB RAM) risk tab OOM crashes with `small` Whisper (~852 MB RAM) and thermal throttling; `tiny`/`base` + cached Piper (`medium`) memory and RTF have not been measured on target Android hardware. |

---

## 5. Language-by-Language Assessment

| Language | Code | Online Browser STT/TTS Expectation | Offline Whisper WASM (`tiny`/`base`/`small`) | Offline Vosk (`vosk-browser`) | Offline Piper TTS (ONNX/WASM) |
|---|---|---|---|---|---|
| **English (India)** | `en-IN` | Best overall support across Chrome, Edge, Android Chrome. | `tiny`/`base` viable; recognizes Indian accents reasonably. | `vosk-model-small-en-in-0.4` (**36 MB**) official. | `en_GB` / `en_US` official (`medium` ~60–75 MB); no `en_IN`. |
| **Hindi** | `hi-IN` | Strong support on Android Chrome and Edge Natural voices; Chrome desktop varies by OS voice pack for TTS. | `base-q5_1` (~57 MiB) usable; `small` better for names/numbers. | `vosk-model-small-hi-0.22` (**42 MB**) official. | Official `hi_IN` voices (`pratham`, `priyamvada`, `rohan`, ~60–75 MB). |
| **Telugu** | `te-IN` | Good cloud STT on Android/Chrome/Edge; desktop TTS often unavailable offline unless Edge Natural (online) or Windows Telugu pack is installed. | `tiny`/`base` suffer high script/token errors; requires `small`+ (~180–466 MiB). | `vosk-model-small-te-0.42` (**58 MB**) official, but **87.9% published Fleurs WER** makes open queries unreliable. | `te_IN` voices (`maya`, `padmavathi`, `venkatesh`, `medium` ~60–75 MB) in `rhasspy/piper-voices`. |
| **Tamil** | `ta-IN` | Good cloud STT on Android/Chrome/Edge; desktop TTS often unavailable offline unless Edge Natural (online) or Windows Tamil pack is installed. | `tiny`/`base` suffer high script/token errors; requires `small`+ (~180–466 MiB). | **No official Alpha Cephei model** (major blocker for Vosk-only offline). | `ta_IN-google-medium` (~60–75 MB, 40-speaker) available in `rhasspy/piper-voices`. |

---

## 6. Resource, Storage, Latency & Privacy Summary

- **Storage per Offline Language (if all 4 languages cached in IndexedDB/OPFS):**
  - *Single Whisper `base-q5_1` (~57 MiB) or `small-q5_1` (~180–200 MiB)* covers all 4 STT languages, **plus** 4 Piper `medium` TTS voices (`~65 MB × 4 ≈ 260 MB`) + WASM runtimes (~20–30 MB) = **~340–490 MB** browser persistent storage (`navigator.storage.persist()` recommended so mobile Chrome doesn't evict cache).
- **RAM & CPU:**
  - Never load STT and TTS WASM models simultaneously on budget Android phones; unload or run sequentially in dedicated Web Workers, or fall back to Android OS `SpeechSynthesis` (0 MB app RAM!) whenever system TTS voices are already installed.
- **Latency (Documentation-Based Estimates):**
  - Online browser STT/TTS: ~300–1000 ms round-trip depending on network.
  - Whisper `base-q5_1` WASM (5-second voice query): ~1–3 s on modern Windows laptop CPU; ~3–8+ s on mid/budget Android CPU (untested on target phones).
- **Privacy & Financial Compliance (`ARCHITECTURE.md`):**
  - Online `SpeechRecognition` sends raw mic audio to Google/Microsoft cloud servers; display a clear indicator (`"Cloud Voice Active"`) and let agents switch to typed input or future offline mode for sensitive client names.
  - Never persist raw audio recordings in `localStorage`, IndexedDB, or M3 audit logs.
  - Keep editable transcript confirmation mandatory — never auto-submit STT output from any engine (online or offline).

---

## 7. Recommendation & Unresolved Questions

**Recommended Future Path (Phased):**
1. **Now (Hackathon / Prototype):** Use the implemented Browser Web Speech API (`voice/`) with `maxAlternatives=5` mixed-script selection, opt-in financial term suggestions (preserving `rawTranscript`), explicit typed fallback, and Android OS TTS voice packs (`SpeechSynthesis`).
2. **Next — Server-Proxied Code-Switch STT (If M3 Integration Is Approved):** For true open-vocabulary Tamil-English, Telugu-English, and Hindi-English code-switching, add a `MediaRecorder` STT engine behind `listen(language)` posting audio to an M3 FastAPI proxy (`POST /api/voice/transcribe`) backed by a code-mix-trained ASR (e.g., Sarvam AI `Saaras` `codemix`, AI4Bharat `IndicWhisper`, or Google Cloud STT v2), keeping all API keys server-only.
3. **Next — Offline Voice (If Approved):**
   - For **Offline TTS**, prefer **OS-installed system voices first** (`SpeechSynthesis`), and add **Piper TTS ONNX/WASM** as an opt-in per-language download (`~60–75 MB` each) only when the OS lacks that language voice.
   - For **Offline STT**, evaluate **`whisper.cpp` WASM (`base-q5_1` / `small-q5_1`)** over Vosk because Vosk lacks an official Tamil (`ta`) model, its Telugu small model has a published **87.9% Fleurs WER**, and monolingual Vosk models cannot handle English+Telugu/Hindi code-mixing (`"Ravi Kumar గారి SIP"`). Alternatively, check browser native `SpeechRecognition.processLocally` support in target Chrome/Edge versions before bundling 200+ MB WASM payloads.

**Unresolved Questions Requiring Device Testing Before Offline Implementation:**
1. Which exact Android RAM tier (e.g., 3 GB vs. 6+ GB) do target small-town agents use?
2. Does COOP/COEP (`same-origin` / `require-corp`) conflict with any external assets or M2/M3 hosting setup?
3. What is the measured Word Error Rate (WER) of `whisper.cpp` `base-q5_1` vs. `small-q5_1` on Telugu and Tamil financial terms (`SIP`, `Medchal`, `Warangal`, rupee amounts)?
