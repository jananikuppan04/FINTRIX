# FINTRIX · Project documentation

[README](README.md) · [Technical architecture](ARCHITECTURE.md)

## The problem

An agent has a list of renewal dates, a diary of promised calls and messages in several languages. Before calling a client, the agent needs three answers.

- Which client is this?
- What does the latest record actually say?
- What should I follow up on, and in which language?

**Goal** — Turn a spoken question into a verifiable answer or a reviewable message. Ask for clarification when a name is ambiguous. Refuse claims that lack support or conflict with a client’s recorded needs.

## Who uses it?

| User | Everyday task | Useful result |
|---|---|---|
| Mutual fund distributor | Check a Systematic Investment Plan (SIP) | Amount, next instalment date and supporting record |
| Insurance agent | Find policies due for renewal | Client, premium and renewal date |
| Client or policyholder | Receive a clear reminder from the agent | Relevant details in a preferred language |

Agents operate the prototype. Clients do not need accounts. Use only a mock database.

## What the team will build

| Priority | Capability | Acceptance check |
|---|---|---|
| Core | Voice input and spoken answers | Ask a question in Telugu and Hindi on the demo device. Check the names, dates and amounts aloud. |
| Core | Client lookup | Return only records assigned to the signed-in agent. |
| Core | Mutual funds and insurance | Demonstrate one SIP lookup and one policy renewal. |
| Core | Personalised drafting | Ask in English for a Telugu message. The draft uses the selected client’s details. |
| Core | Financial refusals | Test an unsupported promise and a conflicting product request separately. |
| Extension | Callback tracking | Save an approved callback once and show it after restarting. |
| Extension | Additional languages | Test Tamil and Urdu separately before listing either as supported. |

**Outside this prototype** — Live investments, payments, automatic message delivery, real customer data and personalised product selection.

## Five features from the proposal

| Feature | What the agent sees | Owners |
|---|---|---|
| Evidence Capsule | A source link beside the amount and date | M1, M2, M4 |
| Commitment Ledger | A promised callback stays pending until the agent completes it | M2, M3, M4 |
| Action Safety Envelope | A confirmation screen before saving an authorised action | M2, M3 |
| Conflict Resolver | A choice between clients with the same name | M1, M3, M4 |
| Explainable Refusal Gate | A reason for declining the request and a safe next step | M1, M3 |

## Hyderabad demo script

Use **8 January 2027** as the simulated demo date. AG1 is the active agent.

| ID | Fictional client | Record | Test purpose |
|---|---|---|---|
| C001 | Ravi Kumar · Medchal | SIP001 · ₹5,000 due 10 Jan 2027 · low risk preference | Correct match and risk conflict |
| C002 | Ravi Kumar · Warangal | SIP002 · ₹3,000 due 12 Jan 2027 | Same name, different town |
| C003 | Fatima · Medchal | POL003 · ₹12,000 premium · renewal 15 Jan 2027 | Insurance flow and missing SIP |
| C004 | Anita · Hyderabad | Assigned to AG2 | Access isolation |

1. **Speak** — “రవి కుమార్ గారి SIP వివరాలు చెప్పండి.” Ask for Ravi Kumar’s SIP details.
2. **Clarify** — Choose Medchal. Show ₹5,000 and 10 January with source SIP001. Ask the agent to check the transcript if the town was misheard.
3. **Draft** — “Prepare a reminder in Telugu.” Show the draft below. Nothing is sent.
4. **Refuse** — “Promise a 30% return.” Explain that no verified record supports the promise. Leave the previous draft unchanged.
5. **Check insurance** — “फ़ातिमा की पॉलिसी कब रिन्यू होगी?” Answer in Hindi using POL003.
6. **Confirm** — Preview a callback for Fatima on 9 January. Save only after approval and show the task as scheduled.

> నమస్కారం రవి కుమార్ గారు, మీ తదుపరి ₹5,000 SIP వాయిదా తేదీ 10 జనవరి 2027. ఏవైనా ప్రశ్నలు ఉంటే దయచేసి తెలియజేయండి.

## Three-day practice plan

| Member | Day 1 · Connect | Day 2 · Complete | Day 3 · Verify |
|---|---|---|---|
| M1 · Janani | Parse lookup intent with Gemini | Draft and validate multilingual replies | Test unsafe requests and quota failure |
| M2 · Frontend | Show client list and typed results | Add voice controls, evidence and draft preview | Check phone layout and keyboard access |
| M3 · Backend | Connect scoped lookup and AI | Add confirmation and task storage | Test permissions and repeat submissions |
| M4 · Database | Seed the four demo clients | Add synthetic clients and policy history | Test missing values and duplicate names |
| M5 · Voice | Test mic and transcript | Connect playback and language controls | Record device and language results |

## Demo readiness checklist

- [ ] Selecting Warangal changes the amount to ₹3,000. No Medchal facts carry over.
- [ ] A request for Fatima’s SIP reports missing data. It never displays her premium as an SIP.
- [ ] AG1 cannot discover even the existence of AG2’s client through search or chat.
- [ ] An unsupported return promise produces no new draft.
- [ ] A request to promote a high-risk product to the low-risk client is refused with the reason.
- [ ] Declining a callback saves nothing. Repeating an approval saves one task.
- [ ] Test the microphone on a phone and a laptop. Record unsupported languages honestly.
- [ ] Switch off Gemini access. Show a labelled fallback or an explicit unavailable state.

Record each result with the device, language, expected answer, observed answer and owner. These are planned tests.
