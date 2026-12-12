"""Check the form and displayed build metadata against the running web service."""
import json
import os
from pathlib import Path
import shutil
from playwright.sync_api import expect, sync_playwright

out = Path("qa-output")
out.mkdir(exist_ok=True)
with sync_playwright() as pw:
    chrome = os.getenv("CHROMIUM") or shutil.which("google-chrome")
    browser = pw.chromium.launch(executable_path=chrome)
    page = browser.new_page(viewport={"width": 1100, "height": 760})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    base = "http://127.0.0.1:" + os.getenv("HOST_PORT", "8080")
    assert page.goto(base).status == 200
    expect(page.locator("#server")).to_contain_text("Version v1")
    with page.expect_response(lambda r: "/api/estimate?" in r.url) as request:
        page.get_by_role("button", name="Calculate estimate").click()
    assert request.value.status == 200
    expect(page.locator("#price")).to_have_text("$7.00")
    page.screenshot(path=out / "estimate.png")
    page.get_by_label("Delivery zone").select_option("local")
    page.get_by_label("Weight in grams").fill("501")
    page.get_by_role("button", name="Calculate estimate").click()
    expect(page.locator("#price")).to_have_text("$4.50")
    page.get_by_label("Weight in grams").fill("0")
    assert not page.locator("#grams").evaluate("el => el.checkValidity()")
    assert not errors, errors
    browser.close()
result = {"regional_750_g": "$7.00", "local_501_g": "$4.50", "zero_weight_rejected": True, "browser_errors": errors}
print(json.dumps(result))
(out/"browser.json").write_text(json.dumps(result, indent=2) + "\n")
