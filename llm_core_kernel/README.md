# Computer Use API

Control a virtual desktop with plain English commands via Claude, or manually via VNC.

## Quick Start

### 1. Build the Docker image

```bash
cd core
docker build -t brain .
```

### 2. Run the container

```bash
docker run -d --name brain --privileged \
  -e ANTHROPIC_API_KEY="sk-ant-..." \
  -p 8080:8080 \
  -p 8082:8082 \
  -p 5900:5900 \
  brain
```

### 3. Connect

- **VNC (manual control)**: `vnc://localhost:5900` — password: `vnc`
- **Inner kernel (CRIU wrapper)**: `http://localhost:8080` (unchanged)
- **API (programmatic)**: `http://localhost:8082` (set `API_PORT` to change)

---

## Usage

### Option 1: Plain English Tasks (Claude-powered)

Send a natural language instruction. Claude interprets it and controls the desktop.

```bash
# Start a task (returns immediately with task_id)
curl -X POST http://localhost:8082/task \
  -H "Content-Type: application/json" \
  -d '{"instruction": "Open Firefox and search for weather in NYC"}'
```

Response:
```json
{"task_id": "a1b2c3d4", "status": "started", "message": "Task started. Check status at GET /task/a1b2c3d4"}
```

Check progress:
```bash
curl http://localhost:8082/task/a1b2c3d4
```

Response:
```json
{
  "task_id": "a1b2c3d4",
  "status": "running",
  "steps_taken": 3,
  "current_action": "computer: {'action': 'type', 'text': 'weather NYC'}...",
  "logs": ["Step 1: Calling Claude...", "Executing: computer", ...]
}
```

When complete:
```json
{
  "task_id": "a1b2c3d4",
  "status": "completed",
  "steps_taken": 7,
  "final_message": "I've opened Firefox and searched for weather in NYC...",
  "screenshot": "base64..."
}
```

### Option 2: VNC (Manual Control)

Connect with any VNC client to see and control the desktop directly:

- **macOS**: Finder → Go → Connect to Server → `vnc://localhost:5900`
- **Windows**: Use RealVNC or TigerVNC
- **Linux**: Use Remmina or vncviewer

Password: `vnc`

### Option 3: Direct API Control

Control mouse/keyboard programmatically:

```bash
# Click at coordinates
curl -X POST "http://localhost:8082/click?x=500&y=300"

# Type text
curl -X POST "http://localhost:8082/type?text=Hello%20World"

# Press a key
curl -X POST "http://localhost:8082/key?key=Return"

# Run a bash command
curl -X POST http://localhost:8082/bash \
  -H "Content-Type: application/json" \
  -d '{"command": "ls -la /home"}'

# Take a screenshot
curl http://localhost:8082/screenshot
```

---

## API Reference

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | API info |
| `/ping` | GET | Health check |
| `/task` | POST | Start a plain English task |
| `/task/{id}` | GET | Get task status |
| `/tasks` | GET | List all tasks |
| `/reset` | POST | Clear conversation history |
| `/screenshot` | GET | Take a screenshot (returns base64) |
| `/bash` | POST | Run a bash command |
| `/computer` | POST | Low-level computer action |
| `/click` | POST | Click at x,y coordinates |
| `/type` | POST | Type text |
| `/key` | POST | Press a key |

### POST /task

Start an async task with Claude.

```json
{
  "instruction": "Open a terminal and run htop",
  "max_steps": 50
}
```

### POST /bash

```json
{
  "command": "echo hello",
  "restart": false
}
```

### POST /computer

Low-level computer control:

```json
{
  "action": "left_click",
  "coordinate": [500, 300]
}
```

Actions: `screenshot`, `left_click`, `right_click`, `double_click`, `middle_click`, `mouse_move`, `type`, `key`, `scroll`, `left_click_drag`

---

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `ANTHROPIC_API_KEY` | Your Anthropic API key | Required for `/task` |
| `DISPLAY_NUM` | X display number | `1` |
| `WIDTH` | Screen width | `1024` |
| `HEIGHT` | Screen height | `768` |

---

## Stop & Cleanup

```bash
docker stop brain
docker rm brain
```
