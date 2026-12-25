"""Job Portal

Live view of the job agent's tracker. Nothing is generated as files: every page reads
data/jobs.json and config.toml when it loads, and edits are written straight back.

Run:  .venv/bin/streamlit run portal.py
Open: http://localhost:8501
"""
import datetime as dt
from pathlib import Path

import pandas as pd
import streamlit as st
import tomlkit

import jobagent as J

CFG_PATH = J.ROOT / "config.toml"
STYLE_PATH = J.DATA / "writing_style.md"

APPLIED = ["applied", "followup1", "followup2"]
PENDING = ["shortlisted", "tailored", "ready"]
RESPONSES = ["interview", "offer", "rejected", "closed"]
RESPONSE_CHOICES = ["no reply yet", "interview", "offer", "rejected", "closed"]

st.set_page_config(page_title="Job Portal", page_icon="💼", layout="wide")


# ---------- data ----------
def load_jobs():
    return J.load_jobs()


def update_job(jid, **fields):
    jobs = J.load_jobs()  # re-read so we never overwrite what the agent just wrote
    jobs[jid].update(fields)
    jobs[jid]["updated"] = dt.date.today().isoformat()
    J.save_jobs(jobs)


def load_cfg_doc():
    return tomlkit.parse(CFG_PATH.read_text())


def save_cfg_doc(doc):
    CFG_PATH.write_text(tomlkit.dumps(doc))


def followup_dates(j):
    if not j.get("applied_at"):
        return []
    base = dt.date.fromisoformat(j["applied_at"])
    return [base + dt.timedelta(days=n) for n in J.load_cfg()["search"]["followup_days"]]


NAMES = {"mongodb": "MongoDB", "inmobi": "InMobi", "elevenlabs": "ElevenLabs", "openai": "OpenAI", "gitlab": "GitLab",
         "langchain": "LangChain", "deepgram": "Deepgram", "supabase": "Supabase", "databricks": "Databricks"}


def company(j):
    c = j["company"]
    return NAMES.get(c, c.title() if c.islower() else c)


def file_paths(j):
    """Tailored resume + cover letter PDFs: the copies in the application folder, else the working copy."""
    folder = Path(j["folder"]) if j.get("folder") else None
    pick = lambda pat: next(iter(sorted(folder.glob(pat))), None) if folder and folder.exists() else None
    resume = pick("*_Resume_*.pdf") or (Path(j["resume_pdf"]) if j.get("resume_pdf") else None)
    cover = pick("*_Cover_Letter_*.pdf")
    show = lambda p: str(p) if p and p.exists() else "no tailored file"
    return {"Resume PDF": show(resume), "Cover letter PDF": show(cover)}


def table(rows, extra=(), paths=False):
    df = pd.DataFrame([{
        "Company": company(j), "Role": j["title"], "Score": j.get("score"), "Status": j["status"],
        "Location": j.get("location", ""), "Applied": j.get("applied_at", ""),
        **{k: j.get(k, "") for k in extra}, **(file_paths(j) if paths else {}), "Apply link": j.get("apply_url", ""),
    } for j in rows])
    st.dataframe(df, hide_index=True, use_container_width=True,
                 column_config={"Apply link": st.column_config.LinkColumn(display_text="open"),
                                "Score": st.column_config.NumberColumn(format="%d")})


# ---------- pages ----------
def page_overview(jobs):
    st.title("Overview")
    vals = list(jobs.values())
    count = lambda sts: sum(1 for j in vals if j["status"] in sts)
    due = J.due_followups(jobs, J.load_cfg()["search"]["followup_days"])
    c = st.columns(6)
    c[0].metric("Applied", count(APPLIED + RESPONSES))
    c[1].metric("Pending", count(PENDING))
    c[2].metric("Interviews", count(["interview"]))
    c[3].metric("Offers", count(["offer"]))
    c[4].metric("Rejected", count(["rejected"]))
    c[5].metric("Follow-ups due", len(due))

    if due:
        st.subheader("Follow-ups due")
        for j, step, age in due:
            st.write(f"**{company(j)}** — {j['title']} · {step} · day {age}")

    st.subheader("Recent activity")
    recent = sorted((j for j in vals if j["status"] not in ("new", "skipped")),
                    key=lambda j: j.get("updated") or j.get("applied_at") or j.get("found", ""), reverse=True)[:10]
    table(recent)

    st.subheader("Where the jobs came from")
    src = pd.Series([j.get("source", "?") for j in vals if j["status"] not in ("new", "skipped")]).value_counts()
    if len(src):
        st.bar_chart(src, horizontal=True)


