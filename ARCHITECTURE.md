# Inner Service Architecture

## Overview

The Inner Service is a **stateful Python execution kernel** with CRIU-based checkpoint/restore capabilities. It provides an HTTP API for executing Python code incrementally while maintaining state across requests and even across process restarts.

```
┌─────────────────────────────────────────────────────────────────┐
│                        Docker Container                         │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │                    CRIU Wrapper (8080)                    │  │
│  │  - Manages kernel lifecycle                               │  │
│  │  - Handles checkpoint/restore                             │  │
│  │  - Proxies requests to kernel                             │  │
│  │  - State serialization with dill                          │  │
│  └─────────────────────────┬─────────────────────────────────┘  │
│                            │                                     │
│                            ▼                                     │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │                      Kernel (8081)                        │  │
│  │  - Python code execution                                  │  │
│  │  - Global namespace persistence                           │  │
│  │  - runtime.resource() API                                 │  │
│  └───────────────────────────────────────────────────────────┘  │
│                                                                  │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │                   CRIU Checkpoints                        │  │
│  │  /tmp/criu_checkpoints/kernel_ckpt/                       │  │
│  └───────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

## Components

### 1. CRIU Wrapper (`criu_wrapper.py`)

The outer process that manages the kernel and handles persistence.

**Responsibilities:**
- Start/stop the kernel subprocess
- Proxy all HTTP requests to the kernel
- Execute CRIU checkpoint/restore commands
- Save/restore Python state with `dill` as fallback
- Health monitoring and recovery

**Port:** 8080 (external-facing)

### 2. Kernel (`kernel.py`)

The core Python execution engine.

**Responsibilities:**
- Execute Python code in a persistent global namespace
- Provide the `runtime.resource()` API for connection management
- Handle concurrent execution with thread safety
- Maintain execution count and timing metrics

**Port:** 8081 (internal only)

### 3. Runtime Resource API

A framework for managing external connections that survive checkpoint/restore.

**Key Classes:**
- `RuntimeAPI` - Main entry point (`runtime.resource()`)
- `ResourceHandle` - Wrapper around a connection with auto-reconnect
- `ResourceRegistry` - Tracks all registered resources
- `RetryPolicy` - Configurable retry with exponential backoff

## API Endpoints

### Execution Endpoints (Proxied to Kernel)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/exec` | POST | Execute Python code |
| `/reset` | POST | Clear global namespace |
| `/ping` | GET | Health check |
| `/status` | GET | Execution statistics |

### CRIU Endpoints (Handled by Wrapper)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/criu/checkpoint` | POST | Freeze kernel and save state |
| `/criu/restore` | POST | Restore kernel from checkpoint |
| `/criu/status` | GET | CRIU availability and state |

## Request/Response Flow

### Code Execution

```
Client                  Wrapper                 Kernel
  │                        │                       │
  │  POST /exec            │                       │
  │  {"code": "x = 42"}    │                       │
  │───────────────────────>│                       │
  │                        │  POST /exec           │
  │                        │  {"code": "x = 42"}   │
  │                        │──────────────────────>│
  │                        │                       │  Execute in
  │                        │                       │  GLOBAL namespace
  │                        │  {"status": "ok"}     │
  │                        │<──────────────────────│
  │  {"status": "ok"}      │                       │
  │<───────────────────────│                       │
```

### Checkpoint/Restore

```
Client                  Wrapper                 Kernel
  │                        │                       │
  │  POST /criu/checkpoint │                       │
  │───────────────────────>│                       │
  │                        │  1. Save Python state │
  │                        │     with dill         │
  │                        │                       │
  │                        │  2. SIGSTOP kernel    │
  │                        │──────────────────────>│ (frozen)
  │                        │                       │
  │                        │  3. criu dump         │
  │                        │     --shell-job       │
  │                        │     --leave-stopped   │
  │                        │                       │
  │  {"status": "ok"}      │                       │
  │<───────────────────────│                       │
  │                        │                       │
  │  POST /criu/restore    │                       │
  │───────────────────────>│                       │
  │                        │  1. Kill any zombie   │
  │                        │                       │
  │                        │  2. criu restore      │
  │                        │     --shell-job       │
  │                        │                       │
  │                        │  3. Wait for ready    │
  │                        │     (or fallback)     │
  │                        │                       │
  │  {"status": "ok"}      │                       │
  │<───────────────────────│                       │
```

## State Persistence

### What Persists

| State | Mechanism | Survives |
|-------|-----------|----------|
| Python variables | CRIU + dill | ✅ Checkpoint/Restore |
| Functions/Classes | CRIU + dill | ✅ Checkpoint/Restore |
| Imported modules | CRIU + dill | ✅ Checkpoint/Restore |
| `runtime.resource` handles | dill | ✅ Checkpoint/Restore |
| Active connections | N/A | ❌ Must reconnect |

### What Does NOT Persist

- **TCP/WebSocket connections** - Must be closed before checkpoint
- **File handles** - May become invalid
- **Thread state** - Threads are not checkpointed
- **Subprocess handles** - Child processes are not included

