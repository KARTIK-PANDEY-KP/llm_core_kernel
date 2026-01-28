#!/usr/bin/env python3
"""
Minimal API server for core kernel functionality.

Exposes endpoints to:
- Execute plain English instructions via Claude (async with task IDs)
- Execute bash commands
- Control the computer (mouse, keyboard, screenshots)
- Get screenshots

Use VNC on port 5900 to view/control the desktop directly.
"""

import os
import platform
import sys
import uuid
from datetime import datetime
from typing import Any, Optional, cast
from enum import Enum

import asyncio

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from anthropic import Anthropic
from anthropic.types.beta import (
    BetaContentBlockParam,
    BetaMessageParam,
    BetaTextBlockParam,
    BetaToolResultBlockParam,
    BetaImageBlockParam,
)

from core_kernel.tools.computer import ComputerTool20250124
from core_kernel.tools.bash import BashTool20250124
from core_kernel.tools.edit import EditTool20250124
from core_kernel.tools.base import ToolResult
from core_kernel.tools.collection import ToolCollection

app = FastAPI(title="Computer Use API", version="1.0.0")

# Global tool instances
computer_tool: Optional[ComputerTool20250124] = None
bash_tool: Optional[BashTool20250124] = None
tool_collection: Optional[ToolCollection] = None

# Conversation history for multi-turn
conversation_history: list[BetaMessageParam] = []


# Task management for async execution
class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class TaskState:
    def __init__(self, task_id: str, instruction: str, max_steps: int):
        self.task_id = task_id
        self.instruction = instruction
        self.max_steps = max_steps
        self.status = TaskStatus.PENDING
        self.steps_taken = 0
        self.current_action: Optional[str] = None
        self.final_message: Optional[str] = None
        self.error: Optional[str] = None
        self.screenshot: Optional[str] = None
        self.logs: list[str] = []

    def to_dict(self):
        return {
            "task_id": self.task_id,
            "instruction": self.instruction,
            "status": self.status.value,
            "steps_taken": self.steps_taken,
            "current_action": self.current_action,
            "final_message": self.final_message,
            "error": self.error,
            "logs": self.logs[-20:],  # Last 20 logs
        }


# Store running tasks
tasks: dict[str, TaskState] = {}

SYSTEM_PROMPT = f"""<SYSTEM_CAPABILITY>
* You are utilising an Ubuntu virtual machine using {platform.machine()} architecture with internet access.
* You can feel free to install Ubuntu applications with your bash tool. Use curl instead of wget.
* To open firefox, please just click on the firefox icon. Note, firefox-esr is what is installed on your system.
* Using bash tool you can start GUI applications, but you need to set export DISPLAY=:1 and use a subshell. For example "(DISPLAY=:1 xterm &)". GUI apps run with bash tool will appear within your desktop environment, but they may take some time to appear. Take a screenshot to confirm it did.
* When using your bash tool with commands that are expected to output very large quantities of text, redirect into a tmp file and use str_replace_based_edit_tool or `grep -n -B <lines before> -A <lines after> <query> <filename>` to confirm output.
* When viewing a page it can be helpful to zoom out so that you can see everything on the page. Either that, or make sure you scroll down to see everything before deciding something isn't available.
* When using your computer function calls, they take a while to run and send back to you. Where possible/feasible, try to chain multiple of these calls all into one function calls request.
* The current date is {datetime.today().strftime("%A, %B %-d, %Y")}.
</SYSTEM_CAPABILITY>

<IMPORTANT>
* When using Firefox, if a startup wizard appears, IGNORE IT. Do not even click "skip this step". Instead, click on the address bar where it says "Search or enter address", and enter the appropriate search term or URL there.
* If the item you are looking at is a pdf, if after taking a single screenshot of the pdf it seems that you want to read the entire document instead of trying to continue to read the pdf from your screenshots + navigation, determine the URL, use curl to download the pdf, install and use pdftotext to convert it to a text file, and then read that text file directly with your str_replace_based_edit_tool.
</IMPORTANT>"""


def get_computer_tool() -> ComputerTool20250124:
    global computer_tool
    if computer_tool is None:
        computer_tool = ComputerTool20250124()
    return computer_tool


def get_bash_tool() -> BashTool20250124:
    global bash_tool
    if bash_tool is None:
        bash_tool = BashTool20250124()
    return bash_tool


def get_tool_collection() -> ToolCollection:
    global tool_collection
    if tool_collection is None:
        tool_collection = ToolCollection(
            ComputerTool20250124(),
            BashTool20250124(),
            EditTool20250124(),
        )
    return tool_collection


