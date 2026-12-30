"""Optional offline Playwright check. A temporary Chromium profile, no account or network."""

import os
import shutil
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def check(temp):
    shutil.copytree(
        ROOT / "app", temp / "app", ignore=shutil.ignore_patterns("__pycache__")
    )
    shutil.copyfile(ROOT / "VERSION", temp / "VERSION")
    sys.path.insert(0, str(temp))
    for key in list(os.environ):
        if key.startswith(
            ("PINTEREST_", "ENABLE_", "DEEPSEEK_", "OPENAI_", "CLAUDE_", "RBF_")
        ):
            os.environ.pop(key)
    os.environ.update(
        PINTEREST_ENABLED="0", RBF_OUTPUT_ROOT=str(temp / "boards"), DEEPSEEK_SKIP="1"
    )
    from app import boards, config, exporter
    from app.main import app

    with TestClient(app) as client, sync_playwright() as pw:
        for name, size, color in [
            ("arm", (340, 410), "teal"),
            ("leg", (410, 265), "orange"),
        ]:
            Image.new("RGB", size, color).save(config.LIBRARY_DIR / (name + ".png"))
        sid = boards.create_board("模型 </script>")
        for name, category in [("arm", "手臂"), ("leg", "腿部")]:
            client.portal.call(
                boards.import_images, sid, [name + ".png"], category, "观察转轴"
            )
        folder = exporter.export_board(sid)
        browser = pw.chromium.launch(
            channel="msedge",
            headless=True,
            args=[
                "--disable-background-networking",
                "--disable-sync",
                "--host-resolver-rules=MAP * ~NOTFOUND",
            ],
        )
        page = browser.new_page(offline=True)
        page.set_default_timeout(6000)
        errors, external = [], []
        page.on("pageerror", lambda err: errors.append(str(err)))

        def route(req):
            url = req.request.url
            if url.startswith("file:"):
                return req.continue_()
            if not url.startswith("http://testserver/"):
                external.append(url.split("?")[0])
                return req.abort()
            response = client.request(
                req.request.method,
                url,
                content=req.request.post_data_buffer,
                headers={"content-type": "application/json"},
            )
            req.fulfill(
                status=response.status_code,
                body=response.content,
                content_type=response.headers.get(
                    "content-type", "application/octet-stream"
                ),
            )

        page.route("**/*", route)
        page.goto((folder / "index.html").as_uri())
        assert page.locator("article").count() == 2
        assert page.locator("article img").evaluate_all(
            "imgs=>imgs.every(i=>i.naturalWidth>0)"
        )
        page.locator("nav button").nth(1).click()
        assert (
            page.locator("article").count() == 1
            and "观察转轴" in page.locator("article").inner_text()
        )
        page.locator(".open").click()
        assert page.locator("dialog").is_visible()
        page.keyboard.press("Escape")
        assert not page.locator("dialog").is_visible()
        previous = page.locator("body").get_attribute("class")
        page.locator("#theme").click()
        assert previous != page.locator("body").get_attribute("class")
        page.set_viewport_size({"width": 375, "height": 820})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not external and not errors, (external, errors)
        print(
            "file:// OK: images, categories, reason, dialog, Escape, theme, 375px, no remote request"
        )
        page.set_viewport_size({"width": 1280, "height": 860})
        page.goto("http://testserver/")
        for state, label in [
            ("endpoint_changed", "Pinterest 接口返回 404"),
            ("unauthenticated", "Pinterest 尚未登录"),
            ("auth_failed", "Pinterest 需检查登录或验证"),
        ]:
            page.evaluate(
                "state => { appStatus = {pinterest: {status: state}}; renderPinterestStatus(); }",
                state,
            )
            assert page.locator("#pinterest-status-text").inner_text() == label
        page.locator("#chip-ai").click()
        assert page.locator(".ai-provider-tab").count() == 3
        page.locator("#ai-config-close").click()
        page.locator("#hero-input").fill("arm")
        page.locator("#hero-go").click()
        page.locator("article.img-card").click()
        page.wait_for_selector('article[data-state="saved"]')
        with page.expect_download() as download:
            page.locator("#btn-export-saved").click()
        assert download.value.path().read_bytes().startswith(b"PK")
        page.locator("article.img-card").click(modifiers=["Shift"])
        page.wait_for_selector("article.img-card", state="detached")
        assert page.locator("#btn-export-saved").is_disabled()
        assert not errors, errors
        print("workbench OK: AI tabs, local search, favorite, ZIP, discard")
        browser.close()


if __name__ == "__main__":
    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    os.environ["TMP"] = os.environ["TEMP"] = str(cache)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        check(Path(tmp))
