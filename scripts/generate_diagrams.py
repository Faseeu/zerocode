#!/usr/bin/env python3
"""Generate the repository's architecture diagrams as deterministic SVG files.

Run from the repository root: python scripts/generate_diagrams.py
The diagrams intentionally use only the Python standard library.
"""

from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parents[1] / "docs" / "diagrams"
BG = "#fbfaf7"
INK = "#202b3c"
MUTED = "#5d6b7d"
TEAL = "#138a86"
BLUE = "#5367c5"
AMBER = "#d58b24"
PALE_TEAL = "#e5f4f1"
PALE_BLUE = "#edf0fc"
PALE_AMBER = "#fff3dc"
WHITE = "#ffffff"


def start(title: str, width: int, height: int) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<defs><marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L10,5 L0,10 z" fill="#5367c5"/></marker>',
        '<marker id="teal-arrow" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L10,5 L0,10 z" fill="#138a86"/></marker></defs>',
        f'<rect width="{width}" height="{height}" fill="{BG}"/>',
        f'<text x="48" y="48" font-family="Inter,Arial,sans-serif" font-size="25" font-weight="700" fill="{INK}">{escape(title)}</text>',
    ]


def box(svg: list[str], x: int, y: int, w: int, h: int, title: str,
        lines: tuple[str, ...] = (), fill: str = WHITE, stroke: str = BLUE) -> None:
    svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
    svg.append(f'<text x="{x + 18}" y="{y + 31}" font-family="Inter,Arial,sans-serif" font-size="16" font-weight="700" fill="{INK}">{escape(title)}</text>')
    for i, line in enumerate(lines):
        svg.append(f'<text x="{x + 18}" y="{y + 56 + i * 21}" font-family="Inter,Arial,sans-serif" font-size="13" fill="{MUTED}">{escape(line)}</text>')


def arrow(svg: list[str], x1: int, y1: int, x2: int, y2: int,
          label: str = "", color: str = BLUE, bend: int = 0) -> None:
    marker = "teal-arrow" if color == TEAL else "arrow"
    if bend:
        path = f'M{x1},{y1} C{x1 + bend},{y1} {x2 + bend},{y2} {x2},{y2}'
    else:
        path = f'M{x1},{y1} L{x2},{y2}'
    svg.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.5" marker-end="url(#{marker})"/>')
    if label:
        lx, ly = (x1 + x2) // 2, (y1 + y2) // 2 - 9
        svg.append(f'<text x="{lx}" y="{ly}" text-anchor="middle" font-family="Inter,Arial,sans-serif" font-size="12" font-weight="600" fill="{color}">{escape(label)}</text>')


def finish(svg: list[str], filename: str) -> None:
    svg.append("</svg>")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / filename).write_text("\n".join(svg) + "\n", encoding="utf-8")


def system_overview() -> None:
    svg = start("ZeroCode · system map", 1120, 660)
    box(svg, 55, 125, 250, 120, "Streamlit UI", ("Agent chat + model picker", "Workspace IDE: edit / save / run / undo"), PALE_TEAL, TEAL)
    box(svg, 435, 105, 260, 125, "Agno Agent", ("Selected provider/model", "Chooses tools and iterates", "Pauses for guarded actions"), PALE_BLUE)
    box(svg, 830, 105, 235, 125, "LLM provider", ("Groq or OpenAI", "Configured in model catalog"), PALE_AMBER, AMBER)
    arrow(svg, 305, 170, 435, 170, "run / response", TEAL)
    arrow(svg, 695, 145, 830, 145, "model request", BLUE)
    arrow(svg, 830, 195, 695, 195, "model output", TEAL)
    box(svg, 435, 345, 260, 135, "Agno Workspace toolkit", ("Built-in: read / list / search", "Only these inspection tools enabled"), PALE_TEAL, TEAL)
    box(svg, 790, 345, 275, 135, "ZeroCode guarded tools", ("write / edit / undo", "run_python (10s subprocess timeout)", "mutations and execution need approval"), PALE_AMBER, AMBER)
    box(svg, 55, 345, 250, 135, "Project workspace", ("Path confinement + syntax check", "Timeline snapshots for undo"), WHITE, TEAL)
    arrow(svg, 535, 230, 535, 345, "tool calls", BLUE)
    arrow(svg, 595, 345, 595, 230, "observations", TEAL)
    arrow(svg, 695, 410, 790, 410, "guarded actions", AMBER)
    arrow(svg, 790, 455, 305, 455, "validated file operations", TEAL, bend=0)
    box(svg, 55, 535, 1010, 65, "Separate DSA gateway path", ("CLI → Gateway → cache / quota / circuit breaker / provider-ranking heap → provider adapter. Not the Streamlit Agno chat path."), PALE_BLUE)
    svg.append(f'<text x="55" y="630" font-family="Inter,Arial,sans-serif" font-size="12" fill="{MUTED}">Diagram generated from scripts/generate_diagrams.py · paths reflect current repository wiring</text>')
    finish(svg, "system-overview.svg")


