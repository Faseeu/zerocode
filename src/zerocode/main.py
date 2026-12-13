"""Command-line entry point for ZeroCode."""

import argparse
import os
from pathlib import Path

from .agent.workspace import Workspace
from .app import build_gateway
from .contracts.llm import LLMRequest


def main() -> None:
    parser = argparse.ArgumentParser(prog="zerocode")
    parser.add_argument("prompt", help="send a prompt through the ZeroCode gateway")
    args = parser.parse_args()

    workspace = Workspace(Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace")).resolve())
    gateway, _agents = build_gateway(workspace)
    if not gateway.provider_names:
        raise SystemExit("Set GROQ_API_KEY or OPENAI_API_KEY to configure a model.")
    response = gateway.complete(LLMRequest(args.prompt, max_tokens=300))
    print(f"[{response.provider}] {response.text}")


if __name__ == "__main__":
    main()
