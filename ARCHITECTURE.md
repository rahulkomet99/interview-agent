# I-Series Question Generator — Architecture

A reference document for implementing the tool from scratch. Describes **what** each component is, **why** it exists, and **what fields** flow between them. No implementation code — just shape and intent.

---

## 1. Purpose

A single-interviewer tool that:

1. Generates I-Series-calibrated interview questions from a candidate's years of experience.
2. Lets the interviewer score each question (1–5) and add free-text notes.
3. Asks an LLM to synthesize the scores and notes into a candidate evaluation with a chart and a recommendation.

POC scope: single user, no persistence, no auth, single LLM provider (Anthropic Claude).

---

## 2. Tech Stack

| Layer | Choice | Why |
|---|---|---|
| UI | Streamlit | Pure-Python, no separate frontend, built-in widgets and charts. |
| LLM | Anthropic Claude (Sonnet 4.6) | Native structured output via tool-use; good quality/cost at this size. |
| LLM SDK | `anthropic` Python package | Official SDK; supports tool-use cleanly. |
| Config | `python-dotenv` + `.env` | Keeps API key out of source. |
| State | `st.session_state` | Streamlit's per-session in-memory store; sufficient for single-user POC. |
| Charts | `st.bar_chart` (built into Streamlit) | No extra plotting dependency. |

**Files:**
- `app.py` — single Streamlit script containing all stages
- `.env` — holds `ANTHROPIC_API_KEY`
- `.env.example` — template committed to source
- `requirements.txt` — `streamlit`, `anthropic`, `python-dotenv`
- `.gitignore` — excludes `.env`, venvs, `__pycache__`

---

## 3. High-Level Architecture

### 3.1 System diagram

```
┌──────────────────────────────────────────────────────┐
│                   Streamlit App (app.py)             │
│                                                      │
│   ┌──────────┐      ┌──────────┐      ┌──────────┐   │
│   │ Stage 1  │ ───> │ Stage 2  │ ───> │ Stage 3  │   │
│   │  Setup   │      │ Scoring  │      │Dashboard │   │
│   └────┬─────┘      └────┬─────┘      └────┬─────┘   │
│        │                 │                 │         │
│        └─────────────────┼─────────────────┘         │
│                          │                           │
│                  st.session_state                    │
│        (stage, meta, questions, scores,              │
│             notes, evaluation)                       │
└──────────────────────────┬───────────────────────────┘
                           │
              ┌────────────┴────────────┐
              │   Anthropic SDK client  │
              └────────────┬────────────┘
                           │ HTTPS
                  ┌────────┴────────┐
                  │  Claude API     │
                  │  (Sonnet 4.6)   │
                  │                 │
                  │ tool-use:       │
                  │  • submit_questions
                  │  • submit_evaluation
                  └─────────────────┘
```

### 3.2 Three-stage flow

| Stage | Name | Inputs | Action | Output stored in session |
|---|---|---|---|---|
| 1 | Setup | years, role, count, situational | Call Claude → `submit_questions` tool | `meta`, `questions` |
| 2 | Scoring | per-question score + notes | Pure UI — no LLM call | `scores`, `notes` |
| 3 | Dashboard | questions + scores + notes | Call Claude → `submit_evaluation` tool | `evaluation` |

Stages are tracked by a single `stage` string in session state: `"setup" | "scoring" | "results"`. Transitions happen on button clicks followed by an explicit rerun.

### 3.3 Why tool-use, not free-form text

Free-form markdown gives nice prose but is brittle to parse. By forcing the model to call a named tool with a JSON schema:

- We get a guaranteed shape we can index by field name.
- Adding/removing a field is a schema change, not a regex change.
- The schema doubles as documentation of the data contract.

We use `tool_choice = {"type": "tool", "name": <tool_name>}` to **force** the call — the model must produce the structured output, not optional prose.

---

## 4. Low-Level Architecture

### 4.1 Configuration

| Field | Type | Source | Notes |
|---|---|---|---|
| `ANTHROPIC_API_KEY` | string | `.env` (loaded via `dotenv.load_dotenv()`) | Read at app start; if missing, render an error and stop. |
| `MODEL` | string | constant in `app.py` | `claude-sonnet-4-6`. Change here to swap models. |

### 4.2 Session state model

A single dict-like store. Keys and lifetimes:

