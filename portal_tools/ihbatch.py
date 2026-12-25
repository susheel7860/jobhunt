import json, random, time, sys, re, os
import os
S = os.environ.get("S", "scratch").rstrip("/") + "/"  # your working folder (lane scratch dir)
os.makedirs(S, exist_ok=True)
L=json.load(open(S+"ih_list.json")); idx=[int(x) for x in open(S+"ih_batch.txt").read().split()]
res=json.load(open(S+"ih_res.json")) if os.path.exists(S+"ih_res.json") else {}
for n,i in enumerate(idx):
    j=L[i]; r={"title":j["title"],"company":j["company"],"url":j["url"],"locations":j["locations"]}
    try:
        p.goto(j["url"], wait_until="domcontentloaded", timeout=40000); p.wait_for_timeout(4000)
        t=p.locator("body").inner_text()
        k=t.find("\nat "+j["company"][:12]); hdr=t[max(0,k-80):k+200]; m=re.search(r"(\d+-\d+ Years)", hdr); r["years"]=m.group(1) if m else ""
        d=t.find("Job Description"); r["jd"]=t[d:d+5000]
        if "Application sent" in hdr: r["result"]="already applied"
        else:
            b=p.locator("[ng-click='submitChoice(opp, true)']").first
            if not b.count(): r["result"]="no apply button"
            else:
                b.evaluate("e=>e.click()"); p.wait_for_timeout(4000)
                t2=p.locator("body").inner_text()
                r["result"]="applied" if "Application sent" in t2 else "unknown"
                mod=p.locator(".modal:visible"); 
                if mod.count(): r["modal"]=mod.first.inner_text()[:300]
                for w in ("unusual","limit reached","too many","captcha"):
                    if w in t2.lower(): r["warning"]=w
    except Exception as e: r["result"]="error "+str(e)[:100]
    res[str(i)]=r; print(i, "|", j["company"][:20], "|", j["title"][:35], "|", r.get("years",""), "|", r["result"], "|", r.get("modal","")[:80]); sys.stdout.flush()
    json.dump(res, open(S+"ih_res.json","w"), indent=1)
    if r.get("warning"): print("WARNING", r["warning"]); break
    if n<len(idx)-1: time.sleep(random.randint(30,55))
