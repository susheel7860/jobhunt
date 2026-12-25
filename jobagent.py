#!/usr/bin/env python3
"""Job agent helper — job sources, tracker, resume PDFs, follow-ups, dashboard.

Claude does the judgement work (scoring, tailoring, writing, filling forms) through the
/jobhunt skill; this script does the deterministic parts so state never lives only in a chat.

  python3 jobagent.py fetch                     pull new postings from Greenhouse/Lever/Ashby boards
  python3 jobagent.py add URL --company C --title T [--location L] [--jd-file F]
  python3 jobagent.py list [--status S ...]     table of tracked jobs
  python3 jobagent.py show ID                   full record + job description
  python3 jobagent.py set ID key=value ...      update fields (status, score, reason, contact, notes, ...);
                                                key+=value appends a line (use notes+= so old notes are kept);
                                                status=applied/closed/skipped also closes that job's tabs
  python3 jobagent.py pdf ID                    render apps/ID/resume.html -> 1-page PDF
  python3 jobagent.py prep ID                   interview-prep links for this job
  python3 jobagent.py package ID                build applications/<date>_<Company>_<Role>/ (resume, cover letter, application doc)
  python3 jobagent.py due                       applications whose follow-up is due today
  python3 jobagent.py dashboard                 write data/dashboard.html
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import re
import subprocess
import sys
import tomllib
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
APPS = ROOT / "apps"
JOBS_FILE = DATA / "jobs.json"
BASE_RESUME = ROOT / "resume.html"  # default; [profile].base_resume overrides

STATUSES = ["new", "shortlisted", "skipped", "tailored", "ready", "applied",
            "followup1", "followup2", "interview", "offer", "rejected", "closed"]

# Interview-prep pages come from config.toml:
#   [prep] site = "https://your-notes.example.com/"   always = ["resume-walkthrough"]
#   [prep.pages] "system-design" = ["System design", "system design|distributed|scal"]
# A page is linked when its regex matches the job title/description (or always, if listed in `always`).


# ---------- storage ----------
def load_cfg():
    with open(ROOT / "config.toml", "rb") as f:
        return tomllib.load(f)


def base_resume():
    b = load_cfg()["profile"].get("base_resume")
    return (ROOT / b).resolve() if b else BASE_RESUME


def file_prefix():
    """Name used on generated files, e.g. Jane_Doe."""
    return re.sub(r"[^A-Za-z0-9]+", "_", load_cfg()["profile"]["name"]).strip("_")


def load_jobs():
    return json.loads(JOBS_FILE.read_text()) if JOBS_FILE.exists() else {}


def save_jobs(jobs):
    DATA.mkdir(exist_ok=True)
    tmp = JOBS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(jobs, indent=1, ensure_ascii=False))
    tmp.replace(JOBS_FILE)


def job_id(company, url):
    slug = re.sub(r"[^a-z0-9]+", "-", company.lower()).strip("-")[:20]
    return f"{slug}-{hashlib.sha1(url.encode()).hexdigest()[:6]}"


def today():
    return dt.date.today().isoformat()


def strip_html(s):
    s = html.unescape(s or "")
    s = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<li[^>]*>", "- ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()


# ---------- sources ----------
def http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 job-agent"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)


def from_greenhouse(slug):
    d = http_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    for j in d.get("jobs", []):
        yield dict(company=slug, title=j["title"], location=(j.get("location") or {}).get("name", ""),
                   url=j["absolute_url"], apply_url=j["absolute_url"], source="greenhouse",
                   posted=(j.get("updated_at") or "")[:10], jd=strip_html(j.get("content")))


def from_lever(slug):
    for j in http_json(f"https://api.lever.co/v0/postings/{slug}?mode=json"):
        c = j.get("categories", {})
        lists = "\n".join(f"{l['text']}\n{strip_html(l['content'])}" for l in j.get("lists", []))
        posted = dt.date.fromtimestamp(j["createdAt"] / 1000).isoformat() if j.get("createdAt") else ""
        yield dict(company=slug, title=j["text"], location=c.get("location") or ", ".join(c.get("allLocations", [])),
                   url=j["hostedUrl"], apply_url=j.get("applyUrl") or j["hostedUrl"], source="lever",
                   posted=posted, jd=(j.get("descriptionPlain") or "") + "\n" + lists)


def from_ashby(slug):
    d = http_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    for j in d.get("jobs", []):
        locs = [j.get("location") or ""] + [s.get("location", "") for s in j.get("secondaryLocations", [])]
        if j.get("isRemote"):
            locs.append("Remote")
        yield dict(company=slug, title=j["title"], location=", ".join(l for l in locs if l),
                   url=j["jobUrl"], apply_url=j.get("applyUrl") or j["jobUrl"], source="ashby",
                   posted=(j.get("publishedAt") or "")[:10], jd=j.get("descriptionPlain") or strip_html(j.get("descriptionHtml")))


SOURCES = {"greenhouse": from_greenhouse, "lever": from_lever, "ashby": from_ashby}


def cmd_fetch(args):
    cfg = load_cfg()
    s = cfg["search"]
    inc, exc = re.compile(s["title_include"], re.I), re.compile(s["title_exclude"], re.I)
    locs = [l.lower() for l in s["locations"]]
    remote_ok = [l.lower() for l in s.get("remote_ok", [])]

    def location_ok(loc):
        loc = loc.lower()
        if any(l in loc for l in locs):
            return True
        if "remote" not in loc:
            return False
        rest = re.sub(r"remote|[\s,;/()\-]+", "", loc)
        return not rest or any(l in loc for l in remote_ok)
    tasks = [(src, slug) for src, slugs in cfg["companies"].items() for slug in slugs]

    def pull(t):
        try:
            return t, list(SOURCES[t[0]](t[1])), None
        except Exception as e:  # one bad board must not stop the run
            return t, [], e

    jobs = load_jobs()
    known_urls = {j["url"] for j in jobs.values()}
    added, errors = [], []
    with ThreadPoolExecutor(8) as ex:
        for (src, slug), postings, err in ex.map(pull, tasks):
            if err:
                errors.append(f"{src}:{slug} -> {err}")
                continue
            for p in postings:
                if p["url"] in known_urls or not inc.search(p["title"]) or exc.search(p["title"]):
                    continue
                if not location_ok(p["location"]):
                    continue
                jid = job_id(p["company"], p["url"])
                jobs[jid] = {**p, "id": jid, "status": "new", "found": today(), "jd": p["jd"][:20000]}
                known_urls.add(p["url"])
                added.append(jid)
    save_jobs(jobs)
    print(f"{len(added)} new jobs ({len(jobs)} tracked).")
    for jid in added:
        j = jobs[jid]
        print(f"  {jid:30} {j['title'][:60]:60} | {j['location'][:40]}")
    for e in errors:
        print("  WARN", e, file=sys.stderr)


def cmd_add(args):
    jobs = load_jobs()
    jid = job_id(args.company, args.url)
    jd = Path(args.jd_file).read_text() if args.jd_file else ""
    jobs[jid] = {"id": jid, "company": args.company, "title": args.title, "location": args.location or "",
                 "url": args.url, "apply_url": args.apply_url or args.url, "source": args.source,
                 "posted": "", "jd": jd, "status": "new", "found": today()}
    save_jobs(jobs)
    print(jid)


# ---------- tracker ----------
def cmd_list(args):
    jobs = load_jobs()
    rows = [j for j in jobs.values() if not args.status or j["status"] in args.status]
    rows.sort(key=lambda j: (STATUSES.index(j["status"]), -(j.get("score") or 0)))
    for j in rows:
        print(f"{j['id']:30} {j['status']:11} {str(j.get('score', '-')):>3}  {j['company'][:14]:14} {j['title'][:55]:55} | {j['location'][:30]}")
    print(f"-- {len(rows)} jobs")


def cmd_show(args):
    j = load_jobs()[args.id]
    for k, v in j.items():
        if k != "jd":
            print(f"{k}: {v}")
    print("\n--- JOB DESCRIPTION ---\n" + (j.get("jd") or "(empty — open the URL)"))


def cmd_set(args):
    jobs = load_jobs()
    j = jobs[args.id]
    for kv in args.pairs:
        k, _, v = kv.partition("=")
        if k.endswith("+"):  # notes+="text" appends a line instead of replacing what is there
            k = k[:-1]
            v = (str(j.get(k) or "").rstrip() + "\n" + v).strip() if j.get(k) else v
        if k == "status" and v not in STATUSES:
            sys.exit(f"status must be one of {STATUSES}")
        if k == "score":
            v = int(v)
        j[k] = v
        if k == "status" and v == "applied" and not j.get("applied_at"):
            j["applied_at"] = today()
        if k == "status" and v in ("followup1", "followup2"):
            j[f"{v}_at"] = today()
    j["updated"] = today()
    save_jobs(jobs)
    print(f"{args.id}: " + ", ".join(args.pairs))
    if j.get("status") in ("applied", "closed", "skipped", "rejected") and any(kv.startswith("status=") for kv in args.pairs):
        close_job_tabs(j)


def close_job_tabs(j):
    """Finished job → close its tabs in the agent Chrome (saves memory). Runs in the background and
    does nothing when Chrome is not open; job-site tabs that lanes reuse are left alone."""
    urls = [u for u in (j.get("apply_url"), j.get("url")) if u]
    if not urls:
        return
    try:
        port = int(load_cfg().get("browser", {}).get("port", 9222))
        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1)
    except Exception:
        return
    subprocess.Popen([sys.executable, str(ROOT / "browser.py"), "close-job", *urls],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


# ---------- resume pdf ----------
def cmd_pdf(args):
    j = load_jobs()[args.id]
    src = APPS / args.id / "resume.html"
    if not src.exists():
        sys.exit(f"{src} missing — tailor first (copy of {base_resume().name})")
    co = re.sub(r"[^A-Za-z0-9]+", "_", j["company"].title()).strip("_")
    out = APPS / args.id / f"{file_prefix()}_Resume_{co}.pdf"
    subprocess.run(["google-chrome", "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={out}", src.as_uri()], check=True, capture_output=True)
    pages = re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(out)], capture_output=True, text=True).stdout)
    n = int(pages.group(1)) if pages else 0
    print(f"{out}  pages={n}")
    if n != 1:
        sys.exit("NOT ONE PAGE — shorten the tailored HTML and re-render")
    jobs = load_jobs()
    jobs[args.id]["resume_pdf"] = str(out)
    save_jobs(jobs)


# ---------- prep + follow-ups ----------
def prep_links(j):
    prep = load_cfg().get("prep", {})
    if not prep.get("site"):
        return []
    base = prep["site"].rstrip("/") + "/"
    always = set(prep.get("always", []))
    text = f"{j['title']}\n{j.get('jd', '')}".lower()
    hits = []
    for slug, (label, pat) in prep.get("pages", {}).items():
        score = 100 if slug in always or not pat else len(re.findall(pat, text))
        if score:
            hits.append((score, slug, label))
    topical = sorted((h for h in hits if h[1] not in always), reverse=True)[:7]
    chosen = [h for h in hits if h[1] in always] + topical
    return [(label, base + slug + "/") for _, slug, label in chosen]


def cmd_prep(args):
    j = load_jobs()[args.id]
    for label, url in prep_links(j):
        print(f"{label:38} {url}")


def due_followups(jobs, days):
    out = []
    for j in jobs.values():
        if not j.get("applied_at"):
            continue
        applied = dt.date.fromisoformat(j["applied_at"])
        age = (dt.date.today() - applied).days
        if j["status"] == "applied" and age >= days[0]:
            out.append((j, "followup1", age))
        elif j["status"] == "followup1" and len(days) > 1 and age >= days[1]:
            out.append((j, "followup2", age))
    return out


def cmd_due(args):
    days = load_cfg()["search"]["followup_days"]
    due = due_followups(load_jobs(), days)
    for j, step, age in due:
        print(f"{j['id']:30} {step:10} day {age:>2}  {j['company']} — {j['title']}  contact={j.get('contact', '?')}")
    print(f"-- {len(due)} follow-ups due")


# ---------- dashboard ----------
def file_link(p):
    return Path(p).as_uri() if p and Path(p).exists() else None


def cmd_dashboard(args):
    jobs = load_jobs()
    days = load_cfg()["search"]["followup_days"]
    due_ids = {j["id"]: step for j, step, _ in due_followups(jobs, days)}
    show = [j for j in jobs.values() if j["status"] not in ("new", "skipped")]
    show.sort(key=lambda j: (j["id"] not in due_ids, STATUSES.index(j["status"]), -(j.get("score") or 0)))
    counts = {s: sum(1 for j in jobs.values() if j["status"] == s) for s in STATUSES}
    e = html.escape

    cards = []
    for j in show:
        d = APPS / j["id"]
        links = [f'<a class="btn primary" href="{e(j["apply_url"])}" target="_blank">Apply</a>',
                 f'<a class="btn" href="{e(j["url"])}" target="_blank">Job post</a>']
        for label, p in [("Folder", j.get("folder")), ("Resume PDF", j.get("resume_pdf")), ("Cover letter", d / "cover.md"),
                         ("Form answers", d / "answers.md"), ("Follow-up drafts", d / "followup.md"),
                         ("Prep notes", d / "prep.md")]:
            u = file_link(p)
            if u:
                links.append(f'<a class="btn" href="{e(u)}" target="_blank">{label}</a>')
        prep = "".join(f'<a href="{e(u)}" target="_blank">{e(l)}</a>' for l, u in prep_links(j))
        due = f'<span class="due">Follow-up due ({due_ids[j["id"]]})</span>' if j["id"] in due_ids else ""
        meta = " · ".join(x for x in [j.get("location"), j.get("applied_at") and f"applied {j['applied_at']}",
                                       j.get("contact")] if x)
        cards.append(f"""<article>
