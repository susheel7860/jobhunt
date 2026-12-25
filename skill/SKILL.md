---
name: jobhunt
description: End-to-end job search agent. Finds jobs (company ATS boards, web search, job sites), scores fit against your resume, tailors a one-page resume per job, writes the cover letter and form answers in your voice, applies through its own Chrome window (asks you to log in or solve CAPTCHAs), tracks status in a local portal, closes finished tabs, and drafts follow-ups. Use for /jobhunt, "find jobs", "apply to jobs", "job follow-ups", "job status".
---

# Job Hunt Agent

Everything lives in `{{JOBHUNT_HOME}}` (cd there first). Two helpers, always run with the venv Python:
- `JA` = `.venv/bin/python jobagent.py <cmd>`: sources, tracker, PDFs, prep links, application folders.
- `BR` = `.venv/bin/python browser.py <cmd>`: drives the agent's own Chrome window (its own profile from `[browser]` in config.toml; logins made there are remembered between runs and never mix with the user's normal Chrome).

Settings, profile and auto-submit flag: `config.toml`. Tracker: `data/jobs.json` (only change it through `JA`; it locks the file, so parallel writes are safe).
Facts: only the files in `[profile].facts_files` (by default the base resume). Screening answers: `data/answers.toml`. Voice: `data/writing_style.md`. Job-site profile text: `data/profile_pack.md`.
Working files: `apps/<id>/` → `resume.html`, resume PDF, `cover.md`, `answers.md`, `prep.md`, `followup.md`.
**Deliverable per application:** `applications/<date>_<Company>_<Role>/` made by `JA package <id>` → tailored resume PDF, cover letter (PDF + DOCX) and `Application_<Company>.docx` (job details, links, status, answers given, follow-up dates, interview prep, JD). Re-run `JA package <id>` after every status change.

"The user" below is the person whose job search this is. Address them directly.

## 0. First run (setup check)

Before anything else, check these exist; if one is missing, stop and tell the user what to create (see README.md):
`config.toml` (from `config.example.toml`, no `ASK` left in fields needed for the current step), the base resume (from `resume.example.html`, one page), `data/answers.toml`, `data/writing_style.md`, `data/quick_note.md`, `data/profile_pack.md`, `.venv` with `requirements.txt` installed, and `google-chrome` + `pdfinfo` on PATH. Fields marked `ASK` → ask the user once, then write the answer into config.toml.

## Modes (argument after /jobhunt)

