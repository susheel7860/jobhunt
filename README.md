# jobhunt

A job-search agent for [Claude Code](https://claude.com/claude-code). Type `/jobhunt` and it:

1. **Finds** open roles on company job boards (Greenhouse, Lever, Ashby), the web, and job sites (Naukri, LinkedIn, Instahyre, Wellfound, Indeed and others).
2. **Scores** each one 0–100 against your resume and skips weak matches.
3. **Tailors** a one-page resume per job. It only reorders and rewords facts already on your resume, and never changes a number, title or date. It also writes a cover letter and form answers in your own voice.
4. **Applies** through its own Chrome window: it fills the form, uploads the files and submits, or waits for your OK. Logins, CAPTCHAs and declarations are always left to you.
5. **Tracks** everything in a local portal, closes the tabs of finished applications to save memory, and drafts follow-ups after 7 and 14 days.

Everything runs on your machine. Your resume, answers, tracker and application files stay in git-ignored folders.

## Requirements

- [Claude Code](https://claude.com/claude-code)
- Python 3.11+
- Google Chrome (`google-chrome` on PATH)
- `pdfinfo` (poppler)
- Linux or macOS

## Install

```bash
git clone https://github.com/<you>/jobhunt.git ~/jobhunt
cd ~/jobhunt && ./install.sh
```

`install.sh` creates the venv, copies the example files to your private copies, and installs the skill at `~/.claude/skills/jobhunt/SKILL.md`.

## Make it yours (before the first run)

| File | What to put in it |
|---|---|
| `config.toml` | Name, contact details, target titles and cities, salary floor, notice period, current employer (never applied to), `auto_submit` (start with `false`) |
| `resume.html` | Your one-page resume. It is the **only** source of facts the agent may use. |
| `data/answers.toml` | Honest answers to screening questions: years per skill (from real dates), skills you have, skills you lack, and tools you only partly know. Anything not covered is left for you to answer. |
| `data/writing_style.md` | How your writing sounds, plus two or three samples you wrote yourself |
| `data/quick_note.md` | The short note sent with job-site quick applies |
| `data/profile_pack.md` | The text for your job-site profiles, so every site says the same thing |

## Use

In Claude Code:

```
/jobhunt find          find and score only
/jobhunt               full run: find, score, tailor, apply, follow-ups, report
/jobhunt add <url>     one posting
/jobhunt apply <id>    apply to one tailored job
/jobhunt followup      draft follow-ups
/jobhunt status        counts and portal link
/jobhunt tidy          close finished tabs, keep the ones waiting on you
```

Tracker portal: `.venv/bin/streamlit run portal.py`, then open http://127.0.0.1:8501.

The helpers also work on their own:

```bash
.venv/bin/python jobagent.py -h      # tracker, PDFs, packages, follow-ups
.venv/bin/python browser.py          # agent Chrome: open, fields, fill, choose, upload, tidy, ...
```

## Safety rules built into the skill

- No invented facts. Numbers are identical in every resume version.
- Yes or No screening answers come only from `data/answers.toml`. "N+ years" questions are checked against real dates and never rounded up. If the agent can't answer a question, it stops on that job instead of guessing.
- It never types passwords, creates accounts, solves CAPTCHAs, pays, or signs NDAs, attestations or declarations.
- EEO and demographic questions get "prefer not to say".
- It never applies to your current employer or to anything in `avoid_companies`, and applies at most once per company in 60 days.
- Job sites are paced like a person: 30–60 s between applications, a per-site cap, and a stop at the first bot warning.
- `auto_submit = false` (the default) makes it stop on every filled form and ask before submitting.

You are responsible for what is sent in your name, and for following each job site's terms of use. Start with `auto_submit = false` and check the first few applications yourself.

## Tab clean-up

Long runs open many tabs.
- `browser.py tidy` closes tabs that show a submitted or thank-you page, or whose job the tracker marks applied, closed or skipped. It also closes duplicates and extra blank tabs.
- It keeps every tab that needs you: a CAPTCHA, a login or OTP screen, empty required fields, or a job still waiting to be sent.
- Setting a job to `applied` closes its tabs straight away.
- `--dry-run` shows what it would close.
- It talks to each tab directly over DevTools, so it stays fast even with 100+ tabs open.

## Layout

```
jobagent.py        tracker (data/jobs.json), board fetchers, resume PDF, application packages
browser.py         drives the agent's own Chrome over DevTools; tab clean-up
portal.py          Streamlit tracker portal
portal_tools/      job-site quick-apply scripts (Naukri, LinkedIn Easy Apply, Instahyre) + answers.py
skill/SKILL.md     the /jobhunt skill (install.sh copies it into ~/.claude/skills)
*.example.*        templates for your private files
```

## License

MIT
