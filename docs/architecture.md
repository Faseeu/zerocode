# ZeroCode architecture

These diagrams are generated from the checked-in Python source at [`scripts/generate_diagrams.py`](../scripts/generate_diagrams.py). They use only the standard library and emit SVG, so the documented diagrams can be regenerated without hand-editing or an image-generation model:

```bash
python scripts/generate_diagrams.py
```

Regeneration overwrites the four SVG files below. The diagrams describe implemented paths, not proposed behavior.

## System map

The Streamlit Agent tab calls Agno directly using the selected model. The CLI's DSA gateway is a separate path; it is not currently underneath Streamlit's agent chat.

![ZeroCode system map](diagrams/system-overview.svg)

## Agent request lifecycle

Agno owns the model/tool-call loop. Streamlit owns the user-facing run state and approval controls. When a run pauses, all active requirements must be resolved before `continue_run`; tool results are fed back into the agent until it returns a final response.

![Agent request lifecycle](diagrams/request-lifecycle.svg)

## Workspace safety and execution

Agno's built-in `Workspace` toolkit exposes root-scoped inspection operations only. ZeroCode functions retain control over mutations, validation, and undo history. Python execution is timeout-limited but is **not** a security sandbox.

![Workspace safety and undo](diagrams/workspace-safety.svg)

## DSA gateway path

The command-line gateway uses ZeroCode's DSA structures: a custom LRU cache backed by a doubly linked list, a priority request heap, and a provider-ranking heap. Quota tracking, circuit breaking, adapters, and telemetry participate in routing.

![DSA gateway request flow](diagrams/gateway-flow.svg)
