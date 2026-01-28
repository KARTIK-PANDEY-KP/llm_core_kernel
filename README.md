# Inner Service (Kernel)

HTTP API server for incremental Python execution with persistence-friendly design for CRIU checkpoint/restore.

> **📖 [documentation.md](documentation.md)** - Complete `runtime.resource()` API guide  
> **🏗️ [ARCHITECTURE.md](ARCHITECTURE.md)** - System architecture and API design

## Quick Start

### Run with Docker (Recommended)

```bash
# Build the image
docker build -t inner-kernel .

# Run the container (--privileged required for CRIU)
docker run --privileged -d --name inner-kernel -p 8080:8080 inner-kernel

# Test it
curl http://localhost:8080/ping
```

### Run Locally

```bash
# Run on default port 8080
python kernel.py

# Or configure via environment variables
KERNEL_HOST=127.0.0.1 KERNEL_PORT=9000 python kernel.py
```

## Docker Commands

```bash
# Build image
docker build -t inner-kernel .

# Run container (detached, with --privileged for CRIU)
docker run --privileged -d --name inner-kernel -p 8080:8080 inner-kernel

# View logs
docker logs -f inner-kernel

# Stop container
docker stop inner-kernel

# Remove container
docker rm inner-kernel

# Restart container
docker restart inner-kernel

# Run interactively (for debugging)
docker run --privileged -it --rm -p 8080:8080 inner-kernel
```

## Deploy to Docker Hub

```bash
# Login to Docker Hub (one time)
docker login

# Deploy latest version
./deploy.sh

# Deploy with a specific version tag
./deploy.sh v1.0.0
```

Pull the image:

```bash
docker pull kartikpandeykp/inner_service:latest
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/exec` | POST | Execute Python code |
| `/reset` | POST | Clear namespace |
| `/criu/checkpoint` | POST | CRIU checkpoint (freeze process) |
| `/criu/restore` | POST | CRIU restore (resume process) |
| `/criu/status` | GET | CRIU status |
| `/ping` | GET | Health check |
| `/status` | GET | Kernel status |

### Execute Code

```bash
curl -X POST http://localhost:8080/exec \
  -H "Content-Type: application/json" \
  -d '{"id": "cell_1", "code": "x = 1\nprint(x)"}'
```

Response:
```json
{
  "id": "cell_1",
  "status": "completed",
  "stdout": "1\n",
  "stderr": "",
  "result": null,
  "error": null,
  "timing_ms": 3
}
```

### Reset Namespace

```bash
curl -X POST http://localhost:8080/reset
```

### Health Check

```bash
curl http://localhost:8080/ping
```

### Kernel Status

```bash
curl http://localhost:8080/status
```

Response:
```json
{
  "status": "ok",
  "exec_count": 5,
  "globals_count": 3,
  "resources_count": 1,
  "busy": false
}
```

### CRIU Checkpoint

```bash
curl -X POST http://localhost:8080/criu/checkpoint
```

Response:
```json
{
  "status": "completed",
  "checkpoint_path": "/tmp/criu_checkpoints/kernel_ckpt",
  "checkpoint_size_bytes": 17889138,
  "timing_ms": 34,
  "message": "Kernel checkpointed. Process stopped. Call /criu/restore to resume."
}
```

### CRIU Restore

```bash
curl -X POST http://localhost:8080/criu/restore
```

Response:
```json
{
  "status": "completed",
  "kernel_pid": 42,
  "timing_ms": 12,
  "message": "Kernel restored and running!"
}
```

### CRIU Status

```bash
curl http://localhost:8080/criu/status
```

Response:
```json
{
  "criu": {
    "available": true,
    "version": "Version: 4.1.1"
  },
  "kernel_pid": 18,
  "is_checkpointed": false,
  "checkpoint_dir": "/tmp/criu_checkpoints"
}
```

## Incremental Execution

Variables persist across requests (notebook semantics):

```bash
# First request
curl -X POST http://localhost:8080/exec \
  -H "Content-Type: application/json" \
  -d '{"code": "x = 10"}'

# Second request - x is still available
curl -X POST http://localhost:8080/exec \
  -H "Content-Type: application/json" \
  -d '{"code": "print(x * 2)"}'
# stdout: "20\n"
```

## Persistent Connections with `runtime.resource()`

For external connections (WebSocket, TCP, DB, SDK clients), use `runtime.resource()` to automatically handle reconnection after CRIU restore.

### Basic Pattern

```python
# Create a reconnectable resource
ws = runtime.resource(create_connection, "wss://example.com/ws")

# Use it - auto-reconnects if connection is stale
msg = ws.get().recv()
```

### With Reconnection Logic

```python
last_id = None

def setup(ws):
    ws.send("subscribe")
    if last_id is not None:
        ws.send(f"resume:{last_id}")

ws = runtime.resource(create_connection, url) \
           .on_connect(setup) \
           .validate(lambda c: c.connected) \
           .teardown(lambda c: c.close()) \
           .retry(max_attempts=20)

while True:
    try:
        msg = ws.get().recv()
        # parse msg, update last_id
    except Exception:
        ws.invalidate()
```

### ResourceHandle API

| Method | Description |
|--------|-------------|
| `.on_connect(fn)` | Callback after each reconnection (auth/subscribe/handshake) |
| `.validate(fn)` | Check if connection is healthy |
| `.teardown(fn)` | Cleanup before reconnection |
| `.retry(**kw)` | Configure retry policy (max_attempts, backoff, etc.) |
| `.get()` | Get connection, auto-reconnecting if needed |
| `.invalidate()` | Force reconnect on next `.get()` |

### Retry Policy Options

```python
.retry(
    max_attempts=10,   # Maximum reconnection attempts
    base_delay_s=0.2,  # Initial delay between attempts
    max_delay_s=5.0,   # Maximum delay between attempts
    backoff=2.0,       # Exponential backoff multiplier
    jitter=0.2         # Random jitter factor
)
```

## Error Handling

Failed executions return HTTP 500 with error details:

```json
{
  "id": "cell_1",
  "status": "failed",
  "stdout": "",
  "stderr": "",
  "error": {
    "type": "NameError",
    "message": "name 'undefined_var' is not defined",
    "traceback": "Traceback (most recent call last):..."
  },
  "timing_ms": 1
}
```

If another execution is in progress, returns HTTP 429:

```json
{
  "status": "busy",
  "error": {"type": "Busy", "message": "Another execution is in progress"}
}
```

## How Persistence Works

### What You Can Guarantee
- Python variables persist (CRIU restores interpreter memory)
- Your code continues after restore
- Any connection can be recreated and re-initialized automatically

### What You Cannot Guarantee
- The exact same socket stays open (remote peer may timeout, NAT expires, TLS breaks)

### The Platform Promise
> Connections are treated as ephemeral; we auto-reconnect and resume if the protocol supports it.

## Configuration

| Environment Variable | Default | Description |
|---------------------|---------|-------------|
| `KERNEL_HOST` | `0.0.0.0` | Host to bind to |
| `KERNEL_PORT` | `8080` | Port to listen on |

## Requirements

- **Linux host** (CRIU does not work on macOS/Windows)
- Docker with `--privileged` flag

## Project Structure

```
inner/
├── Dockerfile        # Docker image with CRIU
├── kernel.py         # Main kernel server
├── criu_wrapper.py   # CRIU checkpoint/restore wrapper
├── requirements.txt  # Python dependencies
└── README.md         # This file
```
