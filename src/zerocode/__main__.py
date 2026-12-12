import argparse
import difflib
import os
from pathlib import Path

from .adapters.groq_provider import GroqProvider
from .agent.healer import heal
from .contracts.llm import LLMRequest
from .gateway.gateway import Gateway
from .gateway.quota_tracker import ProviderQuotaConfig
from .bootstrap import build_gateway

def cmd_heal(args) -> None:
    target = Path(args.file)
    original = target.read_text()
    result = heal(target, build_gateway())
    print("FIXED" if result.fixed else "NOT FIXED", f"after {result.attempts} attempt(s)")
    print("".join(difflib.unified_diff(original.splitlines(True),
                                       result.code.splitlines(True), "before", "after")))
    print("run output:", result.output.strip())
    if args.apply and result.fixed:
        target.with_suffix(target.suffix + ".bak").write_text(original)
        target.write_text(result.code)
        print(f"applied. backup saved as {target.name}.bak")


def cmd_ask(args) -> None:
    r = build_gateway().complete(LLMRequest(args.prompt, max_tokens=300))
    print(f"[{r.provider}] {r.text}")


def main() -> None:
    p = argparse.ArgumentParser(prog="zerocode")
    sub = p.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("heal", help="fix a crashing python file")
    h.add_argument("file")
    h.add_argument("--apply", action="store_true", help="write the fix (keeps a .bak)")
    h.set_defaults(fn=cmd_heal)
    a = sub.add_parser("ask", help="send a prompt through the gateway")
    a.add_argument("prompt")
    a.set_defaults(fn=cmd_ask)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
