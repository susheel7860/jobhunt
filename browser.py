#!/usr/bin/env python3
"""Chrome controller for the job agent

Runs a visible Chrome window with its own profile (~/.config/jobagent-chrome), so logins you
make in it are remembered and your normal Chrome is untouched. Each command attaches to that
window over the local DevTools port (127.0.0.1 only), does one thing and exits.

  .venv/bin/python browser.py run                   open the agent's Chrome window and stay attached
                                                    (Claude Code: run this as a background task so the window stays open)
  .venv/bin/python browser.py open URL              go to URL in the agent tab
  .venv/bin/python browser.py newtab URL            open URL in a new tab (prints its tab number)
  .venv/bin/python browser.py front [LABEL]          bring the tab to the front, scrolled to + outlined at LABEL
  .venv/bin/python browser.py tabs                  list tabs; prefix any command with BR_TAB=N to act on tab N
  .venv/bin/python browser.py text [N]              visible page text (first N chars, default 6000)
  .venv/bin/python browser.py fields                numbered list of form fields + buttons
  .venv/bin/python browser.py fill ID "value"       type into a text field / textarea
  .venv/bin/python browser.py choose ID "text"      dropdown / combobox: pick the option matching text
  .venv/bin/python browser.py check ID              tick a checkbox / radio
  .venv/bin/python browser.py upload ID FILE        attach a file to a file input
  .venv/bin/python browser.py click ID              click a field/button from `fields`
  .venv/bin/python browser.py click-text "Submit"   click the first visible button/link with that text
  .venv/bin/python browser.py shot FILE.png         screenshot of the page
  .venv/bin/python browser.py url                   current URL + title
  .venv/bin/python browser.py close                 close this tab (use with BR_TAB=… after a confirmed submit)
  .venv/bin/python browser.py close-job URL...       close the tabs of one job (jobagent.py set status=applied calls this)
  .venv/bin/python browser.py tidy [--dry-run] [--portals]
                                                    close finished tabs to save memory: the page shows a submitted /
                                                    thank-you message, or its URL is a job the tracker marks applied
                                                    (or closed/skipped/rejected). Tabs that need you stay open: CAPTCHA,
                                                    login/OTP, empty required fields, or a job still ready/tailored.
                                                    Job-site tabs (naukri, linkedin, …) are reused by lanes, so they are
                                                    only closed with --portals (run that when no lane is working).
IDs look like 0:12 (frame:index) and are valid until the page changes; re-run `fields` after.
Instead of an ID you can pass label text: fill "LinkedIn" URL, choose "Gender" "decline", check "Acknowledge#2" (2nd match).
"""
import json
import re
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

# Each person gets their own Chrome profile + port ([browser] in config.toml), so logins never mix.
try:
    import tomllib
    _CFG = tomllib.loads((Path(__file__).resolve().parent / "config.toml").read_text())
except (OSError, ValueError):
    _CFG = {}
_BR = _CFG.get("browser", {})
PORT = int(_BR.get("port", 9222))
PROFILE = Path(_BR.get("profile", "~/.config/jobagent-chrome")).expanduser()
CDP = f"http://127.0.0.1:{PORT}"

