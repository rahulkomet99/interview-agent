# I-Series Question Generator (POC)

Streamlit app that generates I-Series interview questions calibrated to years of experience, with an optional toggle for situational questions.

## Setup

```bash
cd ~/iseries-poc
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Add your key to `.env`:

```
ANTHROPIC_API_KEY=sk-ant-...
```

## Run

```bash
streamlit run app.py
```

Opens at http://localhost:8501.

## Flow

1. **Setup** — years of experience, role, question count, situational toggle. Generates structured questions via Claude tool-use.
2. **Scoring** — interviewer scores each question 1–5 and adds free-text notes.
3. **Dashboard** — Claude synthesizes scores + notes into an evaluation: overall score, recommendation, strengths, gaps, and a category bar chart.

## Inputs

- **Years of experience** → mapped to I1–I6+
- **Role** → Backend / Frontend / Full-stack / Data / Mobile / SRE
- **Number of questions** → 3–15
- **Situational questions** → on/off toggle

## Future scope

- I-Series rubric layer (per-level competencies)
- Persistent question bank / candidate history
- Multi-interviewer aggregation
- Export evaluation as PDF
