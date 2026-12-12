import difflib
import os
import sys
from pathlib import Path

from zerocode.adapters.groq_provider import GroqProvider
from zerocode.agent.healer import heal
from zerocode.gateway.gateway import Gateway
from zerocode.gateway.quota_tracker import ProviderQuotaConfig

key = os.environ.get("GROQ_API_KEY")
if not key:
    raise SystemExit("Set GROQ_API_KEY first.")

# Placeholder limits: set them from your Groq dashboard.
gw = Gateway(
    [GroqProvider(key)], {"groq": ProviderQuotaConfig(rpm_limit=20, tpm_limit=12000)}
)
args = [a for a in sys.argv[1:] if a != "--apply"]
apply = "--apply" in sys.argv

target = Path(args[0] if args else "examples/buggy.py")
original = target.read_text()
result = heal(target, gw)

print("FIXED" if result.fixed else "NOT FIXED", f"after {result.attempts} attempt(s)")
print(
    "".join(
        difflib.unified_diff(
            original.splitlines(True), result.code.splitlines(True), "before", "after"
        )
    )
)
print("run output:", result.output.strip())
print(f"timeline: {len(result.timeline.history())} snapshot(s); "
      f"undo goes back to the original: {result.timeline.undo() == original}")

if apply and result.fixed:
    target.with_suffix(target.suffix + ".bak").write_text(original)  # backup first
    target.write_text(result.code)
    print(f"applied. backup saved as {target.name}.bak")
elif apply:
    print("not applied: the fix did not work")
