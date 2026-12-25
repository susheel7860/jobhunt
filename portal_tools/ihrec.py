"""Record Instahyre results in the tracker: add, score, light-tailor, package.
Needs $S/ih_res.json (from ihbatch.py) and $S/ih_scores.json: {"<index>": [score, "reason", expected_lpa, "how you got the figure"]}."""
import json, subprocess, re, pathlib, sys
import os
S = os.environ.get("S", "scratch").rstrip("/") + "/"  # your working folder (lane scratch dir)
os.makedirs(S, exist_ok=True)
R=json.load(open(S+"ih_res.json")); SC=json.load(open(S+"ih_scores.json"))
done=json.load(open(S+"ih_done.json")) if pathlib.Path(S+"ih_done.json").exists() else {}
JA=[".venv/bin/python","jobagent.py"]
for i,r in R.items():
    if i in done or r["result"] not in ("applied","already applied"): continue
    slug=re.sub(r"[^a-z0-9]+","-",r["company"].lower()).strip("-")
    jdf=pathlib.Path("apps/_inbox")/f"instahyre-{slug}-{i}.txt"; jdf.write_text(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]","",r.get("jd") or "see link"))
    out=subprocess.run(JA+["add",r["url"],"--company",r["company"],"--title",r["title"],"--location",r["locations"],"--source","portal","--jd-file",str(jdf)],capture_output=True,text=True)
    m=re.search(r"([a-z0-9-]+-[0-9a-f]{6})", out.stdout+out.stderr)
    if not m: print("ADD FAIL", i, out.stdout[-100:], out.stderr[-100:]); continue
    jid=m.group(1); sc,why,lpa,how=SC[i]
    subprocess.run(JA+["set",jid,f"score={sc}","status=applied",f"reason={why}",f"confirmation=Instahyre: Application sent ({r.get('years','')})"],capture_output=True)
    subprocess.run([".venv/bin/python","portal_tools/light.py",jid,str(lpa),how],capture_output=True)
    pk=subprocess.run(JA+["package",jid],capture_output=True,text=True)
    done[i]=jid; print(jid, "|", pk.stdout.strip().split("/")[-1][:70])
    json.dump(done, open(S+"ih_done.json","w"), indent=1)
