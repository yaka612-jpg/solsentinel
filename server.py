"""SolSentinel HTTP Server + 24/7 Autonomous Patrol Daemon entry point."""

from __future__ import annotations

from http.server import ThreadingHTTPServer

from solsentinel.app import SolSentinelApp, make_handler
from solsentinel.config import Settings


def main() -> None:
    settings = Settings.from_env()
    app = SolSentinelApp(settings)
    if settings.enable_bg_patrol:
        app.engine.start_background_patrol(interval_sec=settings.patrol_interval_sec)
    server = ThreadingHTTPServer((settings.host, settings.port), make_handler(app))
    print(f"SolSentinel running at http://{settings.host}:{settings.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.engine.stop_background_patrol()
        server.server_close()


if __name__ == "__main__":
    main()