FIELDS_JS = r"""
(start) => {
  const vis = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return (r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none') || e.type === 'file'; };
  const txt = s => (s || '').replace(/\s+/g, ' ').trim();
  const labelOf = e => {
    if (e.type === 'file') {  // "Attach" buttons all look alike: name the upload by its group heading
      let p = e.parentElement;
      for (let k = 0; k < 7 && p; k++, p = p.parentElement) {
        const first = txt((p.innerText || '').split('\n').find(l => l.trim() && !/^(attach|upload|dropbox|google drive|enter manually|or|accepted file types.*|\(optional\))$/i.test(l.trim())) || '');
        if (first && first.length < 80) return first; } }
    if (e.id) { const l = document.querySelector(`label[for="${CSS.escape(e.id)}"]`); if (l) return txt(l.innerText); }
    if (e.getAttribute('aria-labelledby')) {
      const t = e.getAttribute('aria-labelledby').split(' ').map(i => document.getElementById(i)).filter(Boolean).map(x => x.innerText).join(' ');
      if (txt(t)) return txt(t); }
    if (e.getAttribute('aria-label')) return txt(e.getAttribute('aria-label'));
    const l = e.closest('label'); if (l) return txt(l.innerText);
    let p = e.parentElement;
    for (let i = 0; i < 4 && p; i++, p = p.parentElement) {
      const lab = p.querySelector('label, legend, [class*="label"], [class*="question"]');
      if (lab && txt(lab.innerText)) return txt(lab.innerText); }
    return txt(e.placeholder || e.name || e.innerText || '');
  };
  const out = []; let i = start;
  const els = document.querySelectorAll('input:not([type=hidden]), textarea, select, button, [role=combobox], [role=button], a[role=button], [contenteditable=true]');
  for (const e of els) {
    if (!vis(e)) continue;
    if (e.getAttribute('aria-hidden') === 'true' && e.type !== 'file') continue;  // hidden twin of a custom dropdown
    e.setAttribute('data-ja', String(i));
    const tag = e.tagName.toLowerCase();
    const type = tag === 'input' ? (e.type || 'text') : (e.getAttribute('role') || tag);
    const item = { i, tag, type, label: labelOf(e).slice(0, 140), required: !!(e.required || e.getAttribute('aria-required') === 'true') };
    if (tag === 'select') item.options = [...e.options].map(o => txt(o.text)).filter(Boolean).slice(0, 25);
    if (['checkbox', 'radio'].includes(type)) item.checked = e.checked;
    else if (tag !== 'button' && 'value' in e && e.value) item.value = String(e.value).slice(0, 60);
    if (tag === 'button' || type === 'button' || type === 'submit') item.label = txt(e.innerText || e.value || item.label).slice(0, 60);
    out.push(item); i++;
  }
  return out;
}
"""


def alive():
    try:
        urllib.request.urlopen(CDP + "/json/version", timeout=2)
        return True
    except Exception:
        return False