def detail(j):
    jid = j["id"]
    d = J.APPS / jid
    left, right = st.columns([3, 2])
    with left:
        st.markdown(f"### {company(j)} — {j['title']}")
        st.caption(f"{j.get('location', '')} · score {j.get('score', '–')} · source {j.get('source', '')}")
        if j.get("reason"):
            st.write(j["reason"])
        st.markdown(f"[Apply page]({j['apply_url']}) · [Job post]({j['url']})")
        paths = file_paths(j)
        st.caption("Folder · resume · cover letter (copy button on the right of each box)")
        for p in [j.get("folder"), paths["Resume PDF"], paths["Cover letter PDF"]]:
            if p and p != "no tailored file":
                st.code(p, language=None)
        if paths["Resume PDF"] == "no tailored file":
            st.caption("No tailored resume for this job.")
        if j.get("confirmation"):
            st.success(f"Confirmation: {j['confirmation']}")
        fu = followup_dates(j)
        if fu:
            st.write("Follow-ups: " + ", ".join(f.strftime("%d %b") for f in fu))
    with right:
        with st.form(f"resp-{jid}"):
            st.markdown("**Response**")
            current = j["status"] if j["status"] in RESPONSES else "no reply yet"
            resp = st.selectbox("What happened", RESPONSE_CHOICES, index=RESPONSE_CHOICES.index(current))
            contact = st.text_input("Recruiter / contact", j.get("contact", ""))
            notes = st.text_area("Notes (interview dates, who replied, next step)", j.get("notes", ""), height=110)
            if st.form_submit_button("Save"):
                fields = {"contact": contact, "notes": notes}
                if resp != "no reply yet":
                    fields.update(status=resp, response_date=dt.date.today().isoformat())
                update_job(jid, **fields)
                st.toast("Saved")
                st.rerun()

    tabs = st.tabs(["Cover letter", "Form answers", "Interview prep", "Follow-up drafts", "Job description"])
    for tab, name in zip(tabs[:4], ["cover.md", "answers.md", "prep.md", "followup.md"]):
        with tab:
            p = d / name
            st.markdown(p.read_text() if p.exists() else "_Not written yet._")
    with tabs[4]:
        st.text(j.get("jd") or "Open the job post link.")
    with st.expander("Interview-prep pages for this role"):
        for label, url in J.prep_links(j):
            st.markdown(f"- [{label}]({url})")


def page_list(jobs, statuses, title, empty):
    st.title(title)
    rows = sorted((j for j in jobs.values() if j["status"] in statuses),
                  key=lambda j: (j.get("applied_at") or "", j.get("score") or 0), reverse=True)
    if not rows:
        st.info(empty)
        return
    table(rows, extra=("contact",), paths=True)
    pick = st.selectbox("Open an application", rows, format_func=lambda j: f"{company(j)} — {j['title']} ({j['status']})")
    st.divider()
    detail(pick)


def page_pending(jobs):
    st.title("Pending")
    st.caption("Shortlisted = picked, not tailored yet · Tailored = resume + letter ready · Ready = form filled, waiting for submit")
    page_list_inner = [j for j in jobs.values() if j["status"] in PENDING]
    if not page_list_inner:
        st.info("Nothing pending.")
    else:
        table(sorted(page_list_inner, key=lambda j: -(j.get("score") or 0)), paths=True)
        st.caption("Click a path cell and press Ctrl+C to copy it.")
        pick = st.selectbox("Open", page_list_inner, format_func=lambda j: f"{company(j)} — {j['title']} ({j['status']})")
        c1, c2 = st.columns(2)
        if c1.button("Skip this job", use_container_width=True):
            update_job(pick["id"], status="skipped", reason=(pick.get("reason", "") + f" · skipped by {J.load_cfg()['profile']['name'].split()[0]}").strip(" ·"))
            st.rerun()
        if c2.button("I applied to this myself", use_container_width=True):
            update_job(pick["id"], status="applied", applied_at=dt.date.today().isoformat())
            st.rerun()
        st.divider()
        detail(pick)
    with st.expander(f"Skipped jobs ({sum(1 for j in jobs.values() if j['status'] == 'skipped')})"):
        table([j for j in jobs.values() if j["status"] == "skipped"], extra=("reason",))


