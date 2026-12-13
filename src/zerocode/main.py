"""Command-line entry point for ZeroCode."""

import argparse
import os
from pathlib import Path

from .agent.workspace import Workspace
from .app import build_gateway
from .contracts.errors import AllProvidersFailed
from .contracts.llm import LLMRequest
from .model_config import available_models, default_model_key, provider_setup_message


def main() -> None:
    parser = argparse.ArgumentParser(prog="zerocode")
    parser.add_argument("prompt", help="send a prompt through the ZeroCode gateway")
    args = parser.parse_args()

    workspace = Workspace(Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace")).resolve())
    gateway = build_gateway(workspace)
    for label, reason in gateway.skipped_models:
        print(f"Skipped {label}: {reason}")
    if not gateway.provider_names:
        print(provider_setup_message())
        raise SystemExit(1)
    selected = default_model_key(available_models())
    if selected not in gateway.provider_names:
        selected = ""
    try:
        response = gateway.complete(LLMRequest(args.prompt, max_tokens=300), only=selected or None)
    except AllProvidersFailed as exc:
        print(f"Request failed: {exc}")
        raise SystemExit(1) from exc
    print(f"[{response.provider}] {response.text}")


if __name__ == "__main__":
    main()