def start(wait=False):
    if alive():
        print("Chrome already running")
        return
    PROFILE.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(["google-chrome", f"--user-data-dir={PROFILE}", f"--remote-debugging-port={PORT}",
                      "--remote-debugging-address=127.0.0.1", "--no-first-run", "--no-default-browser-check",
                      "--window-size=1280,900",
                      # parallel apply agents each drive their own tab: keep background tabs running
                      "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                      "--disable-backgrounding-occluded-windows", "about:blank"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(40):
        if alive():
            print(f"Chrome started (profile {PROFILE})", flush=True)
            if wait:  # keep this process alive so the window survives (run it as a background task)
                proc.wait()
            return
        time.sleep(0.25)
    sys.exit("Chrome did not start")


def page_of(pw):
    if not alive():
        sys.exit("Agent Chrome is not running — run: browser.py start")
    b = pw.chromium.connect_over_cdp(CDP, timeout=120000)  # many open tabs make attaching slow
    ctx = b.contexts[0]
    pages = [p for p in ctx.pages if not p.url.startswith(("devtools://", "chrome://"))]
    tab = os.environ.get("BR_TAB")  # BR_TAB=N picks tab N (from `tabs`); default = last tab
    if tab is not None and pages:
        if tab.isdigit():
            return pages[int(tab)]
        hit = [p for p in pages if tab.lower() in p.url.lower()]  # BR_TAB=supabase → the tab whose URL contains it
        if not hit:
            sys.exit(f"no tab with {tab!r} in its URL")
        return hit[0]
    return pages[-1] if pages else ctx.new_page()


def locate(page, fid):
    if not re.fullmatch(r"\d+:\d+", fid):  # label text instead of an id: re-scan and take the first matching field
        want, nth = fid.lower(), 0
        m = re.fullmatch(r"(.*)#(\d+)", fid)  # "Acknowledge#2" = second field with that label
        if m:
            want, nth = m.group(1).lower(), int(m.group(2)) - 1
        hits = []
        for k, fr in enumerate(page.frames):
            try:
                items = fr.evaluate(FIELDS_JS, 0)
            except Exception:
                continue
            hits += [f"{k}:{it['i']}" for it in items
                     if want in it["label"].lower() and it["type"] not in ("button", "submit")]
        if len(hits) <= nth:
            sys.exit(f"no field labelled like {fid!r}")
        fid = hits[nth]
    f, _, i = fid.partition(":")
    frame = page.frames[int(f)]
    loc = frame.locator(f'[data-ja="{i}"]')
    if not loc.count():
        sys.exit(f"{fid} not found — page changed; run `fields` again")
    return frame, loc.first


# ---------- tab clean-up ----------
DONE_RE = re.compile(
    r"thank(s| you) for (applying|your application|submitting|your interest)|"
    r"application (has been |was )?(successfully )?(submitted|received|sent|complete)|"
    r"we('ve| have) received your application|successfully applied|application sent!|"
    r"your application (is|has been) (on its way|submitted|received)|you applied|applied \d+ \w+ ago|"
    r"already applied|you have applied", re.I)
ATTENTION_RE = re.compile(
    r"captcha|verify (that )?you are (a )?human|i'?m not a robot|security check|checking your browser|"
    r"enter (the )?(otp|code|verification code)|one[- ]time password|sign in to (continue|apply)|"
    r"log ?in to (continue|apply)|create (an )?account to apply|session expired", re.I)
OPEN_STATUSES = {"new", "shortlisted", "tailored", "ready"}         # still needs work → keep
DONE_STATUSES = {"applied", "followup1", "followup2", "interview", "offer", "rejected", "closed", "skipped"}
REQUIRED_EMPTY_JS = r"""() => [...document.querySelectorAll('input:not([type=hidden]):not([type=file]), textarea, select')]
  .filter(e => (e.required || e.getAttribute('aria-required') === 'true') && e.offsetParent !== null)
  .filter(e => (e.type === 'checkbox' || e.type === 'radio') ? !document.querySelector(`[name="${CSS.escape(e.name)}"]:checked`) : !String(e.value || '').trim())
  .length"""


def _norm(url):
    u = re.sub(r"[?#].*$", "", (url or "").strip().lower())
    return re.sub(r"^https?://(www\.)?", "", u).rstrip("/").removesuffix("/apply").removesuffix("/application")


def _tracker_urls():
    """normalised URL → status, from data/jobs.json (both the posting and the apply link)."""
    f = Path(__file__).resolve().parent / "data" / "jobs.json"
    try:
        jobs = json.loads(f.read_text())
    except (OSError, ValueError):
        return {}
    out = {}
    for j in (jobs.values() if isinstance(jobs, dict) else jobs):
        for k in ("apply_url", "url"):
            if j.get(k):
                # an open status wins over a done one when two jobs share a URL
                if out.get(_norm(j[k])) not in OPEN_STATUSES:
                    out[_norm(j[k])] = j.get("status", "")
    return out


def _portal_domains():
    sites = _CFG.get("portals", {}).get("sites", [])
    return {re.split(r"[/ ]", s)[0].removeprefix("www.").removeprefix("in.").removeprefix("app.") for s in sites}


def _cdp_tabs():
    return [t for t in json.loads(urllib.request.urlopen(CDP + "/json/list", timeout=10).read())
            if t.get("type") == "page" and not t["url"].startswith(("devtools://", "chrome://", "chrome-extension://"))]


def _cdp_eval(tab, expr, timeout=6):
    """Run one JS expression in one tab over its own DevTools socket: no attach to the other tabs,
    so this stays fast with 100+ tabs open (Playwright's connect_over_cdp attaches to all of them)."""
    import websocket  # pip install websocket-client
    ws = websocket.create_connection(tab["webSocketDebuggerUrl"], timeout=timeout, suppress_origin=True)
    try:
        ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {"expression": expr, "returnByValue": True}}))
        while True:
            m = json.loads(ws.recv())
            if m.get("id") == 1:
                return m.get("result", {}).get("result", {}).get("value")
    finally:
        ws.close()


