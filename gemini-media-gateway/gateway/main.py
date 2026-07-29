"""Entrypoint: reads configuration from the environment and starts the
AudioSocket server.
"""
from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Mapping

from gateway.gemini_session import DEFAULT_MODEL, default_live_connect
from gateway.server import run_server


class ConfigError(RuntimeError):
    pass


def load_config(env: Mapping[str, str]) -> dict[str, object]:
    api_key = env.get("GEMINI_API_KEY")
    if not api_key:
        raise ConfigError("GEMINI_API_KEY environment variable is required")
    return {
        "api_key": api_key,
        "model": env.get("GEMINI_MODEL", DEFAULT_MODEL),
        "host": env.get("GATEWAY_HOST", "0.0.0.0"),
        "port": int(env.get("GATEWAY_PORT", "8090")),
    }


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    config = load_config(os.environ)
    live_connect = default_live_connect(str(config["api_key"]), str(config["model"]))
    asyncio.run(run_server(live_connect, str(config["host"]), int(config["port"])))


if __name__ == "__main__":
    main()
