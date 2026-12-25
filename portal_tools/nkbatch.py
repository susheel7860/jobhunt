"""Naukri quick apply for the job ids in $S/batch_ids.txt (run through drive.py on the Naukri tab).
Results go to $S/batch_res.json; stops at the first warning, limit notice or CAPTCHA."""
import json, random, time, sys, re
import os
S = os.environ.get("S", "scratch").rstrip("/") + "/"  # your working folder (lane scratch dir)
os.makedirs(S, exist_ok=True)
import answers, jobagent
FLOOR = float(re.sub(r"[^0-9.]", "", jobagent.load_cfg()["profile"].get("expected_ctc_floor", "0")) or 0)
ids=open(S+"batch_ids.txt").read().split()
J=json.load(open("data/jobs.json"))
res=json.load(open(S+"batch_res.json")) if __import__("os").path.exists(S+"batch_res.json") else {}
def expected(j):
    m=re.search(r"(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?) Lacs", json.dumps(j))
    if m:
        lo,hi=float(m.group(1)),float(m.group(2)); v=max(FLOOR, round(lo+(hi-lo)*0.7)); return f"{v:g} LPA"
    return answers.EXPECTED or f"{FLOOR:g} LPA"
for n,jid in enumerate(ids):
    j=J[jid]; r={"title":j["title"],"log":[]}; EXPECTED=expected(j); answers.set_expected(EXPECTED); r["expected"]=EXPECTED
    try:
        p.goto(j["url"], wait_until="domcontentloaded", timeout=40000); p.wait_for_timeout(3500)
        if p.locator("#already-applied").count(): r["result"]="already applied"
        else:
            ap=p.locator("#apply-button, #company-site-button").first
            if not ap.count(): r["result"]="no apply button"
            else:
                label=ap.inner_text().strip(); r["button"]=label
                if "company" in label.lower() or "site" in label.lower():
                    r["result"]="company site"
                    try:
                        with p.context.expect_page(timeout=15000) as np_: ap.click()
                        newp=np_.value; newp.wait_for_load_state("domcontentloaded", timeout=20000); r["redirect"]=newp.url; newp.close()
                    except Exception as e: r["redirect"]=p.url if p.url!=j["url"] else str(e)[:80]
                else:
                    ap.click(); p.wait_for_timeout(4000)
                    r["result"]=answers.run_chatbot(p, r["log"])
                    t=p.locator("body").inner_text()[:2500].lower()
                    for w in ("unusual activity","daily limit","captcha","verify you are"):
                        if w in t: r["warning"]=w
    except Exception as e: r["result"]="error "+str(e)[:120]
    res[jid]=r; print(jid, "|", r.get("result"), "|", r.get("button",""), "|", r.get("redirect","")[:70], "|", r["log"]); sys.stdout.flush()
    json.dump(res, open(S+"batch_res.json","w"), indent=1)
    if r.get("warning"): print("WARNING stop", r["warning"]); break
    if n<len(ids)-1: time.sleep(random.randint(30,60))