def tidy(dry=False, portals=False):
    tabs = _cdp_tabs()
    status_of, portal = _tracker_urls(), _portal_domains()
    probe = "(() => { const t = document.body ? document.body.innerText.slice(0, 4000) : '';" \
            " return [t, (" + REQUIRED_EMPTY_JS + ")()]; })()"
    def read(t):
        try:
            return _cdp_eval(t, probe) or ["", 0]
        except Exception:
            return None, 0  # frozen or crashed tab: judge by URL only
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(16) as pool:  # restored tabs can take seconds each to answer: read them together
        probes = list(pool.map(read, tabs))
    seen, closed, kept = set(), [], []
    for t, (text, empty_req) in zip(tabs, probes):
        url = t["url"]
        n = _norm(url)
        why = None
        st = status_of.get(n, "")
        on_portal = any(d and d in n.split("/")[0] for d in portal)
        attention = bool(text and ATTENTION_RE.search(text))
        if url in ("about:blank", "chrome://newtab/") or not n:
            why = "blank" if "blank" in seen else None
            seen.add("blank")
        elif attention or empty_req:  # checked before duplicates, so a filled form never goes as "the copy"
            kept.append((url, "needs you: " + ("CAPTCHA/login" if attention else f"{empty_req} empty required field(s)")))
        elif on_portal and not portals:
            kept.append((url, "job-site tab (lanes reuse it; use --portals)"))
        elif n in seen:
            why = "duplicate tab"
        elif st in OPEN_STATUSES:
            kept.append((url, f"needs you: job is {st}"))
        elif text and DONE_RE.search(text):
            why = "submitted: " + DONE_RE.search(text).group(0)[:40]
        elif st in DONE_STATUSES:
            why = f"tracker: {st}"
        else:
            kept.append((url, "no sign it is finished" if text is not None else "could not read the tab"))
        seen.add(n)
        if why:
            closed.append((t, why))
    if len(closed) >= len(tabs):  # never close every tab: Chrome would quit with the last one
        closed = closed[:-1]
    for t, w in closed:
        if not dry:
            try:
                urllib.request.urlopen(f"{CDP}/json/close/{t['id']}", timeout=5).read()
            except Exception:
                pass
        print(("would close" if dry else "closed"), "|", w, "|", t["url"][:90])
    for u, w in kept:
        print("kept   |", w, "|", u[:90])
    print(f"-- {len(closed)} {'to close' if dry else 'closed'}, {len(kept)} kept of {len(tabs)} tabs")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd in ("start", "run"):
        return start(wait=cmd == "run")
    if cmd == "tidy":
        if not alive():
            sys.exit("Agent Chrome is not running")
        return tidy(dry="--dry-run" in args, portals="--portals" in args)
    if cmd == "close-job":  # called by `jobagent.py set ... status=applied`: close that job's tabs
        want = [_norm(u) for u in args]
        ids = {re.sub(r"\W", "", x) for u in args for x in re.findall(r"[A-Za-z0-9_-]{8,}", u.split("?")[0].split("/")[-1] + " " + u.split("?")[-1])}
        portal = _portal_domains()
        tabs = _cdp_tabs()
        for t in tabs:
            n = _norm(t["url"])
            if any(d and d in n.split("/")[0] for d in portal):
                continue  # lanes reuse job-site tabs
            raw = re.sub(r"\W", "", t["url"])
            if any(w and n.startswith(w) for w in want) or any(i and i in raw for i in ids):
                if len(_cdp_tabs()) > 1:
                    urllib.request.urlopen(f"{CDP}/json/close/{t['id']}", timeout=5).read()
                    print("closed |", t["url"][:90])
        return
    if cmd == "close" and os.environ.get("BR_TAB") and not os.environ["BR_TAB"].isdigit():
        hit = [t for t in _cdp_tabs() if os.environ["BR_TAB"].lower() in t["url"].lower()]  # fast path, no attach
        if not hit:
            sys.exit(f"no tab with {os.environ['BR_TAB']!r} in its URL")
        urllib.request.urlopen(f"{CDP}/json/close/{hit[0]['id']}", timeout=5).read()
        return print("closed |", hit[0]["url"][:90])
    with sync_playwright() as pw:
        page = page_of(pw)
        page.set_default_timeout(15000)
        if cmd == "newtab":
            page = page.context.new_page()
            page.goto(args[0], wait_until="domcontentloaded")
            page.wait_for_timeout(2500)
            print(len([p for p in page.context.pages if not p.url.startswith(("devtools://", "chrome://"))]) - 1, "|", page.url)
        elif cmd == "front":  # show this tab to the user, scrolled to the field labelled args[0] (optional)
            page.bring_to_front()
            if args:
                _, el = locate(page, args[0])
                el.scroll_into_view_if_needed()
                el.evaluate("e => { e.style.outline = '3px solid #e8590c'; e.style.outlineOffset = '4px'; }")
            print("front |", page.title()[:70])
        elif cmd == "tabs":
            for k, p in enumerate(x for x in page.context.pages if not x.url.startswith(("devtools://", "chrome://"))):
                print(k, "|", p.title()[:70], "|", p.url[:90])
        elif cmd == "open":
            page.goto(args[0], wait_until="domcontentloaded")
            page.wait_for_timeout(2500)
            print(page.url, "|", page.title())
        elif cmd == "url":
            print(page.url, "|", page.title())
        elif cmd == "text":
            n = int(args[0]) if args else 6000
            parts = []
            for fr in page.frames:
                try:
                    t = fr.evaluate("() => document.body ? document.body.innerText : ''")
                except Exception:
                    continue
                if t.strip():
                    parts.append(t.strip())
            print("\n\n".join(parts)[:n])
        elif cmd == "fields":
            n = 0
            for k, fr in enumerate(page.frames):
                try:
                    items = fr.evaluate(FIELDS_JS, 0)
                except Exception:
                    continue
                for it in items:
                    extra = ""
                    if "options" in it:
                        extra = " options=" + json.dumps(it["options"], ensure_ascii=False)
                    if "checked" in it:
                        extra += f" checked={it['checked']}"
                    if it.get("value"):
                        extra += f" value={it['value']!r}"
                    req = " *" if it["required"] else ""
                    print(f"{k}:{it['i']:<4} {it['type']:<10} {it['label']}{req}{extra}")
                    n += 1
            print(f"-- {n} fields")
        elif cmd == "fill":
            _, el = locate(page, args[0])
            el.click()
            el.fill(args[1])
            print("ok")
        elif cmd == "choose":
            frame, el = locate(page, args[0])
            if el.evaluate("e => e.tagName") == "SELECT":
                opts = el.evaluate("e => [...e.options].map(o => o.text.trim())")
                match = next((o for o in opts if args[1].lower() in o.lower()), None)
                if not match:
                    sys.exit(f"no option like {args[1]!r}: {opts}")
                el.select_option(label=match)
                print("selected", match)
            else:  # react-select style combobox; `choose ID ?` lists its options
                el.click()
                if args[1] != "?":
                    page.keyboard.type(args[1], delay=30)
                page.wait_for_timeout(900)
                lb = el.get_attribute("aria-controls") or el.get_attribute("aria-owns")
                opts = frame.locator(f'[id="{lb}"] [role=option]') if lb else frame.locator('[role=listbox]:visible [role=option]')
                texts = [t.strip() for t in opts.all_inner_texts()]
                if args[1] == "?":
                    page.keyboard.press("Escape")
                    print("options:", texts[:40])
                    return
                want = args[1].strip().lower()

                def best(texts):  # exact > starts-with > contains, so "India" never picks "British Indian Ocean Territory"
                    for test in (lambda t: t == want, lambda t: t.startswith(want), lambda t: want in t):
                        k = next((k for k, t in enumerate(texts) if test(t.lower())), None)
                        if k is not None:
                            return k
                    return None
                pick = best(texts)
                for _ in range(10):  # async suggestion lists (location search) arrive late
                    if pick is not None:
                        break
                    page.wait_for_timeout(500)
                    texts = [t.strip() for t in opts.all_inner_texts()]
                    pick = best(texts)
                if pick is None:
                    page.keyboard.press("Escape")
                    sys.exit(f"no option like {args[1]!r}; saw: {texts[:15]}")
                opts.nth(pick).click()
                print("chose", texts[pick])
        elif cmd == "check":
            _, el = locate(page, args[0])
            el.check(force=True)
            print("checked")
        elif cmd == "upload":
            _, el = locate(page, args[0])
            el.set_input_files(args[1])
            print("uploaded", Path(args[1]).name)
        elif cmd == "click":
            _, el = locate(page, args[0])
            el.click()
            page.wait_for_timeout(1500)
            print("clicked |", page.url)
        elif cmd == "click-text":
            el = page.get_by_role("button", name=args[0]).or_(page.get_by_role("link", name=args[0])).first
            el.click()
            page.wait_for_timeout(2000)
            print("clicked |", page.url)
        elif cmd == "close":
            u = page.url
            if len([p for p in page.context.pages if not p.url.startswith(("devtools://", "chrome://"))]) <= 1:
                page.goto("about:blank")  # the last tab: blank it instead, or Chrome quits
            else:
                page.close()
            print("closed |", u[:90])
        elif cmd == "shot":
            page.screenshot(path=args[0], full_page=True)
            print(args[0])
        else:
            sys.exit(__doc__)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # one-line errors keep the agent's context small
        sys.exit(f"ERROR {type(e).__name__}: {str(e).splitlines()[0][:300]}")
