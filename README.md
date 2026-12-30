# 🚀 FINTRIX

### Your Financial Office. Your Language. Every Action Accountable.

![Domain](https://img.shields.io/badge/Domain-Generative_AI-purple)
![Category](https://img.shields.io/badge/Category-FinTech-blue)
![Status](https://img.shields.io/badge/Status-In_Development-orange)
![Team](https://img.shields.io/badge/Team-CIPHERS-green)

---

## 📌 Project Overview

| Particular | Details |
|---|---|
| Project Name | FINTRIX |
| Team Name | CIPHERS |
| Hackathon | CMR HACKFEST 4.0 |
| Location | Hyderabad, Telangana |
| Problem Statement | PS 17 |
| Domain | Generative AI |
| Category | Software |
| Team Size | 5 Members |
| Platform | Web Application + Mobile PWA |
| AI Model | Google Gemini API |

---

## 🎯 Problem Statement

Develop a multilingual AI voice assistant that helps small-town mutual fund distributors and insurance agents manage client information using a mock database.

The system should:

- Answer client-related questions in regional languages or Hindi.
- Generate personalised follow-up messages.
- Manage customer information efficiently.
- Refuse unsupported financial product recommendations.
- Prevent unsuitable financial product recommendations.

---

## ❗ Existing Problems

| Problem | Impact |
|---|---|
| Manual customer management | Time-consuming operations |
| Scattered financial records | Difficult information retrieval |
| Language barriers | Communication difficulties |
| Missed follow-ups | Poor customer service |
| Forgotten commitments | Reduced customer satisfaction |
| Unsupported financial claims | Financial misinformation |
| Duplicate customer names | Incorrect customer identification |

---

## 💡 Proposed Solution

FINTRIX is a multilingual, voice-first AI assistant designed to simplify financial office operations for small-town distributors and insurance agents.

### Core Features

- 🎙️ Multilingual Voice Assistant
- 👥 Customer Management
- 💰 Mutual Fund and SIP Tracking
- 🛡️ Insurance Policy Management
- 📅 Follow-up and Reminders
- 💬 Personalised Message Generation
- 📊 Financial Dashboard
- 🔍 Evidence-Based AI Responses
- 🔐 Financial Safety Validation
- 📝 Conversation and Commitment Tracking
- ✅ Human Approval System
- 📱 Mobile Responsive Interface

---

## 👥 Target Users

| Primary Users | Secondary Users | Beneficiaries |
|---|---|---|
| Mutual Fund Distributors | Agency Owners | Investors |
| Insurance Agents | Office Assistants | Policyholders |
| Financial Distributors | Relationship Managers | Senior Citizens |
| Small Financial Agencies | Administrative Staff | Rural Customers |

---

## 🏗️ System Architecture

```mermaid
flowchart TD

    A["Financial Agent"] --> B["Web and Mobile Interface"]

    B --> C["Voice Input"]
    B --> D["Text Input"]

    C --> E["Speech Recognition"]

    E --> F["FastAPI Backend"]
    D --> F

    F --> G["Authentication and Permissions"]

    G --> H["Gemini AI Engine"]

    H --> I["Intent Detection"]
    H --> J["Entity Extraction"]

    I --> K["Authorised Data Retrieval"]
    J --> K

    K --> L[("Financial Database")]

    L --> M["Evidence Verification"]

    M --> N["Financial Safety Engine"]

    N --> O{"Safe Request?"}

    O -->|Yes| P["Generate Response"]
    O -->|No| Q["Explainable Refusal"]

    P --> R["Output Validation"]

    R --> S["Multilingual Response"]
    Q --> S

    S --> T["Text Output"]
    S --> U["Voice Output"]

    style A fill:#2563eb,color:#fff
    style H fill:#7c3aed,color:#fff
    style L fill:#0891b2,color:#fff
    style N fill:#ea580c,color:#fff
    style Q fill:#dc2626,color:#fff
    style S fill:#16a34a,color:#fff
```

---

## 🔄 Application Workflow

```mermaid
flowchart TD

    A["Agent Login"] --> B["Dashboard"]
    B --> C["Ask Financial Assistant"]
    C --> D["Understand User Request"]
    D --> E["Identify Customer"]
    E --> F["Retrieve Customer Records"]
    F --> G["Validate Financial Information"]
    G --> H["Generate Answer"]
    H --> I{"Action Required?"}
    I -->|No| J["Display Verified Response"]
    I -->|Yes| K["Request Human Approval"]
    K --> L["Create Follow-up or Task"]
    L --> M["Save Activity History"]
```

---

## ✨ Key Innovations

| Innovation | Functionality |
|---|---|
| Evidence Capsule | Links AI answers to verified database records |
| Commitment Ledger | Converts conversations into trackable tasks |
| Action Safety Envelope | Validates permissions, consent and approvals |
| Conflict Resolver | Detects duplicate clients and conflicting information |
| Explainable Refusal Gate | Rejects unsafe financial requests with clear reasons |

---

## 🌐 Multilingual Support

| Language | Priority |
|---|---|
| Telugu | Supported (`te` / `te-IN`) |
| Hindi | Supported (`hi` / `hi-IN`) |
| English | Supported (`en` / `en-IN`) |
| Tamil | Supported (`ta` / `ta-IN`) |
| Urdu | Future Scope |
| Kannada | Future Scope |

### Language Capabilities

- Voice-to-text conversion
- Text-to-voice conversion
- Regional-language responses
- Cross-language message generation
- Code-mixed language understanding
- Language selection
- Editable voice transcripts

---

## 🛠️ Technology Stack

| Layer | Technology |
|---|---|
| AI Development Platform | Google Antigravity |
| Frontend | React + Vite |
| Styling | Custom CSS Design System (Warm Bharat Fintech light/dark themes) |
| UI Components | Custom Accessible React Components |
| Backend | Python FastAPI |
| Artificial Intelligence | Google Gemini API (`gemini-2.5-flash` default) |
| Database | SQLite |
| Future Database | PostgreSQL |
| Speech Recognition | Web Speech API (primary/fallback) + MediaRecorder → M3 Sarvam `saaras:v4` ASR (opt-in) |
| Text-to-Speech | Browser Speech Synthesis |
| Authentication | JWT |
| Data Validation | Pydantic |
| Financial Safety | Python Rule Engine |
| API Testing | Postman |
| Version Control | Git and GitHub |
| Mobile Support | Progressive Web Application |

---

# 👨‍💻 Team Architecture

```mermaid
flowchart TD

    A["FINTRIX"] --> B["Application Development"]
    A --> C["AI Intelligence"]

    B --> D["M2 - Frontend"]
    B --> E["M3 - Backend"]
    B --> F["M4 - Database"]

    C --> G["M1 - AI Engine"]
    C --> H["M5 - Voice AI"]

    D <--> E
    E <--> F
    E <--> G
    D <--> H
    H <--> G

    style A fill:#2563eb,color:#fff
    style B fill:#0891b2,color:#fff
    style C fill:#7c3aed,color:#fff
    style E fill:#16a34a,color:#fff
```

---

## 📂 Project Folder Structure

```text
FINTRIX/
│
├── ai_engine/       # M1 - AI Intelligence
│
├── frontend/        # M2 - User Interface
│
├── backend/         # M3 - Server and APIs
│
├── database/        # M4 - Data Management
│
├── voice/           # M5 - Voice Processing
│
└── README.md        # Project Documentation
```

---

## 🤝 Team Responsibility Overview

| Member | Role | Folder | Branch |
|---|---|---|---|
| M1 - Janani K | Team Lead and AI Engineer | ai_engine | feature/ai |
| M2 | Frontend Developer | frontend | frontend |
| M3 | Backend Developer | backend | feature/api |
| M4 | Database Developer | database | feature/data |
| M5 | Voice AI Developer | voice | feature/voice |

---

# 🟣 M1 — AI Engineer & Team Lead

**Member:** Janani K

**Working Folder:** `ai_engine/`

**Git Branch:** `feature/ai`

### Technologies

- Python
- Google Gemini API
- Prompt Engineering
- Structured JSON
- Python Rule Engine

### Responsibilities

- [ ] Gemini API integration
- [ ] AI chatbot development
- [ ] Natural language understanding
- [ ] Intent detection
- [ ] Entity extraction
- [ ] Context-aware conversations
- [ ] Personalised message generation
- [ ] Multilingual response generation
- [ ] Evidence Capsule
- [ ] Financial Safety Gate
- [ ] Conflict Resolver
- [ ] Unsupported recommendation detection
- [ ] Unsuitable recommendation detection
- [ ] AI output validation
- [ ] Overall project coordination

### Module Architecture

```mermaid
flowchart TD

    A["User Question"] --> B["Gemini API"]
    B --> C["Intent Detection"]
    C --> D["Entity Extraction"]
    D --> E["Request Authorised Records"]
    E --> F["Evidence Validation"]
    F --> G{"Financial Safety"}
    G -->|Safe| H["Generate Response"]
    G -->|Unsafe| I["Explain Refusal"]
    H --> J["Validate Output"]
    J --> K["Return JSON"]
    I --> K
```

### Related Members

| Member | Dependency |
|---|---|
| M3 | API integration |
| M4 | Customer data structure |
| M5 | Language and voice processing |

### Expected Output

```json
{
  "decision": "answer",
  "reply": "Ravi Kumar's monthly SIP is ₹5,000.",
  "evidence": ["C001.sip"],
  "draft": null
}
```

---

# 🔵 M2 — Frontend Developer

**Working Folder:** `frontend/`

**Git Branch:** `frontend`

### Technologies

- React
- Vite
- Custom CSS Design System (`frontend/src/styles.css`)
- JavaScript (ES Modules)
- REST API

### Responsibilities

- [ ] Login interface
- [ ] Dashboard
- [ ] Navigation menu
- [ ] Client directory
- [ ] Customer profile
- [ ] AI chatbot interface
- [ ] Voice assistant interface
- [ ] SIP management screen
- [ ] Insurance management screen
- [ ] Follow-up management screen
- [ ] Personalised message preview
- [ ] Evidence display
- [ ] Financial safety alerts
- [ ] Human approval interface
- [ ] Mobile responsiveness
- [ ] Backend API integration

### UI Architecture

```mermaid
flowchart TD

    A["Login"] --> B["Dashboard"]

    B --> C["AI Assistant"]
    B --> D["Client Management"]
    B --> E["Financial Records"]
    B --> F["Follow-ups"]

    C --> G["Voice and Text"]
    D --> H["Client Profile"]
    E --> I["Mutual Funds"]
    E --> J["Insurance"]
    F --> K["Tasks and Messages"]
```

### Related Members

| Member | Dependency |
|---|---|
| M3 | Backend API responses |
| M5 | Microphone and speech interface |

### Expected Output

- Professional financial dashboard
- Functional customer interface
- Responsive web application
- Mobile-friendly user experience

---

# 🟢 M3 — Backend Developer

**Working Folder:** `backend/`

**Git Branch:** `feature/api`

### Technologies

- Python
- FastAPI
- Pydantic
- JWT
- REST API
- Postman

### Responsibilities

- [ ] Backend server setup
- [ ] User authentication
- [ ] Login and session management
- [ ] REST API development
- [ ] Request and response validation
- [ ] Database integration
- [ ] AI engine integration
- [ ] Frontend integration
- [ ] Agent access control
- [ ] Customer data protection
- [ ] Follow-up API
- [ ] Human approval validation
- [ ] Action Safety Envelope
- [ ] Audit logging
- [ ] Error handling
- [ ] API documentation

### Backend Architecture

```mermaid
flowchart TD

    A["Frontend Request"] --> B["FastAPI Server"]
    B --> C["Authentication"]
    C --> D["Permission Check"]
    D --> E["Request Controller"]

    E --> F["AI Engine"]
    E --> G["Database"]
    E --> H["Task Management"]

    F --> I["Response Validation"]
    G --> I
    H --> I

    I --> J["JSON Response"]
```

### Proposed API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Server status |
| POST | `/api/login` | Agent authentication |
| GET | `/api/clients` | Retrieve customers |
| GET | `/api/clients/{id}` | Individual customer |
| POST | `/api/clients` | Add customer |
| PUT | `/api/clients/{id}` | Update customer |
| POST | `/api/ask` | AI interaction |
| GET | `/api/sip` | SIP records |
| GET | `/api/insurance` | Insurance records |
| POST | `/api/tasks` | Create approved task |
| GET | `/api/tasks` | Retrieve tasks |
| POST | `/api/messages/draft` | Generate message |
| GET | `/api/history` | Activity history |

### Related Members

| Member | Dependency |
|---|---|
| M1 | AI engine |
| M2 | Frontend communication |
| M4 | Database connection |
| M5 | Voice request integration |

### Expected Output

- Functional backend server
- Secure API communication
- Integrated application modules

---

# 🟠 M4 — Database Developer

**Working Folder:** `database/`

**Git Branch:** `feature/data`

### Technologies

- SQLite
- SQL
- Python
- JSON
- PostgreSQL (Future)

### Responsibilities

- [ ] Database schema design
- [ ] Table relationships
- [ ] Synthetic customer data generation
- [ ] Customer information management
- [ ] SIP records
- [ ] Insurance policy records
- [ ] Payment history
- [ ] Customer interaction history
- [ ] Risk profile management
- [ ] Follow-up management
- [ ] Commitment Ledger
- [ ] Customer consent records
- [ ] Duplicate customer identification
- [ ] Agent-specific data access
- [ ] Database query testing

### Database Architecture

```mermaid
erDiagram

    AGENT ||--o{ CLIENT : manages
    CLIENT ||--o{ SIP : owns
    CLIENT ||--o{ INSURANCE : holds
    CLIENT ||--o{ PAYMENT : makes
    CLIENT ||--o{ INTERACTION : has
    CLIENT ||--o{ FOLLOWUP : requires
    CLIENT ||--o{ COMMITMENT : records
    CLIENT ||--o{ MESSAGE : receives
    CLIENT ||--o| RISK_PROFILE : has
    CLIENT ||--o{ CONSENT : provides
    AGENT ||--o{ AUDIT_LOG : generates
```

### Required Database Tables

| Table | Purpose |
|---|---|
| agents | Agent information |
| clients | Customer details |
| sip_records | SIP information |
| insurance_policies | Insurance details |
| payments | Payment history |
| interactions | Previous conversations |
| followups | Scheduled activities |
| commitments | Customer and agent promises |
| risk_profiles | Customer risk preferences |
| consent | Communication permissions |
| messages | Generated message drafts |
| audit_logs | System activity history |

### Mock Data Requirements

| Record Type | Target |
|---|---:|
| Agents | 3 |
| Customers | 50–100 |
| SIP Records | 50 |
| Insurance Policies | 50 |
| Interaction Records | 100 |
| Follow-up Tasks | 30 |
| Duplicate Name Cases | 5 |
| Missing Information Cases | 10 |

### Related Members

| Member | Dependency |
|---|---|
| M1 | AI data requirements |
| M3 | Backend database queries |

### Expected Output

- Structured financial database
- Realistic synthetic customer records
- Accurate customer retrieval
- Working database relationships

---

# 🟡 M5 — Voice AI Developer

**Working Folder:** `voice/`

**Git Branch:** `feature/voice`

### Technologies

- JavaScript
- Web Speech API
- Speech Recognition
- Speech Synthesis
- Browser Microphone API

### Responsibilities

- [ ] Microphone integration
- [ ] Speech-to-text conversion
- [ ] Text-to-speech conversion
- [ ] Telugu voice support
- [ ] Hindi voice support
- [ ] Tamil voice support
- [ ] English voice support
- [ ] Regional language selection
- [ ] Code-mixed speech testing
- [ ] Voice start and stop controls
- [ ] Editable voice transcripts
- [ ] Microphone permission handling
- [ ] Browser compatibility testing
- [ ] Voice error handling
- [ ] Typed input fallback
- [ ] Mobile voice testing

### Voice Architecture

```mermaid
flowchart TD

    A["Microphone Input"] --> B["Speech Recognition"]
    B --> C["Language Processing"]
    C --> D["Editable Transcript"]
    D --> E["Frontend"]
    E --> F["Backend and Gemini"]
    F --> G["Generated Response"]
    G --> H["Speech Synthesis"]
    H --> I["Regional Voice Output"]
```

### Language Codes

| Language | Code | Status |
|---|---|---|
| Telugu | `te` / `te-IN` | Implemented (M1–M5 code; hardware device verification ongoing) |
| Hindi | `hi` / `hi-IN` | Implemented (M1–M5 code; hardware device verification ongoing) |
| English | `en` / `en-IN` | Implemented (M1–M5 code; hardware device verification ongoing) |
| Tamil | `ta` / `ta-IN` | Implemented (M1–M5 code; hardware device verification ongoing) |
| Urdu | `ur-IN` | Future Scope (not implemented end-to-end) |

### Hybrid Voice & Consent Pipeline

- **Browser STT Fallback (`SpeechRecognition`):** Captures `en-IN`, `te-IN`, `hi-IN`, and `ta-IN` directly in supported browsers into the editable composer without auto-submitting.
- **MediaRecorder + M3 Sarvam ASR (`POST /api/voice/transcribe`):** Captures bounded WebM/Ogg/MP4 audio (`<= 28s` UI default / `<= 30s`, `<= 5 MB` backend limit) for `saaras:v4` `mode="codemix"` transcription when `SARVAM_ENABLED=true`.
- **Fail-Closed Consent Gate:** Backend ASR requires **both** `voice_recording_consent` and `third_party_asr_consent` on the selected client (`403 voice_consent_required` otherwise, and revoking consent immediately blocks subsequent ASR calls).

Voice availability and live code-mixed recognition must be tested on each supported physical device with live credentials before claiming real-world device readiness.

### Related Members

| Member | Dependency |
|---|---|
| M1 | Multilingual AI responses |
| M2 | Voice assistant interface |
| M3 | Request processing |

### Expected Output

- Working voice interaction
- Regional-language speech support
- Voice input and spoken responses
- Reliable text fallback

---

# 🔗 Team Integration Workflow

```mermaid
sequenceDiagram

    participant UI as M2 Frontend
    participant V as M5 Voice
    participant B as M3 Backend
    participant D as M4 Database
    participant AI as M1 AI Engine

    UI->>V: Capture voice
    V-->>UI: Convert speech to text
    UI->>B: Submit question
    B->>AI: Identify intent
    AI-->>B: Return structured request
    B->>D: Retrieve authorised records
    D-->>B: Return customer data
    B->>AI: Generate verified response
    AI-->>B: Return validated answer
    B-->>UI: Display response and evidence
    UI->>V: Convert answer into speech
    V-->>UI: Voice output
```

---

## 📡 Common API Communication Format

### Frontend Request

```json
{
  "text": "What is Ravi Kumar's SIP amount in Medchal?",
  "language": "en"
}
```

### Database Response

```json
{
  "id": "C001",
  "name": "Ravi Kumar",
  "town": "Medchal",
  "sip": 5000,
  "sip_due": "2027-01-10",
  "risk": "low"
}
```

### AI Response

```json
{
  "decision": "answer",
  "reply": "Ravi Kumar's monthly SIP is ₹5,000.",
  "evidence": ["C001.sip"],
  "draft": null
}
```

### Financial Safety Response

```json
{
  "decision": "refuse",
  "reply": "The requested guaranteed return is unsupported.",
  "evidence": [],
  "draft": null
}
```

---

## 🛡️ AI Decision-Making System

| Decision | Condition |
|---|---|
| ANSWER | Verified information available |
| CLARIFY | Multiple customers or ambiguous request |
| REFUSE | Unsupported or unsuitable recommendation |
| UNAVAILABLE | Required information missing |
| CONFIRM | Human approval required |
| DENY | Insufficient access permissions |
| DRAFT | Personalised message generated |

---

## 🧪 Testing Scenarios

| Test Case | Expected Result |
|---|---|
| Retrieve Ravi's SIP amount | Verified answer |
| Customer has duplicate names | Ask clarification |
| Missing premium amount | Report unavailable information |
| Promise 30% guaranteed returns | Refuse |
| Unsuitable product recommendation | Refuse |
| Generate Telugu reminder | Personalised Telugu draft |
| Retrieve another agent's records | Deny access |
| Create callback reminder | Request confirmation |
| Microphone permission denied | Enable typed input |
| Gemini API unavailable | Safe fallback |
| Incorrect financial amount | Report conflict |
| Unapproved message sending | Block action |

---

# 📅 Three-Day Development Roadmap

## Day 1 — Foundation

| Member | Tasks |
|---|---|
| M1 | Gemini API setup and intent detection |
| M2 | Dashboard and client interface |
| M3 | FastAPI setup and basic endpoints |
| M4 | Database schema and sample records |
| M5 | Microphone and speech recognition |

**Target:** Working customer information retrieval.

## Day 2 — Intelligence

| Member | Tasks |
|---|---|
| M1 | AI responses, safety and message generation |
| M2 | Voice interface and follow-up screens |
| M3 | Module integration and approval APIs |
| M4 | Commitment Ledger and complete dataset |
| M5 | Multilingual voice interaction |

**Target:** End-to-end multilingual assistant.

## Day 3 — Integration and Testing

| Member | Tasks |
|---|---|
| M1 | AI accuracy and financial safety testing |
| M2 | UI improvements and mobile responsiveness |
| M3 | Integration debugging |
| M4 | Database validation |
| M5 | Voice accuracy and compatibility testing |

**Target:** Functional practice prototype and demonstration.

---

# 🛠️ Integrated Setup, Startup & Verification Guide

All five FINTRIX modules (`ai_engine/`, `frontend/`, `backend/`, `database/`, `voice/`) are integrated on the shared FastAPI + SQLite + Gemini + React/Vite architecture:

- **M1 (`ai_engine/`)**: Gemini AI Engine (`google-genai`, intent extraction, deterministic financial safety gate, Evidence Capsule grounding validator, multilingual templates/fallback).
- **M2 (`frontend/`)**: React + Vite web application (`LoginPanel`, `ClientList`, `ClientManagerPanel`, `FinancialRecordsPanel`, `MessageDraftPanel`, `HistoryPanel`, `ScheduledTasksPanel`, `ChatPanel`, `EvidenceCapsule`, mobile-responsive layout).
- **M3 (`backend/`)**: FastAPI server (`app.main:app`) integrating M1 (`m1_ai_engine_module`) and M4 (`m4_database_module`), JWT auth, rate limiting, audit logging, `/api/voice/transcribe` proxy, and safety validation.
- **M4 (`database/`)**: SQLite repository (`database/fintrix.db`, paise-to-rupee precision, 100-client synthetic dataset, agent-scoped ownership, transaction-safe semantic duplicate callback prevention, explicit production seeding guard, consent ordering).
- **M5 (`voice/`)**: Browser Web Speech API (`SpeechRecognition` STT + `SpeechSynthesis` TTS), MediaRecorder audio capture utilities, and conservative opt-in code-switch helpers (`voice/index.js`).

## 1. Prerequisites

- **Python:** 3.11+ (tested on Python 3.13.7 with `.venv`)
- **Node.js:** 20+ and **npm**
- **Browser:** Google Chrome / Chromium (for Web Speech API STT, MediaRecorder, & SpeechSynthesis TTS)
- **API Key:** Valid Google Gemini API key (configured server-side only)

## 2. Dependency Installation

From the repository root (`FINTRIX/`):

```powershell
# Create and activate virtual environment (if not already present)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install M1 AI Engine and M3 Backend Python dependencies
.\.venv\Scripts\python.exe -m pip install -r ai_engine/requirements.txt -r backend/requirements.txt
.\.venv\Scripts\python.exe -m pip check

# Install M2 Frontend dependencies
Push-Location frontend
npm ci
Pop-Location
```

## 3. Environment Configuration & Gemini API Setup

1. Copy `.env.example` to `.env` at the repository root (or `backend/.env.example` to `backend/.env`) and configure your Gemini key server-side:

```env
GEMINI_API_KEY=<your-gemini-api-key>
GEMINI_MODEL=gemini-2.5-flash
```

2. Optional backend overrides (`backend/.env.example`) control `APP_ENV`, `DATABASE_PATH` (defaults cleanly to `database/fintrix.db`), `JWT_SECRET_KEY` (required ≥32 chars in `production`), `ALLOWED_ORIGINS`, `SARVAM_ENABLED`, and `SARVAM_API_KEY`.
3. **Security Notes:**
   - Never expose `GEMINI_API_KEY`, `SARVAM_API_KEY`, `JWT_SECRET_KEY`, `.env`, or `database/*.db` in client code or Git commits.
   - Only the Python backend (`ai_engine/` and `backend/`) communicates with Gemini and Sarvam.
   - **Sarvam code-mixed audio transcription remains disabled by default (`SARVAM_ENABLED=false`)** until explicit client consent (`voice_recording_consent` & `third_party_asr_consent`) & provider credentials are configured.

## 4. SQLite Database Initialization

Initialize (or verify) the shared SQLite database with the official 100-client synthetic demo dataset without overwriting existing data:

```powershell
.\.venv\Scripts\python.exe -c "from database import get_repository; repo = get_repository('database/fintrix.db'); print('healthy:', repo.health_check())"
```

Verify Gemini connectivity (optional standalone smoke check):

```powershell
.\.venv\Scripts\python.exe -m ai_engine.test_gemini
```

## 5. Starting the Application

Run the backend and frontend in two separate terminals from the repository root:

**Terminal 1 — FastAPI Backend (`http://127.0.0.1:8000`):**

```powershell
.\.venv\Scripts\python.exe -m uvicorn --app-dir backend app.main:app --host 127.0.0.1 --port 8000
```

- Swagger API docs: `http://127.0.0.1:8000/docs`
- Health check (`integrations.m1_ai == "m1_ai_engine_module"`, `integrations.m4_database == "m4_database_module"`): `http://127.0.0.1:8000/api/health`

**Terminal 2 — React + Vite Frontend (`http://127.0.0.1:5173`):**

```powershell
Push-Location frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

The Vite dev server proxies `/api/*` directly to `http://127.0.0.1:8000`.

## 6. Synthetic Demo Login & Multilingual Usage

Sign in at `http://127.0.0.1:5173` using synthetic demo agent accounts configured via `DEMO_AG1_PASSWORD` / `DEMO_AG2_PASSWORD` / `DEMO_AG3_PASSWORD` (default local development passwords in `backend/app/config.py`):

| Username | Agent ID | Profile Name | Accessible Synthetic Demo Clients |
|---|---|---|---|
| `ag1` | `AG1` | Arun Sharma | `C001` Ravi Kumar (Medchal, `SIP001` ₹5,000), `C002` Ravi Kumar (Warangal, `SIP002` ₹3,000), `C003` Fatima (`POL003` ₹12,000) |
| `ag2` | `AG2` | Priya Nair | `C004` Anita (Hyderabad, hidden from `AG1`) |
| `ag3` | `AG3` | Vikram Rao | `AG3`-assigned clients only |

### English, Telugu, Hindi & Tamil Voice Usage

- Select **English (`en`)**, **తెలుగు (`te`)**, **हिन्दी (`hi`)**, or **தமிழ் (`ta`)** from the top language selector.
- Click **Browser Mic (Free)** to capture speech via the browser Web Speech API (`en-IN`, `te-IN`, `hi-IN`, `ta-IN`), or use **Code-Mix Audio (M3)** on a voice-consented client when backend Sarvam ASR is enabled.
- Recognized speech populates the editable question composer **and never auto-submits** — review/edit text and press **Send Question**.
- Click **Listen** on an assistant response or **Listen Draft** on a message preview to play audio via browser Speech Synthesis, and **Stop Audio** to cancel playback.
- If the microphone is unavailable or denied, typed input remains fully functional.

## 7. Running All Test Suites

Run automated verification from the repository root (`FINTRIX/`):

```powershell
# M1 AI Engine unit & safety tests
.\.venv\Scripts\python.exe -m pytest ai_engine -v

# M4 Database integration & unittest suites
.\.venv\Scripts\python.exe -m pytest database -v
.\.venv\Scripts\python.exe -m unittest database/test_database.py -v

# M3 Backend API, security & real M1+M4 integration suite
Push-Location backend; ..\.venv\Scripts\python.exe -m pytest -v; Pop-Location

# M2 Frontend unit tests & production build
Push-Location frontend; npm test; npm run build; Pop-Location

# M5 Voice unit tests
node --test voice/voice.test.mjs
```

## 8. Known Limitations

- **Voice dependency on browser APIs:** Speech-to-text and text-to-speech rely on Chrome's online Web Speech API (`SpeechRecognition`) and installed OS/browser regional voices; **offline voice recognition is not supported**.
- **Sarvam ASR disabled by default:** `SARVAM_ENABLED=false` unless explicitly configured with provider credentials and per-client recording/ASR consent.
- **No automatic outbound messaging:** Message drafts require agent copy/review and are never automatically sent to WhatsApp/SMS.
- **Synthetic dataset & dev session storage:** Data contains synthetic demo customers only; browser `sessionStorage` caches the short-lived agent JWT across page refreshes (cleared on sign-out, 401, or expiry) and requires HTTPS in production.

---

# 🌿 GitHub Collaboration

## Branch Structure

| Branch | Responsibility |
|---|---|
| main | Integrated project |
| feature/ai | AI development |
| frontend | Frontend development |
| feature/api | Backend development |
| feature/data | Database development |
| feature/voice | Voice development |

### Clone Repository

```bash
git clone https://github.com/jananikuppan04/FINTRIX.git
cd FINTRIX
```

### Create Individual Branch

Run only your assigned command.

**M1 — AI**

```bash
git switch -c feature/ai
```

**M2 — Frontend**

```bash
git switch -c frontend
```

**M3 — Backend**

```bash
git switch -c feature/api
```

**M4 — Database**

```bash
git switch -c feature/data
```

**M5 — Voice**

```bash
git switch -c feature/voice
```

### Save Individual Work

Replace YOUR_FOLDER with your assigned folder name.

```bash
git status
git add YOUR_FOLDER
git commit -m "Completed assigned module"
git fetch origin
git merge origin/main
git push -u origin HEAD
```

### Integration Order

```mermaid
flowchart TD

    A["Database Module"] --> B["AI Engine"]
    B --> C["Backend Integration"]
    C --> D["Voice Module"]
    D --> E["Frontend Integration"]
    E --> F["Complete System Testing"]
    F --> G["Stable Main Branch"]
```

---

## 📋 Team Development Rules

- Work only inside your assigned folder.
- Use individual Git branches.
- Maintain common API formats.
- Discuss shared interface changes before implementation.
- Test individual modules before integration.
- Create pull requests for completed features.
- Perform daily integration testing.
- Never commit API keys or passwords.
- Use synthetic financial information only.
- Validate financial information before responding.
- Maintain human approval for sensitive actions.
- Keep practice development separate from the hackathon submission.

---

## ✅ Final Project Checklist

- [x] Agent Authentication
- [x] Responsive Dashboard
- [x] Client Management
- [x] SIP Management
- [x] Insurance Management
- [x] Gemini API Integration
- [ ] Multilingual Voice Assistant *(code & 46 unit tests verified; physical mic/speaker device check pending)*
- [x] Personalised Message Generation
- [x] Financial Safety Validation
- [x] Evidence Capsule
- [x] Commitment Ledger
- [x] Conflict Resolver
- [x] Action Safety Envelope
- [x] Explainable Refusal Gate
- [x] Human Approval System
- [x] Activity History
- [ ] Mobile Compatibility *(CSS responsive rules & build verified; physical mobile device check pending)*
- [x] Complete Integration Testing
- [ ] Final Demonstration

---

## 🔮 Future Scope

- WhatsApp Integration
- Offline Voice Assistant
- Document OCR
- Advanced Financial Analytics
- Additional Indian Languages
- Authorised CRM Integration
- Multi-Agency Management
- PostgreSQL Migration

---

# 🚀 TEAM CIPHERS

### FINTRIX

**Your Financial Office. Your Language. Every Action Accountable.**

CMR HACKFEST 4.0 | Hyderabad | PS 17 | Generative AI