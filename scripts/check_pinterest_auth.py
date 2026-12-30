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

from app.pinterest_auth import detect_pinterest_session


def _validate_pinterest_auth() -> dict:
    from app.adapters.pinterest import PinterestAdapter
    from app.config import reload_runtime_config_from_env

    reload_runtime_config_from_env()
    return asyncio.run(PinterestAdapter().probe_auth(force=True, max_age_sec=0))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument(
        "--validate",
        action="store_true",
        dest="validate",
        help="Run live Pinterest auth validation against network.",
    )
    parser.add_argument(
        "--save-local", action="store_true", help="Save detected session locally."
    )
    args = parser.parse_args()

    try:
        if args.validate:
            from app.runtime_status import STATUS_AUTH_OK

            with contextlib.redirect_stdout(io.StringIO()):
                result = _validate_pinterest_auth()
            safe_payload = {
                "authenticated": bool(result.get("authenticated")),
                "status": result.get("status"),
                "message": result.get("message"),
                "source": result.get("source"),
                "last_error_code": result.get("last_error_code"),
                "last_http_status": result.get("last_http_status"),
            }
            ok = safe_payload.get("status") == STATUS_AUTH_OK
        else:
            result = detect_pinterest_session()
            if args.save_local and result.get("authenticated"):
                from app.config import update_dotenv_values

                update_dotenv_values({"PINTEREST_SESS": result["session"]})
            safe_payload = {
                "authenticated": bool(result.get("authenticated")),
                "source": result.get("source"),
                "attempts": result.get("attempts") or [],
            }
            ok = bool(safe_payload.get("authenticated"))

        if args.as_json:
            print(json.dumps(safe_payload, ensure_ascii=False))
        else:
            print(
                "authenticated={0} source={1}".format(
                    safe_payload["authenticated"], safe_payload["source"] or "none"
                )
            )
            if args.validate:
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
