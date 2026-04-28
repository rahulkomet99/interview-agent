import os
from dotenv import load_dotenv
import streamlit as st
from anthropic import Anthropic

load_dotenv()

MODEL = "claude-sonnet-4-6"


QUESTION_TOOL = {
    "name": "submit_questions",
    "description": "Submit the generated interview questions as a structured list.",
    "input_schema": {
        "type": "object",
        "properties": {
            "questions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "category": {
                            "type": "string",
                            "description": "Short category label, e.g. 'System Design', 'Coding', 'Debugging', 'Situational', 'Leadership', 'Fundamentals'.",
                        },
                        "title": {"type": "string", "description": "Short title for the question."},
                        "question": {"type": "string", "description": "The full question text."},
                        "what_to_look_for": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "2-3 bullet points describing signals of a strong answer.",
                        },
                    },
                    "required": ["id", "category", "title", "question", "what_to_look_for"],
                },
            }
        },
        "required": ["questions"],
    },
}


EVAL_TOOL = {
    "name": "submit_evaluation",
    "description": "Submit the candidate evaluation based on per-question scores and notes.",
    "input_schema": {
        "type": "object",
        "properties": {
            "overall_summary": {"type": "string", "description": "2-4 sentence summary of the candidate."},
            "overall_score": {"type": "number", "description": "Overall score on a 1-5 scale."},
            "recommendation": {
                "type": "string",
                "enum": ["Strong Hire", "Hire", "Lean Hire", "Lean No Hire", "No Hire"],
            },
            "strengths": {
                "type": "array",
                "items": {"type": "string"},
                "description": "3-5 specific strengths grounded in the scores and notes.",
            },
            "areas_for_improvement": {
                "type": "array",
                "items": {"type": "string"},
                "description": "2-4 specific gaps grounded in the scores and notes.",
            },
            "category_breakdown": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "category": {"type": "string"},
                        "score": {"type": "number", "description": "Score on a 1-5 scale."},
                        "note": {"type": "string"},
                    },
                    "required": ["category", "score", "note"],
                },
            },
        },
        "required": [
            "overall_summary",
            "overall_score",
            "recommendation",
            "strengths",
            "areas_for_improvement",
            "category_breakdown",
        ],
    },
}


def years_to_level(years: float) -> str:
    if years < 2:
        return "I1"
    if years < 4:
        return "I2"
    if years < 7:
        return "I3"
    if years < 10:
        return "I4"
    if years < 13:
        return "I5"
    return "I6+"


def get_client() -> Anthropic:
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        st.error("ANTHROPIC_API_KEY not set. Add it to `.env` and restart.")
        st.stop()
    return Anthropic(api_key=api_key)


def call_tool(client: Anthropic, prompt: str, tool: dict) -> dict:
    response = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        tools=[tool],
        tool_choice={"type": "tool", "name": tool["name"]},
        messages=[{"role": "user", "content": prompt}],
    )
    for block in response.content:
        if block.type == "tool_use" and block.name == tool["name"]:
            return block.input
    raise RuntimeError(f"Model did not return a {tool['name']} tool call.")


def generate_questions(client: Anthropic, years: float, level: str, count: int, situational: bool, role: str) -> list:
    sit_line = (
        "Include a mix of technical and situational/behavioral questions."
        if situational
        else "Focus on technical questions only — no situational/behavioral."
    )
    prompt = f"""Generate {count} interview questions for a candidate with {years} years of experience, mapped to I-Series level {level}, role: {role}.

Calibrate difficulty to the level:
- I1/I2: fundamentals, scoped tasks, debugging
- I3/I4: component-level system design, tradeoffs, ownership
- I5/I6+: cross-team architecture, scaling, ambiguity, leadership

{sit_line}

Use varied category labels so the candidate can be evaluated across multiple dimensions. Number questions starting from 1.

Call the submit_questions tool with the result."""
    result = call_tool(client, prompt, QUESTION_TOOL)
    return result["questions"]


def generate_evaluation(client: Anthropic, meta: dict, scored: list) -> dict:
    lines = [
        f"Candidate context: {meta['years']} years experience, level {meta['level']}, role {meta['role']}.",
        f"Situational questions included: {meta['situational']}.",
        "",
        "Per-question results (score is on a 1-5 scale; 1 = poor, 5 = excellent):",
    ]
    for item in scored:
        q = item["question"]
        lines.append("")
        lines.append(f"Q{q['id']} [{q['category']}] — {q['title']}")
        lines.append(f"  Question: {q['question']}")
        lines.append(f"  Score: {item['score']}/5")
        lines.append(f"  Interviewer notes: {item['notes'] or '(none)'}")
    lines.append("")
    lines.append(
        "Synthesize a candidate evaluation grounded in these scores and notes. "
        "Aggregate scores per category for the breakdown. Be specific — reference observed signals from the notes "
        "rather than generic statements. Call the submit_evaluation tool."
    )
    prompt = "\n".join(lines)
    return call_tool(client, prompt, EVAL_TOOL)


# ---------- Stage renderers ----------


