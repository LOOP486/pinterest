"""Drive the actual stdio entrypoint from another working directory without any user state."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def test_stdio(tmp_path):
    tool = tmp_path / "tool"
    shutil.copytree(
        ROOT / "app", tool / "app", ignore=shutil.ignore_patterns("__pycache__")
    )
    for name in ("run_mcp.py", "VERSION"):
        shutil.copyfile(ROOT / name, tool / name)
    library = tool / "data" / "library"
    library.mkdir(parents=True)
    for name, color in (("legs", "red"), ("arms", "blue"), ("head", "yellow")):
        Image.new("RGB", (40, 30), color).save(library / (name + ".png"))
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMROOT",
            "PATH",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
        }
    }
    env.update(PYTHONUTF8="1", RBF_OUTPUT_ROOT=str(tmp_path / "boards"))
    env["OPENAI_API_KEY"] = "FAKE_TEST_MARKER"
    messages = []

    def send(method, params, notification=False):
        message = dict(jsonrpc="2.0", method=method, params=params)
        if not notification:
            message["id"] = len(messages)
        messages.append(message)

    def call(name, **arguments):
        send("tools/call", dict(name=name, arguments=arguments))

    send(
        "initialize",
        dict(
            protocolVersion="2025-06-18",
            capabilities={},
            clientInfo=dict(name="offline", version="1"),
        ),
    )
    send("notifications/initialized", {}, True)
    send("tools/list", {})
    call("get_status")
    call("create_board", title="模型")
    call(
        "search_images", board_id=1, groups=[dict(category="待登录", queries=["test"])]
    )
    call(
        "search_images",
        board_id=1,
        source="local",
        groups=[
            dict(category="腿", queries=["legs"]),
            dict(category="臂", queries=["arms"]),
        ],
    )
    call("import_images", board_id=1, category="头", files=["head.png"])
    call("preview_images", board_id=1, image_ids=[1, 2])
    call(
        "update_board",
        board_id=1,
        edits=[
            dict(image_id=1, favorited=True, reason="支撑"),
            dict(image_id=2, discarded=True),
        ],
    )
    call("get_status", board_id=1)
    call("export_board", board_id=1, folder="../bad")
    call("export_board", board_id=1)
    # Wait for each reply before the next request to match a real client.
    import threading

    proc = subprocess.Popen(
        [sys.executable, str(tool / "run_mcp.py")],
        cwd=tmp_path,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    timer = threading.Timer(40, proc.kill)
    timer.start()
    replies = {}
    try:
        for msg in messages:
            proc.stdin.write((json.dumps(msg) + "\n").encode())
            proc.stdin.flush()
            if "id" in msg:
                line = proc.stdout.readline()
                assert b"FAKE_TEST_MARKER" not in line
                result = json.loads(line)
                assert result["id"] == msg["id"] and "error" not in result, result
                assert not result["result"].get("isError"), result
                replies[msg["id"]] = result["result"]
        extra, err = proc.communicate(timeout=10)
        assert not extra and b"FAKE_TEST_MARKER" not in err and proc.returncode == 0
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert replies[0]["protocolVersion"] == "2025-06-18"
    assert len(replies[2]["tools"]) == 7
    assert "structuredContent" in replies[3], replies[3]
    assert replies[3]["structuredContent"]["pinterest"] == "user_login_required"
    assert replies[4]["structuredContent"]["board_id"] == 1
    assert replies[5]["structuredContent"]["action"] == "user_login_required"
    assert replies[6]["structuredContent"]["added"] == 2
    assert replies[7]["structuredContent"]["added"] == 1
    assert [r["type"] for r in replies[8]["content"]] == [
        "text",
        "image",
        "text",
        "image",
    ]
    assert replies[9]["structuredContent"]["updated"] == 2
    items = replies[10]["structuredContent"]["items"]
    assert len(items) == 2 and items[0]["reason"] == "支撑"
    assert not replies[11]["structuredContent"]["ok"]
    output = replies[12]["structuredContent"]
    assert output["count"] == 2 and Path(output["index"]).is_file()
