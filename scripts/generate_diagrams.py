#!/usr/bin/env python3
"""Render ZeroCode architecture diagrams as PNGs with Matplotlib.

Install the optional diagram dependency with ``uv sync --group docs`` then run:
    python scripts/generate_diagrams.py

All content is encoded below from the repository's current architecture; output is
raster PNG (not SVG) for quick viewing in editors and documentation.
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).resolve().parents[1] / "docs" / "diagrams"
BG = "#F7F8FA"
INK = "#192638"
MUTED = "#526174"
TEAL = "#148A83"
BLUE = "#5066C4"
AMBER = "#C7831E"
RED = "#B65152"
PALE_TEAL = "#E5F3F0"
PALE_BLUE = "#E9EDFA"
PALE_AMBER = "#FBF0DD"
WHITE = "#FFFFFF"
GRID = "#DDE3EA"


def canvas(title: str, subtitle: str):
    fig, ax = plt.subplots(figsize=(16, 9), dpi=150)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")
    ax.text(4, 94, title, fontsize=25, weight="bold", color=INK, va="top")
    ax.text(4, 88, subtitle, fontsize=11.5, color=MUTED, va="top")
    ax.text(4, 3, "ZeroCode  /  SYSTEM MAP", fontsize=8, weight="bold", color=MUTED)
    return fig, ax


def card(ax, x, y, w, h, title, body=(), color=BLUE, fill=WHITE, title_size=13, body_size=9.2):
    patch = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.65,rounding_size=2.2",
        linewidth=1.5, edgecolor=color, facecolor=fill, zorder=3,
    )
    ax.add_patch(patch)
    ax.text(x + 2, y + h - 3, title, fontsize=title_size, weight="bold", color=INK,
            ha="left", va="top", zorder=4)
    for i, line in enumerate(body):
        ax.text(x + 2, y + h - 8 - i * 4.1, line, fontsize=body_size, color=MUTED,
                ha="left", va="top", zorder=4)


def arrow(ax, start, end, label="", color=BLUE, rad=0, label_offset=(0, 0), style="-|>"):
    patch = FancyArrowPatch(
        start, end, arrowstyle=style, mutation_scale=15, linewidth=1.8,
        color=color, connectionstyle=f"arc3,rad={rad}", shrinkA=3, shrinkB=3,
        zorder=2,
    )
    ax.add_patch(patch)
    if label:
        x = (start[0] + end[0]) / 2 + label_offset[0]
        y = (start[1] + end[1]) / 2 + label_offset[1]
        ax.text(x, y, label, fontsize=8.2, color=color, weight="bold",
                ha="center", va="center", zorder=5,
                bbox={"boxstyle": "round,pad=0.25", "fc": BG, "ec": "none", "alpha": 0.96})


def finish(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / name, format="png", dpi=180, facecolor=BG,
                bbox_inches="tight", pad_inches=0.18)
    plt.close(fig)


def system_overview():
    fig, ax = canvas("ZeroCode system map", "Two distinct request paths: Streamlit uses Agno directly; the CLI uses the DSA gateway.")
    # Main agent path
    card(ax, 5, 59, 23, 19, "Streamlit UI", ["Agent chat + model picker", "Workspace IDE: edit / save", "diff / run / undo"], TEAL, PALE_TEAL)
    card(ax, 38, 62, 24, 19, "Agno Agent", ["Selected provider/model", "Chooses tools and iterates", "HITL pause for guarded actions"], BLUE, PALE_BLUE)
    card(ax, 73, 64, 22, 17, "LLM provider", ["Groq or OpenAI", "from model catalog"], AMBER, PALE_AMBER)
    arrow(ax, (28, 69), (38, 69), "prompt / reply", TEAL, label_offset=(0, 3))
    arrow(ax, (62, 74), (73, 74), "model request", BLUE, label_offset=(0, 3))
    arrow(ax, (73, 67), (62, 67), "model output", TEAL, label_offset=(0, -3))

    # Agent tools + workspace
    card(ax, 37, 31, 27, 17, "Workspace toolkit", ["Built-in read / list / search", "root-scoped inspection only"], TEAL, PALE_TEAL)
    card(ax, 70, 27, 26, 22, "ZeroCode guarded tools", ["write / edit / undo", "run_python (10s timeout)", "each requires approval"], AMBER, PALE_AMBER)
    card(ax, 5, 29, 24, 20, "Project workspace", ["Path confinement", "100 KB + Python syntax checks", "in-memory undo snapshots"], TEAL, WHITE)
    arrow(ax, (49, 62), (49, 48), "inspect / results", TEAL, label_offset=(-5, 0))
    arrow(ax, (56, 48), (56, 62), "tool results", BLUE, label_offset=(5, 0))
    arrow(ax, (64, 37), (70, 37), "mutations / run", AMBER, label_offset=(0, 3))
    arrow(ax, (70, 31), (29, 31), "validated file access", TEAL, rad=-0.12, label_offset=(0, -3))

    # Distinct DSA path ribbon
    ax.plot([5, 95], [15, 15], color=GRID, linewidth=1.2)
    ax.text(5, 11, "SEPARATE CLI / DSA PATH", color=BLUE, fontsize=9, weight="bold", va="top")
    ax.text(35, 11, "CLI  →  Gateway  →  LRU cache · quota / breaker · provider-ranking heap  →  adapter",
            color=INK, fontsize=9.5, va="top")
    finish(fig, "system-overview.png")


def request_lifecycle():
    fig, ax = canvas("Agent request lifecycle", "Agno manages the model/tool loop; Streamlit holds paused runs and gathers approval decisions.")
    card(ax, 4, 66, 17, 14, "1 · User", ["Submits request"], TEAL, PALE_TEAL)
    card(ax, 27, 66, 20, 14, "2 · Streamlit", ["agent.run(prompt)", "stores RunOutput"], BLUE, WHITE)
    card(ax, 54, 66, 20, 14, "3 · Agno Agent", ["model + tools", "chooses next step"], BLUE, PALE_BLUE)
    card(ax, 81, 66, 15, 14, "4 · Model", ["answer or", "tool call"], AMBER, PALE_AMBER, title_size=11.5, body_size=8.3)
    arrow(ax, (21, 73), (27, 73), color=TEAL)
    arrow(ax, (47, 73), (54, 73), color=BLUE)
    arrow(ax, (74, 73), (81, 73), color=BLUE)
    arrow(ax, (81, 68), (74, 68), color=TEAL)

    card(ax, 54, 40, 20, 14, "5 · Tool call", ["read / list / search", "or guarded action"], TEAL, PALE_TEAL)
    card(ax, 27, 40, 20, 14, "Approval pause", ["shows guarded tool", "and its arguments"], AMBER, PALE_AMBER)
    card(ax, 27, 14, 20, 14, "User decision", ["approve or reject", "all active requests"], AMBER, WHITE)
    card(ax, 54, 14, 20, 14, "Tool executes", ["approved action or", "unconfirmed read tool"], TEAL, PALE_TEAL)
    card(ax, 81, 14, 15, 14, "6 · Reply", ["final text shown", "in chat"], BLUE, PALE_BLUE, title_size=11.5, body_size=8)

    arrow(ax, (64, 66), (64, 54), color=BLUE)
    arrow(ax, (54, 46), (47, 46), color=AMBER)
    arrow(ax, (37, 40), (37, 28), color=AMBER)
    arrow(ax, (47, 21), (54, 21), color=AMBER)
    arrow(ax, (68, 40), (68, 28), color=TEAL)
    # Result loop routes around the left edge of the tool card, avoiding node text.
    ax.plot([54, 50, 50], [21, 21, 69], color=TEAL, linewidth=1.8, zorder=2)
    arrow(ax, (50, 69), (54, 69), color=TEAL)
    # Final reply path follows the far-right margin so it does not cross tool flow.
    ax.plot([70, 78, 98, 98], [66, 61, 61, 21], color=BLUE, linewidth=1.8, zorder=2)
    arrow(ax, (98, 21), (96, 21), color=BLUE)
    ax.text(4, 8, "A final model response exits the loop; tool output returns to the agent for the next turn.",
            fontsize=9, color=MUTED, va="center")
    finish(fig, "request-lifecycle.png")


def workspace_safety():
    fig, ax = canvas("Workspace operations & safety", "Agno handles inspection; ZeroCode owns validated writes, execution boundaries, and undo history.")
    ax.text(4, 82, "INSPECTION LANE", fontsize=9, weight="bold", color=TEAL)
    card(ax, 4, 65, 21, 14, "Agent request", ["read / list / search"], BLUE, PALE_BLUE)
    card(ax, 40, 65, 23, 14, "Workspace toolkit", ["built-in root-scoped tools"], TEAL, PALE_TEAL)
    card(ax, 76, 65, 20, 14, "Workspace data", ["read-only observations"], TEAL, WHITE)
    arrow(ax, (25, 72), (40, 72), color=BLUE)
    arrow(ax, (63, 72), (76, 72), color=TEAL)

    ax.plot([4, 96], [57, 57], color=GRID, linewidth=1.2)
    ax.text(4, 53, "MUTATION LANE", fontsize=9, weight="bold", color=AMBER)
    card(ax, 4, 34, 20, 15, "Agent or IDE", ["agent action requires", "approval; IDE is explicit"], BLUE, WHITE, body_size=8.7)
    card(ax, 32, 34, 20, 15, "Path guard", ["resolve inside root", "reject traversal / symlink"], TEAL, PALE_TEAL, body_size=8.7)
    card(ax, 60, 34, 20, 15, "ProjectWorkspace", ["size + Python syntax", "checks; snapshot history"], AMBER, PALE_AMBER, body_size=8.7)
    card(ax, 86, 34, 10, 15, "Disk", ["file"], TEAL, WHITE, title_size=11, body_size=8.3)
    arrow(ax, (24, 41), (32, 41), color=AMBER)
    arrow(ax, (52, 41), (60, 41), color=TEAL)
    arrow(ax, (80, 41), (86, 41), color=TEAL)
    arrow(ax, (86, 36), (80, 36), color=BLUE)
    ax.text(82.8, 31, "undo", fontsize=7.5, color=BLUE, ha="center")

    card(ax, 4, 11, 28, 13, "Python runner", [".py only · subprocess · 10s timeout"], AMBER, PALE_AMBER, body_size=8.5)
    card(ax, 39, 11, 57, 13, "Important limitation", ["Timeout-limited execution is not a security sandbox. Run only code you trust."], RED, WHITE, body_size=8.6)
    arrow(ax, (14, 34), (16, 24), "approved run", AMBER, label_offset=(8, 0))
    finish(fig, "workspace-safety.png")


def gateway_flow():
    fig, ax = canvas("DSA gateway request path", "CLI traffic path—separate from Streamlit’s direct Agno agent call.")
    card(ax, 5, 68, 18, 15, "CLI", ["prompt → LLMRequest"], TEAL, PALE_TEAL)
    card(ax, 34, 68, 22, 15, "Gateway", ["complete() routes now", "run_next() pops queue"], BLUE, PALE_BLUE)
    card(ax, 68, 68, 25, 15, "Response cache", ["custom LRUMap", "prompt + max_tokens key"], TEAL, WHITE)
    arrow(ax, (23, 75), (34, 75), color=TEAL)
    arrow(ax, (56, 75), (68, 75), color=BLUE)
    arrow(ax, (68, 70), (56, 70), "hit: return cached response", TEAL, rad=0.18, label_offset=(0, -4))

    card(ax, 68, 39, 25, 16, "Provider selector", ["headroom max-heap", "checks quota + breaker"], AMBER, PALE_AMBER)
    card(ax, 68, 12, 25, 15, "Provider adapter", ["GroqProvider → external API"], TEAL, PALE_TEAL)
    card(ax, 36, 39, 23, 16, "Quota + breaker", ["sliding request/token windows", "cooldown + breaker states"], BLUE, WHITE, body_size=8.5)
    card(ax, 5, 39, 23, 16, "Result + telemetry", ["success / failure / 429", "cache on success; return"], BLUE, PALE_BLUE, body_size=8.5)
    arrow(ax, (80, 68), (80, 55), "miss: estimate + rank", BLUE, label_offset=(9, 0))
    arrow(ax, (68, 47), (59, 47), color=BLUE)
    arrow(ax, (59, 51), (68, 51), color=TEAL, rad=0.2)
    arrow(ax, (80, 39), (80, 27), "selected provider", AMBER, label_offset=(9, 0))
    arrow(ax, (68, 18), (28, 43), "response / failure", TEAL, rad=-0.08, label_offset=(0, -3))
    arrow(ax, (16, 55), (40, 68), "LLMResponse", TEAL, rad=0.12, label_offset=(-2, 4))

    card(ax, 5, 12, 23, 15, "Priority queue", ["custom min-heap", "optional submit / pop"], AMBER, WHITE)
    ax.text(5, 7, "Queued requests dispatch through run_next(); direct complete() routes immediately.",
            fontsize=9, color=MUTED, va="center")
    finish(fig, "gateway-flow.png")


def main():
    system_overview()
    request_lifecycle()
    workspace_safety()
    gateway_flow()
    print(f"Rendered four PNG diagrams to {OUT}")


if __name__ == "__main__":
    main()
