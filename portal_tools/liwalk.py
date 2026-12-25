"""LinkedIn Easy Apply walker: exec'd by libatch.py inside drive.py, so `p` (the LinkedIn tab) exists.
Resumes per job family live in apps/_family/{llm,backend,cv}/<Name>_Resume_<FAMILY>.pdf."""
import re, json, time, os, sys
sys.path[:0] = [os.getcwd(), os.path.join(os.getcwd(), "portal_tools")]
import answers, browser, jobagent
from answers import yn, answer_q
ROOT = os.getcwd() + "/"
PREFIX = jobagent.file_prefix()
CUR_LPA = float(answers.F.get("current_ctc", 0)); CUR_MONTH = str(answers.F.get("current_monthly", ""))
def family(jd):
    j=jd.lower()
    cv=len(re.findall(r"computer vision|yolo|opencv|image|video|detection|camera", j)); llm=len(re.findall(r"llm|gen ?ai|generative|agent|rag|langchain|prompt|nlp", j)); be=len(re.findall(r"fastapi|backend|microservice|rest api|postgres|django|flask", j))
    return "cv" if cv>=3 and cv>llm else ("backend" if be>llm else "llm")
class _D:
    def count(self): return 1 if p.get_by_role("button", name=re.compile("Continue to next step|^Next$|Review your application|^Review$|^Submit application$")).count() else 0
    def inner_text(self): return p.locator("body").inner_text()
    def locator(self, sel): return p.locator(sel)
    def get_by_role(self, *a, **k): return p.get_by_role(*a, **k)
def dialog(): return _D()
def answer_field(label, kind, options, log):
    if options and set(o.lower() for o in options if o.lower()!="select an option")<= {"yes","no"}:
        a0=answer_q(label)
        return a0 if a0 in ("Yes","No") else yn(label)
    a=answer_q(label)
    if a is None and options and set(o.lower() for o in options if o.lower()!="select an option")<= {"yes","no"}:
        if re.search(r"authori[sz]ed|legally|eligible|work permit|right to work|citizen", label.lower()): a="Yes" if "india" in label.lower() else None
        elif re.search(r"sponsor|visa", label.lower()): a="Yes"
        elif re.search(r"comfortable|willing|open to|available|agree|able to|can you|do you have|have you|are you", label.lower()): a="Yes"
    if kind in ("number","text") and re.search(r"ctc|salary|compensation|lpa|lakh", label.lower()):
        exp = re.search(r"expected|desired|minimum acceptable|expectation", label.lower())
        if re.search(r"monthly|per month", label.lower()): a=str(int(float(EXPECTED_NUM)/12)) if exp else (CUR_MONTH or None)
        elif re.search(r"lakh|lpa|lacs", label.lower()): a=f"{EXPECTED_LPA:g}" if exp else f"{CUR_LPA:g}"
        else: a=EXPECTED_NUM if exp else str(int(CUR_LPA*100000))
    if a is None: return None
    if kind=="number": a=re.sub(r"[^\d.]","", a.replace("LPA","")) or a
    if a.endswith(" LPA") and kind=="text": a=a
    return a
def fill_step(log):
    d=dialog(); stuck=[]
    # fieldsets with radios
    for fs in d.locator("fieldset").all():
        radios=fs.locator("[role=radio]")
        if not radios.count(): radios=fs.locator("input[type=radio]")
        if not radios.count() or fs.locator("[aria-checked=true]").count() or fs.locator("input[type=radio]:checked").count(): continue
        lines=[l.strip() for l in fs.inner_text().split("\n") if l.strip() and l.strip()!="This field is required"]
        if len(lines)<2: continue
        n=radios.count(); labels=lines[-n:]; q=" ".join(lines[:-n])
        if not q: q=(radios.first.get_attribute("aria-label") or "").strip()
        if not q: q=fs.evaluate("e=>{let n=e.previousElementSibling; return n? n.innerText : (e.parentElement? e.parentElement.innerText.split('\\n')[0] : '')}").strip()
        if not q: continue
        a=answer_field(q, "radio", labels, log)
        if a is None: stuck.append(("radio",q,labels)); continue
        k=next((i for i,l in enumerate(labels) if l.lower()==a.lower()), None)
        if k is None: k=next((i for i,l in enumerate(labels) if a.lower() in l.lower()), None)
        if k is None: stuck.append(("radio",q,labels)); continue
        tgt=radios.nth(k)
        if tgt.evaluate("e=>e.tagName")=="INPUT":
            rid=tgt.get_attribute("id"); lb=fs.locator(f"label[for='{rid}']")
            (lb.first if lb.count() else tgt).click(force=True)
        else:
            tgt.click(); p.wait_for_timeout(300)
            if not fs.locator("[aria-checked=true]").count():
                opt=fs.get_by_text(labels[k], exact=True)
                if opt.count(): opt.first.click()
        log.append(f"radio {q[:60]} -> {labels[k]}")
    for it in p.evaluate(browser.FIELDS_JS, 0):
        if it["type"] in ("button","radio","file","checkbox") or not it["label"]: continue
        lab=it["label"].strip(); val=(it.get("value") or "").strip()
        if re.match(r"^(Search|Select language|Phone country code|Email address\*?|Message|Write a message|Start a post)$", lab): continue
        if it["type"]=="select":
            if val and val not in ("Select an option","") and not re.search(r"select an option", val, re.I): continue
            opts=it.get("options") or []
            a=answer_field(lab,"select",opts,log)
            if a is None: stuck.append(("select",lab,opts[:6])); continue
            k=next((o for o in opts if o.lower()==a.lower()), None) or next((o for o in opts if a.lower() in o.lower() or o.lower().rstrip("s") in a.lower()), None)
            if not k: stuck.append(("select",lab,opts[:6])); continue
            try: browser.locate(p, lab)[1].select_option(label=k); log.append(f"select {lab[:60]} -> {k}")
            except Exception as e: stuck.append(("select-err",lab,str(e)[:60]))
        elif it["type"] in ("text","number","textarea","tel","email"):
            if val: continue
            a=answer_field(lab, "number" if it["type"]=="number" else "text", [], log)
            if a is None: stuck.append((it["type"],lab)); continue
            try:
                e=browser.locate(p, lab)[1]; e.click(); p.keyboard.press("Control+A"); p.keyboard.type(a, delay=20); p.keyboard.press("Tab"); log.append(f"{it['type']} {lab[:60]} -> {a}")
            except Exception as e: stuck.append(("fill-err",lab,str(e)[:60]))
    return stuck