def request_lifecycle() -> None:
    svg = start("Agent request · tool loop and approval", 1120, 650)
    box(svg, 55, 130, 205, 105, "1 · User", ("Submits prompt in Agent tab",), PALE_TEAL, TEAL)
    box(svg, 330, 130, 220, 105, "2 · Streamlit", ("Calls agent.run()", "keeps run response in session"), WHITE)
    box(svg, 620, 130, 225, 105, "3 · Agno Agent", ("Calls selected model", "decides response or tool use"), PALE_BLUE)
    box(svg, 900, 130, 175, 105, "4 · Model", ("Text or tool call",), PALE_AMBER, AMBER)
    arrow(svg, 260, 180, 330, 180, "prompt", TEAL)
    arrow(svg, 550, 180, 620, 180, "run", BLUE)
    arrow(svg, 845, 180, 900, 180, "request", BLUE)
    arrow(svg, 900, 220, 845, 220, "tool call / answer", TEAL)
    box(svg, 620, 320, 225, 110, "5 · Tool execution", ("Agno reads workspace, or", "ZeroCode tool acts on it"), PALE_TEAL, TEAL)
    arrow(svg, 730, 235, 730, 320, "tool requested", BLUE)
    arrow(svg, 620, 390, 550, 390, "tool result", TEAL)
    arrow(svg, 550, 390, 550, 195, "result returned to agent", TEAL, bend=-65)
    box(svg, 330, 320, 220, 110, "Approval pause", ("write / edit / run / undo", "show args; wait for decision"), PALE_AMBER, AMBER)
    arrow(svg, 620, 350, 550, 350, "if confirmation required", AMBER)
    arrow(svg, 440, 320, 440, 235, "approve or reject", AMBER)
    box(svg, 55, 320, 205, 110, "Resume run", ("Resolve every active", "requirement, then continue_run"), WHITE)
    arrow(svg, 330, 375, 260, 375, "all decisions made", AMBER)
    arrow(svg, 260, 345, 620, 235, "continue", TEAL, bend=30)
    box(svg, 330, 500, 515, 75, "6 · Final response", ("Agent returns final text → Streamlit appends it to chat → User sees reply"), PALE_BLUE)
    arrow(svg, 620, 235, 580, 500, "when model is done", TEAL, bend=-80)
    svg.append(f'<text x="55" y="615" font-family="Inter,Arial,sans-serif" font-size="12" fill="{MUTED}">Tool results re-enter the agent loop; a final answer ends the loop. Rejection is also a resolved requirement.</text>')
    finish(svg, "request-lifecycle.svg")


