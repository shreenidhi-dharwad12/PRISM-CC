"""Browser smoke test of the dashboard (Playwright + Chrome). Takes a screenshot of every page.

    python scripts/ui_smoke.py [--url http://localhost:8080] [--out docs/screenshots]
"""
import argparse
import os
import sys

from playwright.sync_api import sync_playwright

PAGES = [("/", "Overview"), ("/workloads", "Workloads and fingerprints"), ("/experiments", "Experiments"), ("/runs", "Runs"),
         ("/datasets", "Datasets"), ("/models", "Models"), ("/scheduler", "Live scheduler"), ("/decisions", "Scheduling decisions"),
         ("/evaluation", "Online A/B evaluation"), ("/jobs", "Background jobs"), ("/admin", "Administration")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8080")
    ap.add_argument("--out", default="docs/screenshots")
    ap.add_argument("--chrome", default=os.environ.get("CHROME_PATH"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=a.chrome) if a.chrome else p.chromium.launch()
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.on("pageerror", lambda e: errors.append(f"page error: {e}"))
        pg.on("console", lambda m: m.type == "error" and errors.append(f"console: {m.text}"))
        pg.goto(a.url + "/login")
        pg.wait_for_load_state("networkidle")
        pg.screenshot(path=f"{a.out}/login.png")
        pg.fill("#email", "admin@prism.local")
        pg.fill("#password", os.environ.get("PRISM_ADMIN_PASSWORD", "admin-change-me"))
        pg.click("button:has-text('Sign in')")
        pg.wait_for_selector("text=Live", timeout=15000)
        for path, heading in PAGES:
            pg.goto(a.url + path)
            pg.wait_for_selector(f"h1:has-text('{heading}')", timeout=15000)
            pg.wait_for_load_state("networkidle")
            pg.wait_for_timeout(1200)
            name = (path.strip("/") or "overview")
            pg.screenshot(path=f"{a.out}/{name}.png", full_page=True)
            print("ok", path)
        # interaction: explain + submit a pod on the live scheduler page
        pg.goto(a.url + "/scheduler")
        pg.wait_for_selector("h1:has-text('Live scheduler')")
        pg.click("button[title='Reset cluster']")
        pg.click("button:has-text('Confirm')")
        pg.wait_for_timeout(800)
        pg.click("button:has-text('Explain scores')")
        pg.wait_for_selector("text=Harm to pods already there", timeout=10000)
        pg.click("button:has-text('Create pod')")
        pg.wait_for_selector("text=NodeResourcesFit", timeout=10000)
        pg.wait_for_timeout(1000)
        pg.screenshot(path=f"{a.out}/scheduler-interaction.png", full_page=True)
        print("ok scheduler interaction")
        # dark theme
        pg.click("button[aria-label='toggle theme']")
        for path in ["/", "/runs", "/models", "/scheduler"]:
            pg.goto(a.url + path)
            pg.wait_for_load_state("networkidle")
            pg.wait_for_timeout(1200)
            pg.screenshot(path=f"{a.out}/dark-{path.strip('/') or 'overview'}.png", full_page=True)
        pg.click("button[aria-label='toggle theme']")
        print("ok dark theme")
        # workload detail drawer with the call graph
        pg.goto(a.url + "/workloads")
        pg.locator("tbody tr", has_text="online-boutique").first.click()
        pg.wait_for_selector("text=Service call graph", timeout=10000)
        pg.wait_for_timeout(1500)
        pg.screenshot(path=f"{a.out}/workload-detail.png")
        print("ok workload drawer")
        pg.keyboard.press("Escape")
        # viewer cannot see write controls or the admin page
        pg.click("button[aria-label='Log out']")
        pg.fill("#email", "viewer@prism.local")
        pg.fill("#password", "viewer-pass")
        pg.click("button:has-text('Sign in')")
        pg.wait_for_selector("text=Live", timeout=15000)
        pg.goto(a.url + "/models")
        pg.wait_for_selector("h1:has-text('Models')")
        pg.wait_for_timeout(800)
        assert pg.locator("button:has-text('Activate')").count() == 0, "viewer sees Activate"
        assert pg.locator("aside >> text=Admin").count() == 0 and pg.locator("option[value='/admin']").count() == 0, "viewer sees Admin link"
        print("ok viewer has read-only UI")
        b.close()
    real = [e for e in errors if "401" not in e]
    for e in real:
        print("ERROR", e)
    sys.exit(1 if real else 0)


if __name__ == "__main__":
    main()
