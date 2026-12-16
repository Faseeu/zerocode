# ZeroCode diagrams

Simple Mermaid diagrams for understanding how the pieces fit together.
Render on GitHub, VS Code, or any Mermaid viewer.

## 1. System overview

```mermaid
flowchart LR
    CLI["main.py (CLI)"] --> APP["app.build_gateway"]
    TUI["terminal_ui.py (Rich)"] --> APP
    UI["ui/nicegui_app.py (NiceGUI)"] --> APP

    APP --> GW["Gateway"]
    APP --> AG["Agno agent per model<br/>shared Workspace"]

    GW --> ROUTER["Router"]
    ROUTER --> CACHE["ResponseCache<br/>LRUMap"]
    ROUTER --> QUOTA["QuotaTracker"]
    ROUTER --> TEL["Telemetry"]
    ROUTER --> PROV["AgnoProvider"]
    PROV --> AG
    AG --> TOOLS["workspace tools"]
    TOOLS --> WS["Workspace"]
    WS --> TL["Timeline<br/>undo / redo"]
    WS --> SB["sandbox.run_python"]
```

## 2. One request through Router.route

```mermaid
flowchart TD
    A(["Start: Router.route(req)"]) --> V{"only / exclude<br/>valid?"}
    V -->|no| ERR["raise ValueError"]
    V -->|yes| C{"cache hit?"}
    C -->|yes| HIT["telemetry: cache_hit"]
    HIT --> RET1(["Return cached response"])
    C -->|no| EST["estimate tokens"]
    EST --> RANK["rank_providers:<br/>keep quota-eligible,<br/>sort by headroom"]
    RANK --> LOOP{"candidate<br/>left?"}
    LOOP -->|no| FAIL{"any attempted?"}
    FAIL -->|no| MSG1["all blocked by quota/cooldown"]
    FAIL -->|yes| MSG2["last error message"]
    MSG1 --> ERR2["telemetry: all_failed<br/>raise AllProvidersFailed"]
    MSG2 --> ERR2
    LOOP -->|yes| CALL["provider.complete(req)"]
    CALL --> RES{"result?"}
    RES -->|"RateLimited"| RL["mark_rate_limited<br/>telemetry: rate_limited"]
    RL --> LOOP
    RES -->|"ProviderError"| PE["telemetry: failure"]
    PE --> LOOP
    RES -->|success| OK["record_usage<br/>cache if cacheable<br/>telemetry: success"]
    OK --> RET2(["Return response"])
```

## 3. Sequence: request from UI to agent and back

```mermaid
sequenceDiagram
    actor User
    participant UI as CLI / TUI / NiceGUI
    participant GW as Gateway
    participant R as Router
    participant Q as QuotaTracker
    participant P as AgnoProvider
    participant A as Agno Agent
    participant W as Workspace

    User->>UI: prompt
    UI->>GW: complete(LLMRequest)
    GW->>R: route(req)
    R->>R: cache lookup
    R->>Q: can_send / headroom_ratio
    R->>P: complete(req)
    P->>A: agent.run(prompt)
    A->>W: tool calls (read/write/edit/run)
    W-->>A: results
    A-->>P: run result
    P-->>R: LLMResponse
    R->>Q: record_usage
    R->>R: cache put (if cacheable)
    R-->>GW: response
    GW-->>UI: response
    UI-->>User: answer + tool steps
```

## 4. Activity: QuotaTracker.can_send

```mermaid
flowchart TD
    A(["can_send(provider, est_tokens, now)"]) --> CD{"now < cooldown_until?"}
    CD -->|yes| NO(["false"])
    CD -->|no| EV["evict events older than<br/>now - window_sec"]
    EV --> RQ{"requests + 1 > rpm_limit?"}
    RQ -->|yes| NO
    RQ -->|no| TK{"tokens + est_tokens > tpm_limit?"}
    TK -->|yes| NO
    TK -->|no| YES(["true"])
```

```mermaid
flowchart LR
    A(["mark_rate_limited(provider, retry, now)"]) --> B["cooldown_until = now + retry"]
    C(["record_usage(provider, tokens, now)"]) --> D["evict old events<br/>append request time<br/>append token event<br/>add to token total"]
```

## 5. Activity: provider ranking