| Key | Type | Set in | Cleared by |
|---|---|---|---|
| `stage` | str | initialized to `"setup"` on first load | "Start over" button |
| `meta` | dict | end of Stage 1 | "Start over" |
| `questions` | list[dict] | end of Stage 1 | "Start over" |
| `scores` | dict[int, int] | end of Stage 1 (default 3 each) | "Start over" |
| `notes` | dict[int, str] | end of Stage 1 (default "") | "Start over" |
| `evaluation` | dict | end of Stage 2 | "Start over" |

Streamlit reruns the script top-to-bottom on every interaction — session state is what survives across reruns.

### 4.3 Stage 1 — Setup

**Inputs** (rendered inside a Streamlit `form` so all values submit atomically):

| Field | Widget | Type | Range / Options | Default |
|---|---|---|---|---|
| `years` | `number_input` | float | 0.0–30.0, step 0.5 | 3.0 |
| `count` | `slider` | int | 3–15 | 6 |
| `role` | `selectbox` | enum | Backend / Frontend / Full-stack / Data / ML / Mobile / SRE / Platform | Backend |
| `situational` | `checkbox` | bool | — | True |

**Derived field:**

| Field | Function | Mapping |
|---|---|---|
| `level` | `years_to_level(years)` | `<2 → I1`, `<4 → I2`, `<7 → I3`, `<10 → I4`, `<13 → I5`, `else I6+` |

**Side effect on submit:** call Claude with the `submit_questions` tool, store result in `session_state.questions`, advance to `"scoring"`.

### 4.4 Stage 2 — Scoring (pure UI, no LLM)

For each question in `session_state.questions`, render a bordered container containing:

| Sub-field | Widget | Type | Range | Stored in |
|---|---|---|---|---|
| Question metadata (read-only) | markdown | — | — | `questions[i]` |
| "What to look for" bullets | `expander` + markdown list | — | — | `questions[i].what_to_look_for` |
| Score | `slider` | int | 1–5 | `scores[id]` |
| Notes | `text_area` | str | — | `notes[id]` |

Each widget gets a unique `key` keyed on the question id (e.g. `score_3`, `notes_3`) so Streamlit can preserve values across reruns.

Two action buttons at the bottom:
- **Back** → set stage to `"setup"`, rerun
- **Generate evaluation** → bundle scored payload, call Claude `submit_evaluation`, store result, advance to `"results"`

### 4.5 Stage 3 — Dashboard

Reads `session_state.evaluation` and renders, top to bottom:

| Section | Widget | Source field |
|---|---|---|
| Overall score metric | `st.metric` | `overall_score` |
| Recommendation metric | `st.metric` (with emoji prefix) | `recommendation` |
| Summary paragraph | `st.write` | `overall_summary` |
| Category bar chart | `st.bar_chart(horizontal=True)` | `category_breakdown[*].{category, score}` |
| Per-category notes | `st.expander` + markdown | `category_breakdown[*].note` |
| Strengths column | bullet list | `strengths[]` |
| Improvements column | bullet list | `areas_for_improvement[]` |

Recommendation → emoji map: `Strong Hire 🟢`, `Hire 🟢`, `Lean Hire 🟡`, `Lean No Hire 🟠`, `No Hire 🔴`.

### 4.6 LLM integration

A single helper function handles both LLM calls:

> **Inputs:** Anthropic client, prompt string, tool schema dict.
> **Behavior:** call `messages.create` with `tools=[tool]` and `tool_choice=forced`, then walk `response.content` looking for the matching `tool_use` block and return its `.input` dict.
> **Failure mode:** raise if no matching tool block is found (model deviated).

This isolates the SDK surface in one place. The two callers differ only in the prompt and the tool schema.

### 4.7 Tool schemas (data contracts)

#### `submit_questions`

| Field | Type | Description |
|---|---|---|
| `questions[]` | array | List of question objects |
| `questions[].id` | int | 1-indexed |
| `questions[].category` | string | e.g. `System Design`, `Coding`, `Debugging`, `Situational`, `Leadership`, `Fundamentals` |
| `questions[].title` | string | Short label |
| `questions[].question` | string | Full question text shown to interviewer |
| `questions[].what_to_look_for` | array of string | 2–3 signal bullets for a strong answer |

#### `submit_evaluation`