<header><div><h3>{e(j['title'])}</h3><p class="co">{e(j['company'].title())} · {e(meta)}</p></div>
<div class="tags"><span class="st st-{j['status']}">{j['status']}</span><span class="score">{j.get('score', '–')}</span>{due}</div></header>
{f'<p class="why">{e(j["reason"])}</p>' if j.get("reason") else ''}
<div class="links">{''.join(links)}</div>
<details><summary>Interview prep for this role</summary><div class="prep">{prep}</div></details>
</article>""")

    summary = "".join(f'<div class="stat"><b>{counts[s]}</b><span>{s}</span></div>'
                      for s in ["new", "shortlisted", "tailored", "ready", "applied", "followup1", "followup2", "interview", "offer"])
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Job Applications</title><style>
:root{{--bg:#f7f7f5;--card:#fff;--fg:#1d1d1b;--mut:#6b6b66;--line:#e3e2dd;--acc:#2f5bd3;--due:#b4410f}}
@media (prefers-color-scheme:dark){{:root{{--bg:#151514;--card:#1f1f1d;--fg:#ecebe6;--mut:#a3a29c;--line:#34332f;--acc:#7c9cff;--due:#ff9a63}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}}
main{{max-width:980px;margin:0 auto;padding:24px 16px}}h1{{font-size:22px;margin:0 0 4px}}.sub{{color:var(--mut);margin:0 0 18px}}
.stats{{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:20px}}.stat{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px 12px;text-align:center;min-width:76px}}
.stat b{{display:block;font-size:18px}}.stat span{{font-size:12px;color:var(--mut)}}
article{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:12px}}
header{{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}}h3{{margin:0;font-size:16px}}.co{{margin:2px 0 0;color:var(--mut);font-size:13px}}
.tags{{display:flex;gap:6px;align-items:flex-start;flex-wrap:wrap}}.st,.score,.due{{font-size:12px;border-radius:99px;padding:2px 9px;border:1px solid var(--line)}}
.score{{font-variant-numeric:tabular-nums}}.due{{color:var(--due);border-color:var(--due)}}.why{{color:var(--mut);font-size:13px;margin:8px 0 0}}
.links{{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}}.btn{{font-size:13px;padding:4px 10px;border:1px solid var(--line);border-radius:6px;color:var(--fg);text-decoration:none}}
.btn.primary{{background:var(--acc);border-color:var(--acc);color:#fff}}details{{margin-top:10px;font-size:13px}}summary{{cursor:pointer;color:var(--mut)}}
.prep{{display:flex;flex-wrap:wrap;gap:4px 14px;margin-top:6px}}.prep a{{color:var(--acc)}}
</style></head><body><main><h1>Job applications</h1><p class="sub">Updated {dt.datetime.now():%d %b %Y, %H:%M} · {len(jobs)} jobs tracked</p>
<div class="stats">{summary}</div>{''.join(cards) or '<p>No shortlisted jobs yet. Run /jobhunt.</p>'}</main></body></html>"""
    out = DATA / "dashboard.html"
    DATA.mkdir(exist_ok=True)
    out.write_text(page)
    print(out.as_uri())