## Hybrid Persistence Strategy

The system uses a hybrid approach for maximum reliability:

```
┌─────────────────────────────────────────────────────────────┐
│                     CHECKPOINT                               │
├─────────────────────────────────────────────────────────────┤
│  1. Serialize Python globals with dill → state.pkl          │
│  2. CRIU dump kernel process → checkpoint images            │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                      RESTORE                                 │
├─────────────────────────────────────────────────────────────┤
│  1. Try CRIU restore                                         │
│     ├─ Success + responsive → Done                          │
│     └─ Failed or unresponsive:                              │
│        2. Kill zombie process                                │
│        3. Start fresh kernel                                 │
│        4. Reload state from state.pkl                        │
└─────────────────────────────────────────────────────────────┘
```

This ensures Python state is always recovered, even if CRIU fails.

## Runtime Resource API Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    runtime.resource()                        │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│                    ResourceHandle                            │
│  ┌─────────────────────────────────────────────────────────┐│
│  │ factory: () -> Connection                               ││
│  │ args, kwargs: Factory arguments                         ││
│  │ teardown_fn: (Connection) -> None                       ││
│  │ retry_policy: RetryPolicy                               ││
│  │ _instance: Connection | None                            ││
│  └─────────────────────────────────────────────────────────┘│
│                                                              │
│  Methods:                                                    │
│  ├─ get() → Returns cached or creates new connection        │
│  ├─ invalidate() → Closes connection, clears cache          │
│  ├─ teardown(fn) → Registers cleanup function               │
│  └─ retry(...) → Configures retry policy                    │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│                   ResourceRegistry                           │
│  ┌─────────────────────────────────────────────────────────┐│
│  │ _resources: List[ResourceHandle]                        ││
│  └─────────────────────────────────────────────────────────┘│
│                                                              │
│  Methods:                                                    │
│  ├─ register(handle) → Adds to registry                     │
│  ├─ teardown_all() → Closes all connections                 │
│  └─ restored() → Called after CRIU restore                  │
└─────────────────────────────────────────────────────────────┘
```

## Connection Lifecycle

```
     ┌─────────────┐
     │   Created   │  runtime.resource(factory)
     └──────┬──────┘
            │
            ▼
     ┌─────────────┐
     │    Idle     │  Handle exists, no connection
     └──────┬──────┘
            │ .get()
            ▼
     ┌─────────────┐
     │   Active    │  Connection established
     └──────┬──────┘
            │
      ┌─────┴─────┐
      │           │
      ▼           ▼
┌──────────┐ ┌──────────┐
│  Error   │ │Invalidate│  .invalidate() or checkpoint
└────┬─────┘ └────┬─────┘
     │            │
     │   Retry    │
     └─────┬──────┘
           │
           ▼
     ┌─────────────┐
     │    Idle     │  Ready for reconnection
     └─────────────┘
```

## Thread Safety

The kernel uses multiple locks for thread safety:

| Lock | Purpose |
|------|---------|
| `EXEC_LOCK` | Serializes code execution |
| `EXEC_COUNT_LOCK` | Protects execution counter |
| `ResourceHandle._lock` | Per-handle connection access |

## Error Handling

### Execution Errors

```json
{
  "status": "error",
  "error": {
    "type": "NameError",
    "message": "name 'undefined' is not defined",
    "traceback": "..."
  }
}
```

### CRIU Errors

```json
{
  "status": "failed",
  "error": "CRIU dump failed",
  "log": "...",
  "returncode": 1
}
```

### Connection Errors (with retry)

```
Attempt 1: ConnectionRefused → wait 1s
Attempt 2: ConnectionRefused → wait 2s
Attempt 3: ConnectionRefused → wait 4s
Attempt 4: Success!
```

## Security Considerations

1. **Code Execution**: The kernel executes arbitrary Python code. Run in a sandboxed environment.
2. **Privileged Container**: CRIU requires `--privileged` mode.
3. **Network Access**: The kernel can make outbound connections.
4. **No Authentication**: The API has no built-in auth. Use network isolation or a proxy.

## Performance

| Operation | Typical Time |
|-----------|--------------|
| Code execution | 1-10ms |
| Checkpoint (17MB state) | ~70ms |
| Restore (CRIU success) | ~40ms |
| Restore (fallback to dill) | ~7000ms |
| Connection reconnect | 50-500ms |

## File Structure

```
inner/
├── kernel.py           # Core Python execution engine
├── criu_wrapper.py     # CRIU management and proxying
├── Dockerfile          # Container definition
├── requirements.txt    # Python dependencies (dill)
├── deploy.sh           # Docker Hub deployment script
├── README.md           # Quick start guide
├── documentation.md    # runtime.resource() API guide
└── ARCHITECTURE.md     # This file
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `KERNEL_HOST` | `0.0.0.0` | Host to bind to |
| `KERNEL_PORT` | `8080` | External port (wrapper) |

## Dependencies

- **Python 3.12+**
- **dill** - Deep serialization for Python objects
- **CRIU 4.x** - Checkpoint/Restore in Userspace
- **Docker** - Container runtime with `--privileged` support