| Field | Type | Description |
|---|---|---|
| `overall_summary` | string | 2–4 sentences synthesizing the candidate |
| `overall_score` | number | 1–5, can be fractional |
| `recommendation` | enum | `Strong Hire` \| `Hire` \| `Lean Hire` \| `Lean No Hire` \| `No Hire` |
| `strengths[]` | array of string | 3–5 specific strengths grounded in notes |
| `areas_for_improvement[]` | array of string | 2–4 specific gaps grounded in notes |
| `category_breakdown[]` | array | One row per category that appeared in the questions |
| `category_breakdown[].category` | string | Must align with question categories |
| `category_breakdown[].score` | number | 1–5, aggregated by the LLM |
| `category_breakdown[].note` | string | Short rationale for the category score |

### 4.8 Prompt structure

#### Question generation prompt

Plain text user message. Sections:
1. Role + level + count + situational toggle context
2. Difficulty calibration hints (I1–I6+ behaviors, ~3 lines)
3. Inclusion rule for situational
4. Formatting instruction (numbered from 1, varied categories)
5. "Call the submit_questions tool"

#### Evaluation prompt

Plain text user message. Sections:
1. Candidate context line (years, level, role, situational flag)
2. Per-question block, repeated:
   ```
   Q<n> [<category>] — <title>
     Question: <text>
     Score: <n>/5
     Interviewer notes: <text or "(none)">
   ```
3. Instruction: synthesize, aggregate per-category, ground specifics in notes, call `submit_evaluation`.

The candidate context + per-question dump is the full information the LLM needs — no extra context to fetch.

---

## 5. Field Reference (full list)

### 5.1 User inputs (Stage 1)

| Field | Type | Required | Validation |
|---|---|---|---|
| years | float | yes | 0–30 |
| role | string enum | yes | one of 6 listed |
| count | int | yes | 3–15 |
| situational | bool | yes | — |

### 5.2 LLM-generated question (Stage 1 output, scored in Stage 2)

| Field | Type | Notes |
|---|---|---|
| id | int | unique within batch |
| category | string | drives chart axis labels |
| title | string | UI heading |
| question | string | shown to interviewer |
| what_to_look_for | array of string | shown in collapsible expander |

### 5.3 Interviewer-provided per-question (Stage 2)

| Field | Type | Range | Stored at |
|---|---|---|---|
| score | int | 1–5 | `session_state.scores[id]` |
| notes | string | free text | `session_state.notes[id]` |

### 5.4 LLM-generated evaluation (Stage 3 output)

| Field | Type | Used for |
|---|---|---|
| overall_summary | string | summary paragraph |
| overall_score | number | top-line metric |
| recommendation | enum | top-line metric, color-coded |
| strengths | array of string | left column list |
| areas_for_improvement | array of string | right column list |
| category_breakdown[].category | string | bar chart x-axis (or y-axis when horizontal) |
| category_breakdown[].score | number | bar chart values |
| category_breakdown[].note | string | per-category expander |

---

## 6. Implementation Order (suggested)

If implementing from scratch, do it in this order — each step is independently testable:

1. **Skeleton.** Create `app.py` with one Streamlit page, a placeholder title, and the `.env` loading + missing-key guard.
2. **YOE → level helper.** Pure function, no LLM. Verify with a few inputs printed to the page.
3. **Stage 1 form.** Render the four inputs in a `st.form`. On submit, just print the values — no LLM yet.
4. **LLM helper.** Add the generic `call_tool(client, prompt, tool)` helper. Test with a hardcoded toy tool.
5. **Question generation.** Wire the `submit_questions` schema and prompt. Store result in session, advance stage.
6. **Stage 2 rendering.** Loop questions, render score sliders + notes textareas. Verify state persists across reruns.
7. **Evaluation generation.** Wire the `submit_evaluation` schema, build the per-question dump prompt, store result.
8. **Stage 3 rendering.** Metrics, summary, bar chart, strengths/improvements columns, expander. Add Start-over reset.

Each step adds one capability without breaking earlier ones.

---

## 7. Known POC limitations (intentional)

- **No persistence.** Session state is in-memory; refresh = lost work.
- **No I-Series rubric layer.** Level calibration is one paragraph in the prompt. Replace with a real rubric per level when scaling.
- **No eval rubric layer.** The LLM does its own aggregation; scores are not strictly arithmetic means of slider values.
- **Categories are model-decided.** They may drift between runs. Lock to an enum in the tool schema if cross-candidate comparability matters.
- **No auth / multi-user.** Single interviewer assumed.
- **No exports beyond markdown download** (which is in the older single-stage version, not the 3-stage one).

These are the natural extension points when moving past POC.