# ---------- application folder ----------
def _md_inline(par, text):
    """Add text to a python-docx paragraph, honouring **bold** and [label](url)."""
    for part in re.split(r"(\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))", text):
        if not part:
            continue
        if part.startswith("**"):
            par.add_run(part[2:-2]).bold = True
        elif part.startswith("["):
            label, url = re.match(r"\[([^\]]+)\]\(([^)]+)\)", part).groups()
            par.add_run(f"{label} ({url})")
        else:
            par.add_run(part)


def _md_to_docx(doc, md):
    for line in md.splitlines():
        s = line.rstrip()
        if not s.strip():
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", s)
        if m:
            doc.add_heading(m.group(2).strip(), level=min(len(m.group(1)), 3))
        elif re.match(r"^\s*[-*]\s+", s):
            _md_inline(doc.add_paragraph(style="List Bullet"), re.sub(r"^\s*[-*]\s+", "", s))
        elif re.match(r"^\s*\d+\.\s+", s):
            _md_inline(doc.add_paragraph(style="List Number"), re.sub(r"^\s*\d+\.\s+", "", s))
        else:
            _md_inline(doc.add_paragraph(), s)


def _cover_html(text):
    paras = [html.escape(p.strip()).replace("\n", "<br>") for p in re.split(r"\n\s*\n", text) if p.strip()]
    body = "".join(f"<p>{p}</p>" for p in paras if not p.lower().startswith("subject:"))
    return ("<!doctype html><html><head><meta charset='utf-8'><style>@page{size:A4;margin:22mm 22mm}"
            "body{font-family:Cambria,Caladea,serif;font-size:11pt;line-height:1.5;color:#000}"
            "p{margin:0 0 10pt}</style></head><body>" + body + "</body></html>")


