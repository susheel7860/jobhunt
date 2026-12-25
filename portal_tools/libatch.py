"""LinkedIn Easy Apply for the job ids in $S/li_batch.txt (card text in $S/li_list.json), run through drive.py on the LinkedIn tab.
Set EXPECTED_LPA in the environment for the expected-salary figure."""
import json, os, random, time, sys, re
import os
S = os.environ.get("S", "scratch").rstrip("/") + "/"  # your working folder (lane scratch dir)
os.makedirs(S, exist_ok=True)
exec(open("portal_tools/liwalk.py").read())
ids=open(S+"li_batch.txt").read().split(); L=json.load(open(S+"li_list.json"))
res=json.load(open(S+"li_res.json")) if os.path.exists(S+"li_res.json") else {}
EXPECTED_LPA=float(os.environ.get("EXPECTED_LPA", re.sub(r"[^0-9.]", "", answers.EXPECTED) or 20))
answers.set_expected(f"{EXPECTED_LPA:g} LPA"); EXPECTED_NUM=str(int(EXPECTED_LPA*100000))
for n,jid in enumerate(ids):
    log=[]; r={"card":L.get(jid,"")[:200]}
    try:
        st,jd,fam=easy_apply(f"https://www.linkedin.com/jobs/view/{jid}/", log)
        r.update({"result":st,"jd":jd,"family":fam})
        if st in ("stuck","loop","unknown"): discard()
    except Exception as e: r["result"]="error "+str(e)[:120]; discard()
    r["log"]=log; res[jid]=r; print(jid, "|", r["card"][:45], "|", r["result"], "|", r.get("family"), "|", log[-3:]); sys.stdout.flush()
    json.dump(res, open(S+"li_res.json","w"), indent=1)
    low=p.locator("body").inner_text()[:3000].lower()
    if re.search(r"unusual activity|reached (the|your) (daily )?(application )?limit|application limit|try again tomorrow", low): print("WARNING possible limit"); break
    if n<len(ids)-1: time.sleep(random.randint(30,55))