```mermaid
flowchart TD
    A(["rank_providers(chain, quota, est, now)"]) --> B["for each provider in chain"]
    B --> C{"can_send?"}
    C -->|no| B
    C -->|yes| D["headroom = headroom_ratio"]
    D --> E["push into heap:<br/>(-headroom, chain order, name)"]
    E --> B
    B --> F["pop heap to list"]
    F --> G(["best headroom first,<br/>chain order breaks ties"])
```

## 6. Activity: Workspace.write

```mermaid
flowchart TD
    A(["write(path, content)"]) --> R["resolve path inside root"]
    R --> OK1{"inside root?"}
    OK1 -->|no| E1["WorkspaceError: escapes workspace"]
    OK1 -->|yes| D{"is directory?"}
    D -->|yes| E2["WorkspaceError: not a file path"]
    D -->|no| SZ{"size <= 100 KB?"}
    SZ -->|no| E3["WorkspaceError: file too large"]
    SZ -->|yes| PY{"ends with .py?"}
    PY -->|yes| SYN{"compiles?"}
    SYN -->|no| E4["WorkspaceError: syntax error"]
    SYN -->|yes| W["read old disk content"]
    PY -->|no| W
    W --> SAVE["write file to disk"]
    SAVE --> T{"timeline exists?"}
    T -->|no| NEW["create Timeline(disk_before)"]
    T -->|yes| DIFF{"disk changed since<br/>last snapshot?"}
    DIFF -->|yes| CM1["commit disk_before"]
    DIFF -->|no| SKIP["skip"]
    NEW --> CM2["commit content"]
    CM1 --> CM2
    SKIP --> CM2
    CM2 --> RET(["return relative key"])
```

## 7. Activity: Workspace.edit

```mermaid
flowchart TD
    A(["edit(path, old_text, new_text, replace_all)"]) --> B{"old_text empty?"}
    B -->|yes| E1["WorkspaceError"]
    B -->|no| C["read current content"]
    C --> N["count occurrences of old_text"]
    N --> Z{"count == 0?"}
    Z -->|yes| E2["WorkspaceError: text not found"]
    Z -->|no| M{"count > 1 and<br/>not replace_all?"}
    M -->|yes| E3["WorkspaceError: ambiguous match"]
    M -->|no| REP["replace first or all"]
    REP --> WR["write(path, updated)"]
    WR --> RET(["return replacement count"])
```

## 8. Activity: undo and redo

```mermaid
flowchart TD
    A(["undo / redo(path)"]) --> R["resolve path and get timeline"]
    R --> T{"timeline exists?"}
    T -->|no| E["WorkspaceError: nothing to undo/redo"]
    T -->|yes| D["read current disk content"]
    D --> C{"differs from timeline.current()?"}
    C -->|yes| CM["commit current disk state"]
    C -->|no| P
    CM --> P{"direction?"}
    P -->|undo| U{"can_undo?"}
    P -->|redo| RD{"can_redo?"}
    U -->|no| E2["WorkspaceError"]
    RD -->|no| E2
    U -->|yes| S1["snapshot = peek_undo()"]
    RD -->|yes| S2["snapshot = peek_redo()"]
    S1 --> AP["write snapshot to disk,<br/>or delete file if null"]
    S2 --> AP
    AP --> MV["timeline.undo() / timeline.redo()"]
    MV --> RET(["return relative key"])
```

## 9. State: Timeline stacks

```mermaid
stateDiagram-v2
    [*] --> Initial: Timeline(initial)
    Initial --> Edited: commit(new)
    Edited --> Edited: commit(new)<br/>clears redo stack
    Edited --> Undone: undo()
    Undone --> Undone: undo()
    Undone --> Edited: redo()
    Undone --> Branch: commit(new edit)
    Branch --> Branch: commit(new)
    Branch --> Undone: undo()
```

## 10. Activity: LRUMap.get / put

```mermaid
flowchart TD
    G(["get(key)"]) --> N{"key in nodes?"}
    N -->|no| DEF(["return default"])
    N -->|yes| M["move node to front"]
    M --> RET(["return value"])

    P(["put(key, value)"]) --> EX{"key already exists?"}
    EX -->|yes| UPD["replace value<br/>move node to front"]
    EX -->|no| INS["push_front new node"]
    INS --> FULL{"size > capacity?"}
    FULL -->|no| DONE(["done"])
    FULL -->|yes| EV["pop_back oldest node<br/>delete from dict"]
    EV --> DONE
    UPD --> DONE
```

