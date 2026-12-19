"""Entry point: `python -m todo_app.mcp_server` serves over stdio; add `--http` for the shared endpoint."""

import argparse
import logging
import sys

from todo_app.mcp_server import config


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m todo_app.mcp_server", description=config.CLI_DESCRIPTION)
    parser.add_argument("--http", action="store_true", help=config.CLI_HTTP_HELP)
    args = parser.parse_args()

    if args.http:
        from todo_app.mcp_server.http_transport import McpHttpServer

        logging.basicConfig(level=logging.INFO, stream=sys.stderr)
        McpHttpServer().serve_forever()
        return

    from todo_app.mcp_server.server import main as serve_stdio

    serve_stdio()


if __name__ == "__main__":
    main()
