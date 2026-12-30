import asyncio
import json

import pytest
from PIL import Image
from fastapi.testclient import TestClient

from app import boards, config, db, exporter
from app import main


def test_web_board(monkeypatch):
    from fastapi.staticfiles import StaticFiles

    mount = next(
        route for route in main.app.routes if getattr(route, "path", "") == "/images"
    )
    monkeypatch.setattr(
        mount, "app", StaticFiles(directory=config.IMAGE_DIR, check_dir=False)
    )
    with TestClient(main.app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/ai/status").json()["provider"] == "deepseek"
        assert client.get("/api/status").status_code == 200
        assert (
            client.post(
                "/api/pinterest/test", headers={"origin": "https://other.invalid"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/ai/configure", json={"provider": "gpt", "api_key": "a\nb"}
            ).status_code
            == 400
        )
        Image.new("RGB", (40, 25)).save(config.LIBRARY_DIR / "armor.png")
        response = client.post("/api/search", json={"description": "armor"})
        sid = response.json()["search_id"]
        rows = client.get(f"/api/searches/{sid}").json()["items"]
        assert len(rows) == 1 and client.get(rows[0]["image_url"]).status_code == 200
        path = f"/api/images/{rows[0]['id']}"
        client.post(path, json={"favorited": True})
        zip_url = f"/api/searches/{sid}/export"
        assert client.get(zip_url).content.startswith(b"PK")
        client.post(path, json={"discarded": True})
        assert client.get(zip_url).status_code >= 400
        with db.connect() as con:
            assert con.execute("SELECT favorited FROM images").fetchone()[0] == 0
        client.post(path, json={"discarded": False, "favorited": True})
        next(config.IMAGE_DIR.glob("*.png")).unlink()
        assert client.get(zip_url).status_code >= 400
        with pytest.raises(ValueError):
            exporter.export_board(sid)


def test_output_root_precedence(tmp_path, monkeypatch):
    monkeypatch.delenv("RBF_OUTPUT_ROOT")
    monkeypatch.chdir(tmp_path.parent)
    assert config.output_root() == (tmp_path / "output" / "boards").resolve()
    local = tmp_path / "自选目录"
    config.update_dotenv_values({"RBF_OUTPUT_ROOT": str(local)})
    assert config.output_root() == local.resolve()
    monkeypatch.setenv("RBF_OUTPUT_ROOT", str(tmp_path))
    assert config.output_root() == tmp_path.resolve()
    monkeypatch.setenv("RBF_OUTPUT_ROOT", "relative")
    with pytest.raises(config.UserError):
        config.output_root()


def test_paths_and_offline_content():
    config.prepare_data()
    db.init_db()
    sid = boards.create_board("</script>模型")
    Image.new("RGB", (45, 30)).save(config.LIBRARY_DIR / "a.png")
    result = asyncio.run(
        boards.import_images(sid, ["a.png", "a.png"], "关节", "观察转轴")
    )
    assert result["added"] == 1
    for invalid in ("../a.png", "C:/bad", "x:y", "CON", "..", "//server/share", "x\\y"):
        with pytest.raises(ValueError):
            exporter.export_board(sid, folder=invalid)
    with pytest.raises(ValueError):
        asyncio.run(boards.import_images(sid, ["../a.png"], "关节", ""))
    dest = exporter.export_board(sid)
    assert dest.parent == config.output_root()
    assert dest.name.endswith("_script_模型")
    assert exporter.export_board(sid) != dest
    html = (dest / "index.html").read_text("utf-8")
    assert "</script>模型" not in html and "观察转轴" in html
    data = json.loads((dest / "board.json").read_text("utf-8"))
    assert len(data["items"]) == 1
    assert (dest / data["items"][0]["image"]).is_file()
    assert str(config.LIBRARY_DIR) not in html


@pytest.mark.parametrize(
    "response,action",
    [
        ((403, {}), "user_login_required"),
        ((302, {}), "user_login_required"),
        ((429, {}), "stop"),
        ((404, {}), "stop"),
        ((200, {"client_context": {"is_authenticated": False}}), "user_login_required"),
        ((200, {"challenge": True}), "user_login_required"),
        ((200, "<html>captcha</html>"), "user_login_required"),
    ],
)
def test_challenge_stops_remaining_queries(monkeypatch, response, action):
    import httpx

    config.prepare_data()
    db.init_db()
    monkeypatch.setenv("PINTEREST_SESS", "FAKE_TEST_MARKER")
    calls = []

    async def fake_get(self, url, **kwargs):
        assert not self.follow_redirects
        calls.append(url)
        if len(calls) == 1:
            return httpx.Response(
                200, json={"client_context": {"is_authenticated": True}, "resource_response": {"data": {}}}
            )
        code, body = response
        if isinstance(body, str):
            return httpx.Response(code, text=body)
        return httpx.Response(code, json=body)

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    group = boards.Group(category="test", queries=["one", "two", "three"])
    result = asyncio.run(
        boards.search_images(
            boards.create_board("test"), [group, group], 2, "pinterest"
        )
    )
    assert len(calls) == 2 and not result["ok"] and result["action"] == action
    assert "FAKE_TEST_MARKER" not in str(result)


def test_import_has_no_side_effects(tmp_path):
    import os, sys, subprocess

    env = dict(os.environ, RBF_DATA_DIR=str(tmp_path / "untouched"))
    code = """
import app.pinterest_auth as auth
def reject():
    raise AssertionError("browser inspection during import")
auth.detect_pinterest_session = reject
import app.config, app.services, app.main, app.mcp_server
"""
    proc = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, timeout=20
    )
    assert proc.returncode == 0 and not proc.stdout
    assert not (tmp_path / "untouched").exists()


def test_edited_board_and_wrong_board():
    config.prepare_data()
    db.init_db()
    sid = boards.create_board("草稿")
    other = boards.create_board("另一个")
    Image.new("RGB", (30, 20)).save(config.LIBRARY_DIR / "test.png")
    result = asyncio.run(boards.import_images(sid, ["test.png"], "test", ""))
    iid = result["items"][0]["id"]
    with pytest.raises(ValueError):
        boards.edit_images(other, [boards.Edit(image_id=iid, discarded=True)])
    dest = exporter.export_board(sid)
    data = json.loads((dest / "board.json").read_text("utf-8"))
    data["title"] = "修改后"
    data["items"][0]["page_url"] = "javascript:alert(1)"
    (dest / "board.json").write_text(json.dumps(data), encoding="utf-8")
    exporter.refresh(dest.name)
    html = (dest / "index.html").read_text("utf-8")
    assert "修改后" in html and "javascript:alert(1)" not in html
    assert (
        boards.public_url("https://example.org/pin/123/?test=secret")
        == "https://example.org/pin/123/"
    )
    assert boards.public_url("https://example@example.org/") == ""


def test_mock_pinterest_search_to_offline_board(monkeypatch):
    import httpx
    import io

    config.prepare_data()
    db.init_db()
    monkeypatch.setenv("PINTEREST_SESS", "FAKE_TEST_MARKER")
    png = io.BytesIO()
    Image.new("RGB", (37, 44)).save(png, "PNG")
    calls = []

    def handler(request):
        calls.append(request.url.host)
        if request.url.host == "i.pinimg.com":
            assert "cookie" not in request.headers
            return httpx.Response(200, content=png.getvalue())
        assert request.url.host == "www.pinterest.com"
        if "UserSettingsResource" in request.url.path:
            return httpx.Response(
                200, json={"client_context": {"is_authenticated": True}, "resource_response": {"data": {}}}
            )
        item = {
            "id": "120",
            "title": "参考图",
            "images": {"orig": {"url": "https://i.pinimg.com/a.png"}},
        }
        return httpx.Response(
            200, json={"resource_response": {"data": {"results": [item, item]}}}
        )

    original = httpx.AsyncClient

    def fake_client(**kwargs):
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", fake_client)
    sid = boards.create_board("模型")
    group = boards.Group(category="装甲", queries=["one", "two"], reason="观察结构")
    result = asyncio.run(boards.search_images(sid, [group], 4, "pinterest"))
    assert result["ok"] and result["added"] == 1 and len(calls) == 4
    dest = exporter.export_board(sid)
    html = (dest / "index.html").read_text("utf-8")
    assert "https://www.pinterest.com/pin/120/" in html and "观察结构" in html
    assert "FAKE_TEST_MARKER" not in html + str(result)