# Request/Response Models
class TaskRequest(BaseModel):
    """Plain English instruction to execute."""
    instruction: str
    max_steps: int = 50  # Safety limit


class BashRequest(BaseModel):
    command: str
    restart: bool = False


class ComputerRequest(BaseModel):
    action: str  # key, type, mouse_move, left_click, screenshot, etc.
    text: Optional[str] = None
    coordinate: Optional[list[int]] = None
    start_coordinate: Optional[list[int]] = None
    scroll_direction: Optional[str] = None
    scroll_amount: Optional[int] = None
    duration: Optional[float] = None
    key: Optional[str] = None


class ToolResponse(BaseModel):
    success: bool
    output: Optional[str] = None
    error: Optional[str] = None
    base64_image: Optional[str] = None
    system: Optional[str] = None


def tool_result_to_response(result: ToolResult) -> ToolResponse:
    """Convert a ToolResult to API response."""
    return ToolResponse(
        success=not result.error,
        output=result.output,
        error=result.error if result.error else None,
        base64_image=result.base64_image,
        system=result.system,
    )


def _make_api_tool_result(
    result: ToolResult, tool_use_id: str
) -> BetaToolResultBlockParam:
    """Convert a ToolResult to API format."""
    tool_result_content: list[BetaTextBlockParam | BetaImageBlockParam] | str = []
    is_error = False
    if result.error:
        is_error = True
        tool_result_content = result.error
    else:
        if result.output:
            tool_result_content.append({"type": "text", "text": result.output})
        if result.base64_image:
            tool_result_content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/png",
                    "data": result.base64_image,
                },
            })
    return {
        "type": "tool_result",
        "content": tool_result_content,
        "tool_use_id": tool_use_id,
        "is_error": is_error,
    }


# Endpoints
@app.get("/")
async def root():
    """API info."""
    return {
        "service": "core-kernel-api",
        "version": "1.0.0",
        "vnc": "vnc://localhost:5900 (no password)",
        "endpoints": {
            "POST /task": "Start a plain English task (returns task_id immediately)",
            "GET /task/{task_id}": "Check task status",
            "GET /tasks": "List all tasks",
            "POST /reset": "Clear conversation history",
            "GET /ping": "Health check",
            "GET /screenshot": "Take a screenshot",
            "POST /bash": "Run a bash command",
            "POST /computer": "Computer actions (mouse, keyboard)",
        },
    }


async def _run_task_async(task: TaskState):
    """Background task runner for Claude agent loop."""
    global conversation_history
    
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        task.status = TaskStatus.FAILED
        task.error = "ANTHROPIC_API_KEY environment variable not set"
        return
    
    task.status = TaskStatus.RUNNING
    task.logs.append(f"Starting task: {task.instruction}")
    
    client = Anthropic(api_key=api_key)
    tools = get_tool_collection()
    
    # Add user instruction to conversation
    conversation_history.append({
        "role": "user",
        "content": task.instruction,
    })
    
    try:
        while task.steps_taken < task.max_steps:
            task.steps_taken += 1
            task.logs.append(f"Step {task.steps_taken}: Calling Claude...")
            
            # Call Claude
            response = client.beta.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=4096,
                system=[{"type": "text", "text": SYSTEM_PROMPT}],
                messages=conversation_history,
                tools=tools.to_params(),
                betas=["computer-use-2025-01-24"],  # Anthropic beta name unchanged
            )
            
            # Process response
            response_content: list[BetaContentBlockParam] = []
            tool_results: list[BetaToolResultBlockParam] = []
            
            for block in response.content:
                if hasattr(block, "text") and block.text:
                    response_content.append({"type": "text", "text": block.text})
                    task.final_message = block.text
                    task.logs.append(f"Claude says: {block.text[:100]}...")
                elif block.type == "tool_use":
                    response_content.append({
                        "type": "tool_use",
                        "id": block.id,
                        "name": block.name,
                        "input": block.input,
                    })
                    
                    task.current_action = f"{block.name}: {str(block.input)[:50]}..."
                    task.logs.append(f"Executing: {block.name}")
                    
                    result = await tools.run(
                        name=block.name,
                        tool_input=cast(dict[str, Any], block.input),
                    )
                    
                    if result.base64_image:
                        task.screenshot = result.base64_image
                    
                    tool_results.append(_make_api_tool_result(result, block.id))
            
            conversation_history.append({
                "role": "assistant",
                "content": response_content,
            })
            
            if not tool_results:
                task.logs.append("No more tool calls - task complete")
                break
            
            conversation_history.append({
                "role": "user",
                "content": tool_results,
            })
        
        task.status = TaskStatus.COMPLETED
        task.current_action = None
        task.logs.append(f"Task completed in {task.steps_taken} steps")
        
    except Exception as e:
        task.status = TaskStatus.FAILED
        task.error = str(e)
        task.logs.append(f"Error: {str(e)}")