def render_setup():
    st.title("I-Series Interview Question Generator")
    st.caption("Stage 1 of 3 — generate calibrated questions.")

    with st.form("inputs"):
        col1, col2 = st.columns(2)
        with col1:
            years = st.number_input("Years of experience", min_value=0.0, max_value=30.0, value=3.0, step=0.5)
            count = st.slider("Number of questions", min_value=3, max_value=15, value=6)
        with col2:
            role = st.selectbox(
                "Role", ["Backend", "Frontend", "Full-stack", "Data / ML", "Mobile", "SRE / Platform"], index=0
            )
            situational = st.checkbox("Include situational questions", value=True)
        submitted = st.form_submit_button("Generate questions", type="primary", use_container_width=True)

    if not submitted:
        return

    level = years_to_level(years)
    client = get_client()
    with st.spinner(f"Generating {count} questions for {level}…"):
        try:
            questions = generate_questions(client, years, level, count, situational, role)
        except Exception as e:
            st.error(f"Generation failed: {e}")
            return

    st.session_state.meta = {
        "years": years,
        "level": level,
        "role": role,
        "situational": situational,
    }
    st.session_state.questions = questions
    st.session_state.scores = {q["id"]: 3 for q in questions}
    st.session_state.notes = {q["id"]: "" for q in questions}
    st.session_state.stage = "scoring"
    st.rerun()


def render_scoring():
    meta = st.session_state.meta
    questions = st.session_state.questions

    st.title("Score the candidate")
    st.caption(f"Stage 2 of 3 — {len(questions)} questions · {meta['level']} · {meta['years']} yrs · {meta['role']}")

    for q in questions:
        with st.container(border=True):
            st.markdown(f"**Q{q['id']}. `{q['category']}` — {q['title']}**")
            st.markdown(q["question"])
            with st.expander("What to look for"):
                for bullet in q["what_to_look_for"]:
                    st.markdown(f"- {bullet}")

            cols = st.columns([1, 3])
            with cols[0]:
                st.session_state.scores[q["id"]] = st.slider(
                    "Score (1-5)", 1, 5, st.session_state.scores[q["id"]], key=f"score_{q['id']}"
                )
            with cols[1]:
                st.session_state.notes[q["id"]] = st.text_area(
                    "Notes",
                    value=st.session_state.notes[q["id"]],
                    key=f"notes_{q['id']}",
                    placeholder="What did the candidate say? Strengths, gaps, signals…",
                    height=100,
                )

    cols = st.columns([1, 1])
    with cols[0]:
        if st.button("← Back", use_container_width=True):
            st.session_state.stage = "setup"
            st.rerun()
    with cols[1]:
        if st.button("Generate evaluation →", type="primary", use_container_width=True):
            scored = [
                {"question": q, "score": st.session_state.scores[q["id"]], "notes": st.session_state.notes[q["id"]]}
                for q in questions
            ]
            client = get_client()
            with st.spinner("Synthesizing evaluation…"):
                try:
                    evaluation = generate_evaluation(client, meta, scored)
                except Exception as e:
                    st.error(f"Evaluation failed: {e}")
                    return
            st.session_state.evaluation = evaluation
            st.session_state.stage = "results"
            st.rerun()


def render_results():
    meta = st.session_state.meta
    ev = st.session_state.evaluation

    st.title("Evaluation summary")
    st.caption(f"Stage 3 of 3 — {meta['level']} · {meta['years']} yrs · {meta['role']}")

    rec_color = {
        "Strong Hire": "🟢",
        "Hire": "🟢",
        "Lean Hire": "🟡",
        "Lean No Hire": "🟠",
        "No Hire": "🔴",
    }.get(ev["recommendation"], "⚪")

    cols = st.columns(2)
    cols[0].metric("Overall score", f"{ev['overall_score']:.1f} / 5")
    cols[1].metric("Recommendation", f"{rec_color} {ev['recommendation']}")

    st.markdown("### Summary")
    st.write(ev["overall_summary"])

    st.markdown("### Category breakdown")
    chart_data = {row["category"]: row["score"] for row in ev["category_breakdown"]}
    st.bar_chart(chart_data, y_label="Score (1-5)", horizontal=True)

    with st.expander("Per-category notes"):
        for row in ev["category_breakdown"]:
            st.markdown(f"**{row['category']}** — {row['score']:.1f}/5  \n{row['note']}")

    cols = st.columns(2)
    with cols[0]:
        st.markdown("### Strengths")
        for s in ev["strengths"]:
            st.markdown(f"- {s}")
    with cols[1]:
        st.markdown("### Areas for improvement")
        for s in ev["areas_for_improvement"]:
            st.markdown(f"- {s}")

    st.divider()
    cols = st.columns(2)
    with cols[0]:
        if st.button("← Back to scoring", use_container_width=True):
            st.session_state.stage = "scoring"
            st.rerun()
    with cols[1]:
        if st.button("Start over", type="primary", use_container_width=True):
            for k in ["meta", "questions", "scores", "notes", "evaluation"]:
                st.session_state.pop(k, None)
            st.session_state.stage = "setup"
            st.rerun()


# ---------- Entry ----------


def main():
    st.set_page_config(page_title="I-Series Question Generator", page_icon="🎯", layout="centered")
    if "stage" not in st.session_state:
        st.session_state.stage = "setup"
    stage = st.session_state.stage
    if stage == "setup":
        render_setup()
    elif stage == "scoring":
        render_scoring()
    elif stage == "results":
        render_results()


if __name__ == "__main__":
    main()