def workspace_safety() -> None:
    svg = start("Workspace operations · safety and undo", 1120, 590)
    box(svg, 55, 125, 220, 110, "Agent or IDE", ("asks to read / write / edit", "or execute a .py file"), PALE_BLUE)
    box(svg, 345, 125, 230, 110, "Resolve path", ("ProjectWorkspace.resolve()", "reject outside-root paths"), WHITE, TEAL)
    box(svg, 660, 95, 205, 105, "Read / list / search", ("Agno Workspace toolkit", "root-scoped paths"), PALE_TEAL, TEAL)
    box(svg, 660, 235, 205, 125, "Write / edit / undo", ("ZeroCode tools require", "Agno HITL confirmation", "IDE buttons act directly"), PALE_AMBER, AMBER)
    box(svg, 930, 235, 150, 125, "Validate + save", ("100 KB max", "Python syntax check", "snapshot history"), PALE_TEAL, TEAL)
    arrow(svg, 275, 170, 345, 170, "relative path", BLUE)
    arrow(svg, 575, 155, 660, 150, "inspect", TEAL)
    arrow(svg, 575, 205, 660, 285, "mutate", AMBER)
    arrow(svg, 865, 295, 930, 295, "validated", TEAL)
    arrow(svg, 930, 330, 865, 330, "undo restores snapshot", BLUE)
    box(svg, 345, 420, 520, 90, "Python execution", ("run_python resolves the file, accepts .py only, then subprocess runs it with a 10-second timeout.", "This is timeout-limited execution, not a security sandbox."), PALE_AMBER, AMBER)
    arrow(svg, 460, 235, 460, 420, "run request", AMBER)
    arrow(svg, 660, 450, 545, 235, "captured output", TEAL, bend=-60)
    svg.append(f'<text x="55" y="555" font-family="Inter,Arial,sans-serif" font-size="12" fill="{MUTED}">IDE saves use the same ProjectWorkspace.write() validation and snapshot history; IDE runs require a saved Python file.</text>')
    finish(svg, "workspace-safety.svg")


def gateway_flow() -> None:
    svg = start("DSA gateway · independent CLI request path", 1120, 620)
    box(svg, 55, 130, 180, 100, "CLI", ("zerocode PROMPT",), PALE_TEAL, TEAL)
    box(svg, 310, 130, 190, 100, "Gateway", ("complete(request)", "or queued run_next()"), PALE_BLUE)
    box(svg, 575, 105, 220, 120, "Response cache", ("custom LRUMap", "normalized prompt + max_tokens"), WHITE, TEAL)
    box(svg, 870, 105, 205, 120, "Provider selector", ("custom max-headroom heap", "filters quota / breaker"), PALE_AMBER, AMBER)
    arrow(svg, 235, 180, 310, 180, "LLMRequest", TEAL)
    arrow(svg, 500, 160, 575, 160, "lookup", BLUE)
    arrow(svg, 575, 205, 500, 205, "hit → cached response", TEAL)
    arrow(svg, 500, 140, 870, 140, "miss: estimate tokens + rank", BLUE)
    box(svg, 870, 335, 205, 115, "Provider adapter", ("GroqProvider", "calls external API"), PALE_TEAL, TEAL)
    box(svg, 575, 335, 220, 115, "Quota + breaker", ("quota windows / cooldown", "closed, open, half-open"), WHITE, BLUE)
    arrow(svg, 975, 225, 975, 335, "selected provider", AMBER)
    arrow(svg, 870, 380, 795, 380, "allowed attempt", TEAL)
    arrow(svg, 685, 335, 685, 225, "rank eligibility", BLUE)
    arrow(svg, 575, 405, 500, 205, "success → update cache", TEAL, bend=-60)
    box(svg, 310, 335, 190, 115, "Response + telemetry", ("return result", "record success/failure/hit"), PALE_BLUE)
    arrow(svg, 575, 380, 500, 380, "result / exhausted", TEAL)
    arrow(svg, 310, 380, 235, 210, "LLMResponse", TEAL, bend=-35)
    box(svg, 55, 335, 180, 115, "Priority queue", ("custom min-heap", "optional submit / run_next"), WHITE, AMBER)
    arrow(svg, 145, 230, 145, 335, "optional queue", AMBER)
    svg.append(f'<text x="55" y="535" font-family="Inter,Arial,sans-serif" font-size="12" fill="{MUTED}">The current Streamlit Agno chat does not route through this gateway; it calls the chosen Agno model directly.</text>')
    finish(svg, "gateway-flow.svg")


def main() -> None:
    system_overview()
    request_lifecycle()
    workspace_safety()
    gateway_flow()
    print(f"Wrote four SVG diagrams to {OUT}")


if __name__ == "__main__":
    main()