class TaskStartResponse(BaseModel):
    """Response when starting a task."""
    task_id: str
    status: str
    message: str


@app.post("/task", response_model=TaskStartResponse)
async def start_task(request: TaskRequest):
    """
    Start a plain English task asynchronously.
    
    Returns immediately with a task_id. Use GET /task/{task_id} to check status.
    
    Example: {"instruction": "Open Firefox and go to google.com"}
    """
    task_id = str(uuid.uuid4())[:8]
    task = TaskState(task_id, request.instruction, request.max_steps)
    tasks[task_id] = task
    
    asyncio.create_task(_run_task_async(task))
    
    return TaskStartResponse(
        task_id=task_id,
        status="started",
        message=f"Task started. Check status at GET /task/{task_id}",
    )


@app.get("/task/{task_id}")
async def get_task_status(task_id: str):
    """Get the status of a running task."""
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
    
    task = tasks[task_id]
    response = task.to_dict()
    
    if task.status == TaskStatus.COMPLETED and task.screenshot:
        response["screenshot"] = task.screenshot
    
    return response


@app.get("/tasks")
async def list_tasks():
    """List all tasks."""
    return {
        "tasks": [
            {
                "task_id": t.task_id,
                "status": t.status.value,
                "instruction": t.instruction[:50] + "..." if len(t.instruction) > 50 else t.instruction,
                "steps_taken": t.steps_taken,
            }
            for t in tasks.values()
        ]
    }


@app.post("/reset")
async def reset_conversation():
    """Clear conversation history to start fresh."""
    global conversation_history
    conversation_history = []
    return {"status": "ok", "message": "Conversation history cleared"}


@app.get("/ping")
async def ping():
    """Health check."""
    return {"status": "ok"}


@app.get("/screenshot")
async def screenshot():
    """Take a screenshot and return as base64."""
    try:
        tool = get_computer_tool()
        result = await tool.screenshot()
        return tool_result_to_response(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/bash", response_model=ToolResponse)
async def run_bash(request: BashRequest):
    """Run a bash command."""
    try:
        tool = get_bash_tool()
        if request.restart:
            result = await tool(restart=True)
        else:
            result = await tool(command=request.command)
        return tool_result_to_response(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/computer", response_model=ToolResponse)
async def computer_action(request: ComputerRequest):
    """Execute a computer action (mouse, keyboard, screenshot)."""
    try:
        tool = get_computer_tool()
        
        kwargs: dict[str, Any] = {"action": request.action}
        if request.text is not None:
            kwargs["text"] = request.text
        if request.coordinate is not None:
            kwargs["coordinate"] = tuple(request.coordinate)
        if request.start_coordinate is not None:
            kwargs["start_coordinate"] = tuple(request.start_coordinate)
        if request.scroll_direction is not None:
            kwargs["scroll_direction"] = request.scroll_direction
        if request.scroll_amount is not None:
            kwargs["scroll_amount"] = request.scroll_amount
        if request.duration is not None:
            kwargs["duration"] = request.duration
        if request.key is not None:
            kwargs["key"] = request.key
        
        result = await tool(**kwargs)
        return tool_result_to_response(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/type")
async def type_text(text: str):
    """Convenience endpoint to type text."""
    try:
        tool = get_computer_tool()
        result = await tool(action="type", text=text)
        return tool_result_to_response(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/click")
async def click(x: int, y: int, button: str = "left"):
    """Convenience endpoint to click at coordinates."""
    try:
        tool = get_computer_tool()
        await tool(action="mouse_move", coordinate=(x, y))
        action = f"{button}_click"
        result = await tool(action=action)
        return tool_result_to_response(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/key")
async def press_key(key: str):
    """Convenience endpoint to press a key."""
    try:
        tool = get_computer_tool()
        result = await tool(action="key", text=key)
        return tool_result_to_response(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def main():
    import uvicorn
    host = os.environ.get("API_HOST", "0.0.0.0")
    port = int(os.environ.get("API_PORT", "8080"))
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