| Arg | Does |
|---|---|
| *(none)* / `run` | everything: find (company boards + web + job sites) → score → tailor → apply on company forms (step 4) → quick-apply on profile-ready job sites (step 4b) → follow-ups → report |
| `find` | steps 1–2 only |
| `tailor <id>` | step 3 for one job |
| `apply [<id>]` | step 4 (all `tailored` jobs, or one) |
| `followup` | step 5 |
| `status` | `JA list`, then the counts and the portal link (http://127.0.0.1:8501) |
| `add <url>` | read the posting, `JA add`, then score + tailor it |
| `portals` | only the job-site part of `run` (steps 1.3 + 2 + 4b) |
| `lanes [<lane> …]` | find + apply split across parallel agents, one per job site (step 4p). `run`, `apply` and `portals` use lanes by default; add `serial` to work one site at a time |
| `tidy` | `BR tidy`: close finished tabs, keep the ones waiting on the user |
| `profiles` | step 7: bring every job-site profile in line with `data/profile_pack.md` |

## Hard rules (never break)

1. **Facts.** Resume, cover letter and answers use only facts in the files listed in `[profile].facts_files`. Never add a tool, number, title or date that isn't there. If a JD asks for something the user hasn't done, leave it out; don't stretch it.
2. **Numbers stay the same in every version.** Tailoring may change only: headline (`.sub`), summary (`.sum`), skills row order and terms inside rows (reorder, plus synonyms of things already listed), project/bullet order inside a role, and dropping bullets to fit one page. Roles, dates and metrics never change.
3. **Attribution.** Every document is the user's. Never mention Claude, AI or an assistant in any resume, letter, answer or message.
4. **Submitting.** Before clicking Submit/Apply/Send, check `[apply].auto_submit`. If `false`, stop on the filled form, show a summary of what was entered (and a screenshot path) and ask "Submit?"; submit only on a yes for *that* job. If `true`, submit without asking.
   Job sites watch for bots, so pace it like a person: at most `[apply].portal_max_per_site` applications per site per run (0 = no limit), 30–60 s between applications, never a bulk "apply to all" button, and stop that site for the run at the first warning, unusual-activity notice or CAPTCHA.
4a. **Logins: always ask.** The agent never types, asks for, or stores a password. On a login/OTP/CAPTCHA screen, stop and ask: "Chrome needs you to log in to <site>. Please log in in the agent Chrome window and reply 'done' (or 'skip')." Never use the user's normal Chrome profile.
5. **Never** create accounts or passwords, solve CAPTCHAs, pay anything, or accept terms beyond the standard application consent. EEO/demographic/disability/veteran questions → "Decline to self-identify" / "Prefer not to say". Policy attestations, NDAs and declarations (non-compete, background, sanctions) are the user's own statements: never tick or sign them; leave them and tell the user.
6. **Current employer.** Never contact or apply to `[profile].current_employer` or anything in `avoid_companies`, and never send anything from a work address. Contact email is always `[profile].email`.
7. **Expected salary is per job.** `expected_ctc = "PER_JOB"`: use the JD's salary band if there is one (aim for the upper half); otherwise estimate the market range for that role, seniority and city with a quick web search. Never go below `expected_ctc_floor`; if a band tops out under it, flag it in the report instead of applying. Write the figure and how you got it into `answers.md`. The *current* CTC is always `[profile].current_ctc`, never the floor or the expected figure; check this field on every form before submitting.
8. **Write in the user's voice.** Before writing any cover letter, form answer or follow-up, read `data/writing_style.md` and follow it. Self-check every text: no em dashes; none of leverage / spearhead / orchestrate / passionate / thrilled / excited to / cutting-edge / dynamic / synergy / "I am confident" / "not just X but Y" / three-adjective lists / a closing summary line; short first-person sentences with the plain fact and the number.
9. **Honest yes/no.** Say Yes only to what the facts support. "N+ years of X" is answered from real role dates, never rounded up; a skill not in `data/answers.toml` gets no automatic answer: stop on that job and list it for the user. A wrong Yes sent to a recruiter is worse than a skipped application.
10. **One application per company per 60 days.** Before applying, search the tracker for the company under every name variant (brand, legal name, "X (Y)", parent company).

## 1. Find

1. `JA fetch`: pulls the Greenhouse/Lever/Ashby boards in `[companies]` and keeps title/location matches.
2. Web search (send in one turn) for roles the boards miss, past 14 days, in the user's target cities/remote, built from `[search].title_include` and the profile's core skills. Prefer company career pages and ATS pages (greenhouse, lever, ashbyhq, workday, smartrecruiters, keka, darwinbox, zohorecruit). For each real, open posting: WebFetch it, save the JD text to `apps/_inbox/<slug>.txt`, then `JA add <url> --company C --title T --location L --jd-file …`. Job-site results: `--source portal`. If a board slug works, add it to `[companies]`.
3. **Job sites** in `[portals].sites`. Search all of them; quick-apply (step 4b) only on sites marked profile-ready in the "Profile update log" of `data/profile_pack.md` (run `profiles` first for the others).
   - In the agent Chrome (step 4.0): `BR newtab` the site's search URL for the target roles and cities, read with `BR text`, open promising postings, save the JD to `apps/_inbox/<slug>.txt` and `JA add … --source portal --jd-file …`. Login screen → rule 4a.
   - No Chrome: one web search per site (`site:<domain> "<title>" <cities>`), WebFetch each result; if there's no readable JD, still `JA add` it with a note "JD not readable, open link".
   - Go through every results page until the site runs out of new postings; search all nearby titles and target cities. Skip postings already in the tracker. Never lower `min_score` to get more jobs.
   - The same posting on a job site and on the company's career page → keep the company page.

## 2. Score

For each `new` job, `JA show <id>` and score 0–100:
- 40: skills/stack overlap with the facts files.
- 20: seniority fit against `[profile].years_experience`.
- 20: location/eligibility against `[search].locations` and `work_authorization` (abroad without sponsorship → cap the total at 50).
- 20: domain pull (the kinds of products in the user's preferences).
Hard zero: non-engineering roles, a core required skill the user lacks, a company in `avoid_companies`, or an application to this company in the last 60 days (rule 10).
Record: `JA set <id> score=NN status=shortlisted reason="…"` if score ≥ `min_score`, else `status=skipped`.

## 3. Tailor (every shortlisted job, highest score first; `max_tailor_per_run` caps it unless 0)

1. `mkdir -p apps/<id>` and copy the base resume to `apps/<id>/resume.html`.
2. Edit only what rule 2 allows: headline in the JD title's wording, summary leading with the 2–3 things the JD cares about most, matching skills row first, most relevant project first. Use the JD's exact words for skills the user really has (ATS keyword match).
3. `JA pdf <id>`: must print `pages=1`; if not, drop the weakest bullet and re-run.
4. `apps/<id>/cover.md`: 150–220 words, plain text that also works as an email: the company's product/problem → 2 proof points with numbers → why this team → close. Signed with name, email and phone from `[profile]`.
5. `apps/<id>/answers.md`: why this company (3 sentences), why this role, most relevant project (~120 words), expected salary (rule 7), current CTC / notice / relocation (from config), anything the JD asks specifically.
6. `apps/<id>/prep.md`: `JA prep <id>` links (if `[prep]` is set), 8 likely questions for this JD, 3 stories to lead with, and gaps to prepare an honest answer for.
7. `JA set <id> status=tailored`, then `JA package <id>`.
Helper agents tailoring in parallel each get their own scratch folder.

## 4. Apply

**4.0 Start the agent Chrome**: `BR run` **as a background task** (a foreground call gets killed and takes the window with it). Wait until `curl -s http://127.0.0.1:<port>/json/version` answers. Chrome reopens the last session's tabs, so run `BR tidy` once first. Reuse the window for the whole run.

For each `tailored` job (company forms first), highest score first:
1. `BR open <apply_url>`. Login/OTP/CAPTCHA → rule 4a. A job-site posting that redirects to a company site → treat it as a company form.
2. `BR fields` → map each field:
   - name/email/phone/location/links/notice/current CTC/relocation/work authorization → `[profile]`
   - expected salary → the figure in `answers.md` (rule 7)
   - resume upload → `BR upload <field> <folder>/<Name>_Resume_<Co>.pdf`; cover-letter upload → the cover PDF; cover-letter box → `cover.md`
   - free-text questions → `answers.md`; a new question → 2–4 sentences under rule 1, appended to `answers.md`
   - "How did you hear about us" → Careers Website / the job site's name
   - EEO → decline (rule 5); data-processing consent required to apply → tick
   Fill with `BR fill`, `BR choose` (check the printed choice), `BR check`, `BR upload`. Re-run `BR fields` after anything that changes the page.
3. Verify: `BR fields` again (every required `*` field has a value; current CTC = `[profile].current_ctc`) and `BR shot apps/<id>/form.png`.
4. Rule 4: `auto_submit = false` → summary + screenshot, `JA set <id> status=ready`, ask "Submit?". On yes (or `auto_submit = true`) → click the form's submit button.
5. Confirm: `BR text 3000` must show a thank-you/received message (or the site's "Applied" state). Then `JA set <id> status=applied confirmation="<short quote>"` and `JA package <id>`. Setting `status=applied` (or `closed`/`skipped`/`rejected`) **closes that job's tabs automatically**; if the confirmation page has another URL and is still open, `BR_TAB=<domain> BR close`. No confirmation → `status=ready`, note what the page said, move on.
6. Look for a recruiter/hiring-manager name on the posting → `JA set <id> contact="Name <linkedin-url>"`. Never guess emails.
Unfixable (unsupported widget, account required, assessment) → leave `tailored`, report it with the direct link.

**Tabs and memory:** `BR close` (with `BR_TAB=<domain>`) closes your tab. `BR tidy [--dry-run] [--portals]` closes every tab that shows a submitted/thank-you message or whose job the tracker has as applied/closed/skipped/rejected, plus duplicates and extra blank tabs; it keeps every tab that needs the user (CAPTCHA, login/OTP, empty required fields, job still shortlisted/tailored/ready). Job-site tabs that lanes reuse are only closed with `--portals`. It talks to each tab directly over DevTools, so it stays fast with 100+ tabs open.

**Form lessons:**
- `BR front` a tab before filling it when working alone (background tabs can freeze). In parallel lanes don't steal focus; the agent Chrome runs with background throttling off.
- Prefer label targets (`fill "Email" …`) over numeric ids; ids shift when the form changes.
- Ashby "Location" autocomplete may only offer countries. Ashby Yes/No buttons toggle: check `aria-pressed=true`.
- Greenhouse forms embedded in company sites: open `https://job-boards.greenhouse.io/embed/job_app?for=<slug>&token=<gh_jid>` directly. Greenhouse via Built In may ask for an emailed security code: that's the user's (rule 4a).
- Lever and many Keka/Zoho/Workable forms show a CAPTCHA on Submit → leave the tab, report it.
- Workday, iCIMS, Oracle HCM, SuccessFactors usually need an account → leave for the user with the link.

## 4p. Parallel lanes (default for `run`, `apply`, `portals`)

The main session (the **lead**) runs one helper agent per site or group of sites (a **lane**). Pacing (rule 4) is per site, so parallel lanes don't make any one site see faster traffic.

| Lane | Sites / sources | Does |
|---|---|---|
| `naukri` | naukri.com | find + score + 4b (`portal_tools/nkbatch.py`) |
| `linkedin` | linkedin.com/jobs | find + score + Easy Apply (`portal_tools/libatch.py`) |
| `instahyre` | instahyre.com | find + score + 4b (`portal_tools/ihlist.py`, `ihbatch.py`) |
| `indeed-glassdoor` | indeed, glassdoor | find + score + 4b |
| `startups` | wellfound.com, workatastartup.com | find + score + 4b, `cover.md` as the founder note |
| `remote-platforms` | arc.dev, himalayas.app, welcometothejungle.com, … | find + score + 4b |
| `boards` | remoteok, weworkremotely, remotive, builtin, HN Who is hiring, … | find + score only; company-form postings go to the company lanes |
| `company-gh` | `source=greenhouse` | steps 3 + 4 |
| `company-other` | lever, ashby, manual, redirects | steps 3 + 4 |

**Lead, before spawning:** `JA fetch` once; start Chrome (4.0) and the portal (step 6); `BR tidy`. Login pre-check: `BR newtab` each lane's site, `BR_TAB=<domain> BR text 1500`, then ask the user **one** question listing every site that shows a login screen. Spawn lanes with the Agent tool (`subagent_type: general-purpose`), all in one message, at most 6 at a time (company lanes and `boards` first).

**Lane brief** (each agent gets all of this; it has no other context):
- "You are the `<lane>` lane of /jobhunt. Read `~/.claude/skills/jobhunt/SKILL.md` (hard rules, and steps <…>) and follow it. cd `{{JOBHUNT_HOME}}`. Your sites: <list>. Your scratch folder: `<scratchpad>/lane-<lane>/`; `export S=<that folder>` before running any `portal_tools/*` script."
- **Your tab only.** `BR newtab <url>` and put `BR_TAB=<your domain>` in front of **every** `BR` command (and pass the domain to `portal_tools/drive.py`). Never close, reload or navigate other tabs.
- **Tracker:** only through `JA`. Record each application the moment it is confirmed. Notes: always `notes+="…"` (appends), never `notes=` (replaces what others wrote). Only touch jobs of your own sites/sources. Check rule 10 before every application.
- **You can't ask the user anything.** On a login/OTP/CAPTCHA, a bot warning, a question with no supported answer, or a form waiting for approval: stop that job, leave the tab, and list it under **NEEDS USER** with the tab domain and what's needed.
- **Final report** (short): one line per job: `id · company · role · score · status · apply link`; counts; NEEDS USER; errors.

**Lead, while lanes run and after:** each time a lane reports, run `BR tidy`. Batch NEEDS USER items into one question; after 'done', continue that lane with SendMessage. Keep a checklist file of everything waiting on the user. When all lanes are finished: `BR tidy --portals`, follow-ups (step 5) and **one** combined report (step 6).

## 4b. Job-site quick apply (profile-ready sites only)

These send the **profile resume** (`apps/_general/<Name>_Resume.pdf`), not a tailored one.
1. Only `shortlisted` jobs, highest score first; rule 4 pacing.
2. Light tailoring: `portal_tools/light.py <id> <expected> "<how>"` writes a short `cover.md` from `data/quick_note.md` and `answers.md`, and sets the general resume. LinkedIn Easy Apply allows an upload: use a family resume from `apps/_family/{llm,backend,cv}/` (headline and skills order only, facts unchanged) or tailor fully.
3. "Apply on company site" → it's a company form: steps 3 + 4.
4. Screening questions (Naukri chatbot, Easy Apply): answered only through `portal_tools/answers.py` from `data/answers.toml` (rule 9). A question it returns nothing for → stop on that job, leave it `shortlisted`, list it.
5. Confirm the "Applied" state, then `JA set <id> status=applied confirmation="…"` and `JA package <id>`.

Site notes: Naukri's best list is `/mnjuser/recommendedjobs`; `#apply-button` applies directly or opens the `._chatBotContainer` drawer. Instahyre: `/candidate/opportunities/?matching=true`, "Application sent!" confirms. Foundit results are often LinkedIn mirrors. LinkedIn Easy Apply: radios are `div[role=radio]`; type values with the keyboard; salary fields want digits (full amount, or lakhs when the label says lakh); 10 steps max, then discard. Glassdoor "Easy Apply" goes through Indeed. Daily limits exist (LinkedIn, Naukri): stop that site for the day when told.

## 5. Follow-up

`JA due` lists applications past `followup_days`. For each, write `apps/<id>/followup.md`:
- **followup1** (day 7): 60–90 words: role + date applied, one proof point tied to the JD, one-line ask. Plus a ≤300-character LinkedIn note.
- **followup2** (day 14): 40–60 words: polite final nudge with one new detail.
Show the drafts; the user sends them. When the user confirms one was sent → `JA set <id> status=followup1` (or `followup2`). Replies: `status=interview` (expand `prep.md` into a full prep plan), `rejected` or `offer`.

## 6. Report (always end with this)

Make sure the portal is running (`curl -s http://127.0.0.1:8501/_stcore/health` → `ok`; if not, start `.venv/bin/streamlit run portal.py --server.headless true --server.address 127.0.0.1 --server.port 8501` as a background task) and reply with:
- counts: found / shortlisted / tailored / ready / applied / follow-ups due, and a per-lane row
- a table of the jobs touched this run: Company · Role · Score · Status · direct apply link · application folder
- anything waiting on the user (submit approvals, logins, CAPTCHAs, `ASK` fields, wrong answers that went out, follow-ups to send)
- the portal link: http://127.0.0.1:8501

## 7. Job-site profiles (`profiles` mode, and before first use of a site)

Source of truth: `data/profile_pack.md`. Never type anything onto a profile that isn't in it. For each site (the user logs in):
1. Resume → the general resume. Name, city, current title and company, total years.
2. Every job with the same titles and dates as the resume; delete duplicates and junk entries.
3. Skills (profile-pack order), summary, salary floor, notice period, relocation, remote, sponsorship.
4. Hide from the current employer where the site allows it.
5. Append a line to "Profile update log" in `profile_pack.md`.
Left to the user: logins/OTPs, CAPTCHAs, photo, gender/diversity, past salaries (never guess), declarations.
Lessons: resume parsers break dates and invent entries (re-read every entry after an upload); some sites autosave, some save per section; React inputs may need a blur (Tab) before a value sticks; never press Backspace in an empty tag box (it deletes the last tag); an unlabeled icon button can be a delete.
