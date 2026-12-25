"""Run a snippet against one tab of the agent Chrome.
drive.py TAB_SUBSTR 'python statements using p' [WAIT_MS]   (or @file.py instead of the statements)
Runs them with `p` = the first tab whose URL contains TAB_SUBSTR, then prints the page text.
Run from the project folder."""
import sys, os
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "portal_tools")]
import browser
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b = pw.chromium.connect_over_cdp(browser.CDP)
    p = [x for x in b.contexts[0].pages if sys.argv[1] in x.url][0]
    p.set_default_timeout(8000)
    import os
    if os.environ.get("FRONT") == "1":  # parallel lanes share one window: don't steal focus unless asked
        p.bring_to_front()
    try:
        exec(open(sys.argv[2][1:]).read() if sys.argv[2].startswith("@") else sys.argv[2])
    except Exception as e:
        print("ERR", type(e).__name__, str(e).splitlines()[0])
    p.wait_for_timeout(int(sys.argv[3]) if len(sys.argv) > 3 else 3000)
    print("URL", p.url)
    print("\n".join(l for l in p.locator("body").inner_text().splitlines() if l.strip())[:3000])