def easy_apply(url, log):
    p.goto(url, wait_until="domcontentloaded", timeout=40000); p.wait_for_timeout(5000)
    body=p.locator("body").inner_text(); i=body.find("About the job"); jd=body[i:i+6000]
    hdr=body[:1500]
    if re.search(r"Applied\s+\d|You applied|Application submitted", hdr): return "already", jd, None
    ea=p.locator("button[aria-label^='Easy Apply'], button.jobs-apply-button:has-text('Easy Apply')").first
    if not ea.count(): return "no easy apply", jd, None
    fam=family(jd); ea.click(); p.wait_for_timeout(3500)
    ca=p.get_by_role("button", name=re.compile("^Continue applying$"))
    if ca.count(): ca.first.click(); p.wait_for_timeout(3000); log.append("safety reminder dismissed")
    for step in range(10):
        d=dialog()
        if not d.count(): break
        txt=d.inner_text()
        if re.search(r"Resume\*|Upload resume", txt) and not re.search(r"Resume_"+fam.upper(), txt):
            up=d.get_by_role("button", name=re.compile("Upload resume")).first
            if up.count():
                with p.expect_file_chooser(timeout=10000) as fc: up.click()
                fc.value.set_files(f"{ROOT}apps/_family/{fam}/{PREFIX}_Resume_{fam.upper()}.pdf"); p.wait_for_timeout(5000); log.append(f"uploaded {fam} resume")
        stuck=fill_step(log)
        if stuck: log.append("STUCK "+json.dumps(stuck)[:300]); return "stuck", jd, fam
        sub=d.get_by_role("button", name=re.compile("^Submit application$"))
        if sub.count():
            fol=d.locator("input[type=checkbox]#follow-company-checkbox, input[type=checkbox][id*=follow]")
            if fol.count() and fol.first.is_checked(): d.locator("label[for='"+fol.first.get_attribute("id")+"']").click(); log.append("unfollowed")
            sub.first.click(); p.wait_for_timeout(4000)
            t=p.locator("body").inner_text()
            ok=bool(re.search(r"Application sent|application was sent|Your application was sent|Application submitted", t)) or not dialog().count()
            dl=p.locator("button[aria-label='Dismiss']")
            if dl.count(): 
                try: dl.first.click(timeout=3000)
                except Exception: pass
            return ("applied" if ok else "unknown"), jd, fam
        nb=d.get_by_role("button", name=re.compile("Continue to next step|^Next$|Review your application|^Review$"))
        if not nb.count(): log.append("no next button"); return "stuck", jd, fam
        before=p.locator("body").inner_text(); bi=before.find("Apply to")
        nb.first.click(); p.wait_for_timeout(2500)
        after=p.locator("body").inner_text(); ai=after.find("Apply to")
        err=[e for e in p.locator(".artdeco-inline-feedback--error, [role=alert], [id^=error-message]").all_inner_texts() if e.strip() and not re.search(r"success|uploaded", e, re.I)]
        if err: log.append("ERR "+str(err[:3])); return "stuck", jd, fam
        if before[bi:bi+400]==after[ai:ai+400]:
            req=re.findall(r"[^\n]*(?:required|Please enter|Please select|must)[^\n]*", after[ai:ai+3000])
            log.append("NO ADVANCE "+str(req[:4])+" | "+after[ai:ai+500].replace("\n"," / ")); return "stuck", jd, fam
    return "loop", jd, fam
def discard():
    try:
        dl=p.locator("button[aria-label='Dismiss']")
        if dl.count(): dl.first.click(); p.wait_for_timeout(1200)
        dc=p.get_by_role("button", name=re.compile("^Discard$"))
        if dc.count(): dc.first.click(); p.wait_for_timeout(800)
    except Exception: pass
