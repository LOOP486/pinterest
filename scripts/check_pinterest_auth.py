import argparse
import asyncio
import contextlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.pinterest_auth import chrome_access_status, detect_pinterest_session


def _validate_pinterest_auth(candidate=None) -> dict:
    from app import config
    from app.adapters.pinterest import PinterestAdapter

    config.reload_runtime_config_from_env()
    previous = config.PINTEREST_SESS
    try:
        if candidate is not None:
            config.PINTEREST_SESS = candidate
        return asyncio.run(PinterestAdapter().probe_auth(force=True, max_age_sec=0))
    finally:
        config.PINTEREST_SESS = previous


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", dest="as_json")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--chrome-status",
        action="store_true",
        help="Check default profile access only, without reading data.",
    )
    mode.add_argument(
        "--detect-validate",
        action="store_true",
        help="Validate the detected browser session before optional saving.",
    )
    mode.add_argument(
        "--validate",
        action="store_true",
        dest="validate",
        help="Run live Pinterest auth validation against network.",
    )
    parser.add_argument(
        "--save-local", action="store_true", help="Save detected session locally."
    )
    args = parser.parse_args()
    # Saving a detected candidate always requires online verification.
    if args.save_local and not args.validate and not args.chrome_status:
        args.detect_validate = True

    try:
        if args.chrome_status:
            status = chrome_access_status()
            print(
                json.dumps({"status": status, "source": "chrome"})
                if args.as_json
                else status
            )
            return 0 if status == "available" else 2

        detected = {}
        with contextlib.redirect_stdout(io.StringIO()):
            if not args.validate:
                detected = detect_pinterest_session()
            candidate = detected.get("session")
            if args.validate:
                result = _validate_pinterest_auth()
            elif args.detect_validate and candidate:
                result = _validate_pinterest_auth(candidate)
            else:
                result = detected

        ok = bool(result.get("authenticated"))
        safe_payload = {
            "source": detected.get("source") or result.get("source"),
            "attempts": detected.get("attempts") or [],
            "status": result.get("status") or "cookie_missing",
        }
        if args.validate or args.detect_validate:
            ok = ok and result.get("status") == "auth_ok"
            for field in ("status", "message", "last_error_code", "last_http_status"):
                safe_payload[field] = result.get(field)
            if not args.validate and not candidate:
                safe_payload["status"] = "cookie_missing"
        safe_payload["authenticated"] = ok
        if args.save_local and ok and candidate:
            from app.config import update_dotenv_values

            update_dotenv_values({"PINTEREST_SESS": candidate})

        if args.as_json:
            print(json.dumps(safe_payload))
        else:
            print(
                "authenticated={0} source={1}".format(
                    safe_payload["authenticated"], safe_payload["source"] or "none"
                )
            )
            if args.validate or args.detect_validate:
                print(
                    json.dumps(
                        {
                            "status": safe_payload.get("status"),
                            "message": safe_payload.get("message"),
                            "last_error_code": safe_payload.get("last_error_code"),
                            "last_http_status": safe_payload.get("last_http_status"),
                        },
                        ensure_ascii=False,
                    )
                )
            else:
                print(
                    json.dumps(
                        {"attempts": safe_payload["attempts"]}, ensure_ascii=False
                    )
                )
        return 0 if ok else 2
    except Exception as exc:
        print(f"check_pinterest_auth failed: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
