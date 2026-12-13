import argparse

from .bootstrap import build_gateway
from .contracts.llm import LLMRequest


def main() -> None:
    parser = argparse.ArgumentParser(prog="zerocode")
    parser.add_argument("prompt", help="send a prompt through the DSA gateway")
    args = parser.parse_args()
    response = build_gateway().complete(LLMRequest(args.prompt, max_tokens=300))
    print(f"[{response.provider}] {response.text}")


if __name__ == "__main__":
    main()