## 11. Activity: Agno agent tool loop

```mermaid
flowchart TD
    A(["agent.run(prompt)"]) --> B["model proposes next action"]
    B --> C{"tool call?"}
    C -->|no| D(["final answer"])
    C -->|yes| E{"tool_call_limit<br/>(15) reached?"}
    E -->|yes| D
    E -->|no| F["run workspace tool"]
    F --> G["Workspace operation"]
    G --> H["tool result returned to model"]
    H --> B
```

Workspace tools exposed to the agent:

```mermaid
flowchart LR
    AG["Agent tool call"] --> RF["read_file"]
    AG --> LF["list_files"]
    AG --> SC["search_content"]
    AG --> WF["write_file"]
    AG --> EF["edit_file"]
    AG --> RP["run_python"]
    AG --> UF["undo_file"]
    RF --> W["Workspace"]
    LF --> W
    SC --> W
    WF --> W
    EF --> W
    RP --> W
    UF --> W
```

## 12. Activity: app.build_gateway

```mermaid
flowchart TD
    A(["build_gateway(workspace)"]) --> B["for each available model<br/>(credentials configured)"]
    B --> C{"create_agent succeeds?"}
    C -->|no| SK["record skipped model + reason"]
    C -->|yes| P["add AgnoProvider(option.key, agent)"]
    P --> Q["add ProviderQuotaConfig"]
    SK --> B
    Q --> B
    B --> G["Gateway(providers, quotas)"]
    G --> RET(["return gateway"])
```

## 13. Activity: CLI / terminal prompt flow

```mermaid
flowchart TD
    A(["User enters prompt"]) --> B["build prompt with<br/>workspace files + memory"]
    B --> C["gateway.complete(req, only=selected)"]
    C --> D{"failed with<br/>transient error?"}
    D -->|no| OK(["show response"])
    D -->|yes| E{"another provider<br/>available?"}
    E -->|no| ERR["show agent error"]
    E -->|yes| F["retry gateway.complete(req,<br/>exclude=selected)"]
    F --> OK
```

## 14. Activity: terminal task queue

```mermaid
flowchart TD
    A(["/task add PROMPT"]) --> B["append Task(status=QUEUED)"]
    C(["/task run"]) --> D["pick QUEUED or FAILED tasks"]
    D --> E["for each task in order"]
    E --> F["ask agent without chat history"]
    F --> G{"response?"}
    G -->|yes| H["status = RESPONDED<br/>store result"]
    G -->|no| I["status = FAILED<br/>store error, stop"]
    H --> E
    I --> J(["done"])
```

## 15. Module map

```mermaid
flowchart TB
    subgraph entry["Entry points"]
        main["main.py"]
        tui["terminal_ui.py"]
        chat["ui/nicegui_app.py"]
    end

    subgraph app["Composition"]
        apppy["app.py"]
        mc["model_config.py"]
    end

    subgraph gw["gateway"]
        gateway["Gateway"]
        router["Router"]
        selector["provider_selector"]
        quota["QuotaTracker"]
        cache["ResponseCache"]
        queue["RequestQueue"]
        tel["Telemetry"]
        est["token_estimator"]
    end

    subgraph agentpkg["agent"]
        agent["agent.py"]
        memory["memory.py"]
        task["task.py"]
        ws["workspace.py"]
        tl["timeline.py"]
        sb["sandbox.py"]
    end

    subgraph adapters["adapters"]
        agno["AgnoProvider"]
        mock["ChaosMockProvider"]
    end

    subgraph core["core"]
        lru["LRUMap"]
        dll["DoublyLinkedList"]
        stack["Stack"]
        fnv["fnv1a_32"]
    end

    main --> apppy
    tui --> apppy
    chat --> apppy
    apppy --> mc
    apppy --> gateway
    apppy --> agent
    apppy --> agno
    gateway --> router
    router --> selector
    router --> quota
    router --> cache
    router --> tel
    router --> est
    gateway --> queue
    cache --> lru
    lru --> dll
    agent --> ws
    ws --> tl
    ws --> sb
    tl --> stack
    mock -.->|demo / tests| gateway
    fnv -.->|standalone hashing helper| core
```