def folder_name(j):
    clean = lambda s, n: re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")[:n]
    return f"{j.get('applied_at') or today()}_{clean(j['company'].title(), 20)}_{clean(j['title'], 50)}"


def cmd_package(args):
    """Build applications/<date>_<Company>_<Role>/ with resume PDF, cover letter (PDF + DOCX) and the application doc."""
    from docx import Document  # .venv only
    from docx.shared import Pt
    import shutil
    jobs = load_jobs()
    j = jobs[args.id]
    src = APPS / args.id
    if not j.get("resume_pdf") or not (src / "cover.md").exists():
        sys.exit("tailor first: needs resume_pdf and cover.md")
    old = j.get("folder")
    out = ROOT / "applications" / folder_name(j)
    if old and Path(old).exists() and Path(old) != out:
        shutil.move(old, out)  # keep one folder per job when the applied date changes its name
    out.mkdir(parents=True, exist_ok=True)
    co = re.sub(r"[^A-Za-z0-9]+", "_", j["company"].title()).strip("_")

    shutil.copy(j["resume_pdf"], out / Path(j["resume_pdf"]).name)

    cover = (src / "cover.md").read_text()
    tmp = src / "cover.html"
    tmp.write_text(_cover_html(cover))
    cover_pdf = out / f"{file_prefix()}_Cover_Letter_{co}.pdf"
    subprocess.run(["google-chrome", "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={cover_pdf}", tmp.as_uri()], check=True, capture_output=True)
    d = Document()
    d.styles["Normal"].font.name = "Cambria"
    d.styles["Normal"].font.size = Pt(11)
    for p in re.split(r"\n\s*\n", cover):
        if p.strip() and not p.strip().lower().startswith("subject:"):
            d.add_paragraph(p.strip())
    d.save(out / f"{file_prefix()}_Cover_Letter_{co}.docx")

    doc = Document()
    doc.add_heading(f"{j['company'].title()} — {j['title']}", 0)
    t = doc.add_table(rows=0, cols=2)
    t.style = "Light Grid Accent 1"
    days = load_cfg()["search"]["followup_days"]
    applied = j.get("applied_at")
    fu = (", ".join((dt.date.fromisoformat(applied) + dt.timedelta(days=n)).isoformat() for n in days)
          if applied else f"{days} days after applying")
    for k, v in [("Status", j["status"]), ("Fit score", j.get("score", "")), ("Why", j.get("reason", "")),
                 ("Location", j.get("location", "")), ("Apply link", j["apply_url"]), ("Job post", j["url"]),
                 ("Applied on", applied or "not yet"), ("Follow-ups due", fu),
                 ("Contact", j.get("contact", "not found yet")), ("Confirmation", j.get("confirmation", "")),
                 ("Resume sent", Path(j["resume_pdf"]).name), ("Cover letter", cover_pdf.name)]:
        row = t.add_row().cells
        row[0].text, row[1].text = k, str(v)
    for title, f in [("Form answers", "answers.md"), ("Interview prep", "prep.md"), ("Follow-up drafts", "followup.md")]:
        if (src / f).exists():
            doc.add_page_break()
            doc.add_heading(title, 1)
            _md_to_docx(doc, (src / f).read_text())
    doc.add_page_break()
    doc.add_heading("Job description", 1)
    for para in (j.get("jd") or "Open the job post link.").split("\n"):
        if para.strip():
            doc.add_paragraph(para.strip())
    doc.save(out / f"Application_{co}.docx")

    jobs = load_jobs()
    jobs[args.id]["folder"] = str(out)
    save_jobs(jobs)
    print(out)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch").set_defaults(fn=cmd_fetch)
    a = sub.add_parser("add")
    a.add_argument("url"); a.add_argument("--company", required=True); a.add_argument("--title", required=True)
    a.add_argument("--location"); a.add_argument("--apply-url"); a.add_argument("--jd-file"); a.add_argument("--source", default="manual")
    a.set_defaults(fn=cmd_add)
    l = sub.add_parser("list"); l.add_argument("--status", nargs="*"); l.set_defaults(fn=cmd_list)
    for name, fn in [("show", cmd_show), ("pdf", cmd_pdf), ("prep", cmd_prep), ("package", cmd_package)]:
        s = sub.add_parser(name); s.add_argument("id"); s.set_defaults(fn=fn)
    s = sub.add_parser("set"); s.add_argument("id"); s.add_argument("pairs", nargs="+"); s.set_defaults(fn=cmd_set)
    sub.add_parser("due").set_defaults(fn=cmd_due)
    sub.add_parser("dashboard").set_defaults(fn=cmd_dashboard)
    args = p.parse_args()
    if args.cmd in ("list", "show", "due", "prep"):
        return args.fn(args)
    # Several apply agents run in parallel (one per job site), so every command that writes the
    # tracker holds an exclusive lock for its whole read-modify-write; others wait their turn.
    import fcntl
    DATA.mkdir(exist_ok=True)
    with open(DATA / ".jobs.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        args.fn(args)


if __name__ == "__main__":
    main()
