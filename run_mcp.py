"""Start the local stdio server with an absolute script path from any directory."""

if __name__ == "__main__":
    import logging
    import sys
    import os
    from pathlib import Path

    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    # FastMCP looks for .env in cwd. Never take configuration from the calling project.
    os.chdir(Path(__file__).resolve().parent)
    from app.mcp_server import build_server

    build_server().run(transport="stdio")