def page_sources():
    st.title("Where I search")
    doc = load_cfg_doc()
    with st.form("sources"):
        st.subheader("Job portals")
        st.caption("Searched in the agent's own Chrome window. You log in there yourself; passwords are never stored.")
        portals = st.text_area("One site per line", "\n".join(doc["portals"]["sites"]), height=200)
        st.subheader("Company career boards")
        st.caption("Slug from the careers URL: job-boards.greenhouse.io/<slug>, jobs.lever.co/<slug>, jobs.ashbyhq.com/<slug>")
        cols = st.columns(3)
        boards = {k: cols[i].text_area(k.title(), "\n".join(doc["companies"][k]), height=260)
                  for i, k in enumerate(["greenhouse", "lever", "ashby"])}
        st.subheader("Filters")
        s = doc["search"]
        c = st.columns(3)
        min_score = c[0].number_input("Minimum fit score", 0, 100, int(s["min_score"]))
        max_tailor = c[1].number_input("Jobs to tailor per run (0 = no limit)", 0, 100000, int(s["max_tailor_per_run"]))
        fu = c[2].text_input("Follow-up days", ", ".join(str(x) for x in s["followup_days"]))
        locs = st.text_input("Locations (comma separated)", ", ".join(s["locations"]))
        include = st.text_input("Job titles to include (regex)", s["title_include"])
        exclude = st.text_input("Job titles to skip (regex)", s["title_exclude"])
        st.subheader("Applying")
        a = doc["apply"]
        c = st.columns(2)
        auto = c[0].toggle("Submit without asking me", bool(a["auto_submit"]),
                           help="Off: the agent fills each form and asks before clicking Submit.")
        pmax = c[1].number_input("Max applications per job portal per run (0 = no limit)", 0, 100000, int(a.get("portal_max_per_site", 0)))
        if st.form_submit_button("Save settings", type="primary"):
            lines = lambda t: [x.strip() for x in t.splitlines() if x.strip()]
            doc["portals"]["sites"] = lines(portals)
            for k, v in boards.items():
                doc["companies"][k] = lines(v)
            s["min_score"], s["max_tailor_per_run"] = int(min_score), int(max_tailor)
            s["followup_days"] = [int(x) for x in fu.replace(" ", "").split(",") if x]
            s["locations"] = [x.strip() for x in locs.split(",") if x.strip()]
            s["title_include"], s["title_exclude"] = include, exclude
            a["auto_submit"], a["portal_max_per_site"] = bool(auto), int(pmax)
            save_cfg_doc(doc)
            st.success("Saved. The next run uses these settings.")


PROFILE_LABELS = {
    "name": "Full name", "first_name": "First name", "last_name": "Last name", "email": "Email", "phone": "Phone",
    "location": "Current city", "linkedin": "LinkedIn", "portfolio": "Portfolio", "github": "GitHub",
    "years_experience": "Years of experience", "current_ctc": "Current CTC", "expected_ctc": "Expected CTC",
    "expected_ctc_floor": "Minimum expected CTC", "notice_period": "Notice period",
    "willing_to_relocate": "Open to relocating", "work_authorization": "Work authorization",
}


def page_profile():
    st.title("My details")
    st.caption("Used to fill every application form. Expected CTC = PER_JOB means it's set for each job from the salary band or market rate, never below the minimum.")
    doc = load_cfg_doc()
    p = doc["profile"]
    with st.form("profile"):
        c = st.columns(2)
        vals = {}
        for i, (k, label) in enumerate(PROFILE_LABELS.items()):
            if k in p:
                vals[k] = c[i % 2].text_input(label, str(p[k]))
        if st.form_submit_button("Save details", type="primary"):
            for k, v in vals.items():
                p[k] = v
            save_cfg_doc(doc)
            st.success("Saved. New applications use these details.")


DEFAULT_STYLE = """# How my applications should read

Write like I talk to a senior engineer I respect: plain, direct, first person.

- Short sentences. One idea each. Simple words ("used", "built", "fixed"), not "leveraged", "spearheaded", "orchestrated".
- No hype: never "passionate", "thrilled", "excited to", "cutting-edge", "dynamic", "synergy", "I am confident that".
- No em dashes. No lists of three adjectives. No "not just X but Y". No closing summary sentence.
- Say what I did and the number, then stop. If I haven't done something, say so in one line.
- It's fine to start with "I" and to sound a bit informal. Contractions are fine (I've, I'd, didn't).
- Answers to form questions: 2–5 sentences unless the form asks for more.

## Samples of my own writing (the agent copies this voice)
Paste a few emails or messages you wrote yourself below.
"""


def page_style():
    st.title("How answers are written")
    st.caption("The agent reads this before writing cover letters, form answers and follow-ups, so they sound like you.")
    text = STYLE_PATH.read_text() if STYLE_PATH.exists() else DEFAULT_STYLE
    new = st.text_area("Writing rules and samples", text, height=480)
    if st.button("Save", type="primary"):
        J.DATA.mkdir(exist_ok=True)
        STYLE_PATH.write_text(new)
        st.success("Saved.")


# ---------- layout ----------
jobs = load_jobs()
with st.sidebar:
    st.markdown("## 💼 Job Portal")
    page = st.radio("Go to", ["Overview", "Applied", "Pending", "Responses", "Where I search", "My details", "Writing style"],
                    label_visibility="collapsed")
    st.divider()
    st.caption(f"{len(jobs)} jobs tracked · data refreshes on every click")
    if st.button("Refresh"):
        st.rerun()

if page == "Overview":
    page_overview(jobs)
elif page == "Applied":
    page_list(jobs, APPLIED + RESPONSES, "Applied", "No applications yet.")
elif page == "Pending":
    page_pending(jobs)
elif page == "Responses":
    page_list(jobs, RESPONSES, "Responses", "No replies recorded yet. When a company replies, open it under Applied and set what happened.")
elif page == "Where I search":
    page_sources()
elif page == "My details":
    page_profile()
else:
    page_style()
