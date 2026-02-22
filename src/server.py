"""Main MCP server for Heartbeat Task Manager."""

import os
import sys
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any, Annotated
from datetime import datetime, timedelta

# Try to import FastMCP first, fall back to mcp package
try:
    from fastmcp import FastMCP
    USE_FASTMCP = True
except ImportError:
    try:
        from mcp.server import Server
        from mcp.server.stdio import stdio_server
        from mcp.types import Tool, TextContent
        USE_FASTMCP = False
    except ImportError:
        print("Error: Neither FastMCP nor mcp package is installed.", file=sys.stderr)
        print("Please install one of:", file=sys.stderr)
        print("  pip install fastmcp", file=sys.stderr)
        print("  pip install mcp", file=sys.stderr)
        sys.exit(1)

from pydantic import BaseModel, Field, field_validator, ConfigDict

from .models import TaskState, Task, generate_task_id, RESERVED_FIELDS, validate_unique_keys
from .storage import TaskStorage
from .heartbeat_sync import HeartbeatSync


# Configure logging
log_level = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, log_level),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# Configuration from environment
HEARTBEAT_PATH = os.getenv("HEARTBEAT_FILE_PATH")
STATE_PATH = os.getenv("HEARTBEAT_STATE_PATH")
RETENTION_DAYS = int(os.getenv("TASK_RETENTION_DAYS", "7"))
AUTO_SYNC = os.getenv("AUTO_SYNC_ENABLED", "true").lower() == "true"
WORKSPACE_PATH = os.getenv("WORKSPACE_PATH", os.getcwd())

# Validate required config
if not HEARTBEAT_PATH:
    logger.warning("HEARTBEAT_FILE_PATH not set, using default: ./HEARTBEAT.md")
    HEARTBEAT_PATH = "./HEARTBEAT.md"

if not STATE_PATH:
    # Default to same directory as HEARTBEAT.md
    heartbeat_dir = Path(HEARTBEAT_PATH).parent
    STATE_PATH = str(heartbeat_dir / "heartbeat_state.json")
    logger.info(f"Using default state path: {STATE_PATH}")

logger.info(f"Heartbeat Task Manager MCP Server")
logger.info(f"  HEARTBEAT: {HEARTBEAT_PATH}")
logger.info(f"  STATE: {STATE_PATH}")
logger.info(f"  RETENTION_DAYS: {RETENTION_DAYS}")
logger.info(f"  AUTO_SYNC: {AUTO_SYNC}")


# Global state
_state: Optional[TaskState] = None
_storage: Optional[TaskStorage] = None
_sync: Optional[HeartbeatSync] = None


def get_state() -> TaskState:
    """Get or initialize the global task state."""
    global _state, _storage, _sync

    if _state is None:
        _storage = TaskStorage(STATE_PATH, retention_days=RETENTION_DAYS)
        _sync = HeartbeatSync(HEARTBEAT_PATH)

        # Load from storage
        _state = _storage.load()

        # If empty, try to recover from HEARTBEAT.md
        if not _state.tasks:
            logger.info("No tasks in storage, attempting to recover from HEARTBEAT.md")
            recovered_tasks = _sync.parse_from_heartbeat()
            if recovered_tasks:
                for task in recovered_tasks:
                    _state.add_task(task)
                logger.info(f"Recovered {len(recovered_tasks)} tasks from HEARTBEAT.md")

            # Always save to ensure storage file is created
            _storage.save(_state)
            if AUTO_SYNC:
                _sync.sync(_state)

        # Cleanup old tasks
        removed = _storage.cleanup_old_tasks(_state)
        if removed > 0:
            logger.info(f"Cleaned up {removed} old completed tasks")

        # Initial sync
        if AUTO_SYNC:
            _sync.sync(_state)

    return _state


def save_and_sync(state: TaskState) -> None:
    """Save state to storage and sync to HEARTBEAT.md if enabled."""
    global _storage, _sync

    if _storage:
        _storage.save(state)

    if AUTO_SYNC and _sync:
        _sync.sync(state)


def generate_hints(tasks: List[Any], include_completed: bool = False) -> List[str]:
    """Generate actionable hints based on task analysis.

    Args:
        tasks: List of task objects
        include_completed: Whether to check completed tasks

    Returns:
        List of hint messages
    """
    hints = []
    now = datetime.now()

    # Check 1: Running tasks not updated for > 4 hours
    four_hours_ago = now - timedelta(hours=4)
    for task in tasks:
        if task.status == "Running":
            if task.updated_at < four_hours_ago:
                hours_ago = int((now - task.updated_at).total_seconds() / 3600)
                hints.append(f"⚠️ Task {task.id} hasn't been updated for {hours_ago}h. Consider updating status or adding progress notes.")

    # Check 2: Completed tasks without result
    if include_completed:
        for task in tasks:
            if task.status == "Complete" and not task.result:
                hints.append(f"📝 Task {task.id} is complete but missing result summary. Consider adding a result description.")

    return hints


# ============================================================================
# Tool Input/Output Models
# ============================================================================

class TaskCreateInput(BaseModel):
    """Input schema for task_create tool."""

    raw_user_request: str = Field(
        ...,
        description="The user's original request text or file path"
    )
    raw_reference: Optional[str] = Field(
        None,
        description="Reference file path for the task"
    )
    ideas: Optional[List[str]] = Field(
        default_factory=list,
        description="Initial solution ideas or approach list"
    )
    extra_fields: Optional[Dict[str, Any]] = Field(
        default_factory=dict,
        description="Additional fields to store with the task. "
                    "All keys must be unique and cannot duplicate reserved field names."
    )

    @field_validator('extra_fields')
    @classmethod
    def validate_extra_fields(cls, v, info):
        """Validate extra_fields keys are unique and don't conflict with reserved fields."""
        if v is None:
            return {}

        # Check for duplicate keys in extra_fields
        keys = list(v.keys())
        if len(keys) != len(set(keys)):
            seen = set()
            duplicates = set()
            for key in keys:
                if key in seen:
                    duplicates.add(key)
                seen.add(key)
            raise ValueError(f"Duplicate keys in extra_fields: {duplicates}")

        # Check for conflicts with reserved fields
        conflicts = set(v.keys()) & RESERVED_FIELDS
        if conflicts:
            raise ValueError(
                f"extra_fields contains reserved field names: {conflicts}. "
                f"Reserved fields: {sorted(RESERVED_FIELDS)}"
            )

        return v

    @field_validator('ideas', mode='before')
    @classmethod
    def normalize_ideas(cls, v):
        """Normalize ideas to a list."""
        if v is None:
            return []
        if isinstance(v, str):
            return [v]
        return v


class TaskUpdateInput(BaseModel):
    """Input schema for task_update tool."""

    task_id: str = Field(
        ...,
        description="The ID of the task to update"
    )
    updates: Dict[str, Any] = Field(
        ...,
        description="Dictionary of field names and new values to update. "
                    "Cannot update read-only fields (id, created_at)."
    )
    append_ideas: bool = Field(
        default=False,
        description="If True and 'ideas' is in updates, append new ideas to existing list"
    )

    @field_validator('updates')
    @classmethod
    def validate_updates(cls, v):
        """Validate updates dict."""
        if not v:
            raise ValueError("updates dictionary cannot be empty")

        # Check for duplicate keys
        keys = list(v.keys())
        if len(keys) != len(set(keys)):
            seen = set()
            duplicates = set()
            for key in keys:
                if key in seen:
                    duplicates.add(key)
                seen.add(key)
            raise ValueError(f"Duplicate keys in updates: {duplicates}")

        # Check for read-only fields
        read_only = {"id", "created_at"}
        conflicts = set(v.keys()) & read_only
        if conflicts:
            raise ValueError(f"Cannot update read-only fields: {conflicts}")

        return v


class TaskListInput(BaseModel):
    """Input schema for task_list tool."""

    include_completed: bool = Field(
        default=False,
        description="Whether to include completed tasks in the results"
    )
    days_to_keep_completed: int = Field(
        default=7,
        description="Days to retain completed tasks (only used when include_completed=False)"
    )


class TaskGetInput(BaseModel):
    """Input schema for task_get tool."""

    task_id: str = Field(
        ...,
        description="The ID of the task to retrieve"
    )


class TaskOutput(BaseModel):
    """Output schema for task operations."""

    model_config = ConfigDict(
        json_encoders={datetime: lambda v: v.isoformat()}
    )

    id: str
    status: str
    raw_user_request: str
    raw_reference: Optional[str] = None
    ideas: List[str] = []
    result: Optional[str] = None
    result_file: Optional[str] = None
    created_at: str
    updated_at: str
    completed_at: Optional[str] = None
    claude_session_id: Optional[str] = None
    extra_fields: Dict[str, Any] = {}


class TaskListOutput(BaseModel):
    """Output schema for task_list tool."""

    tasks: List[TaskOutput]
    count: int


# ============================================================================
# MCP Server Implementation
# ============================================================================

if USE_FASTMCP:
    # FastMCP implementation (recommended)
    mcp = FastMCP("heartbeat-task-manager")

    @mcp.tool()
    def task_create(
        raw_user_request: Annotated[str, Field(description="The COMPLETE original user request text or path to request file. This MUST be the full unmodified request - do NOT summarize or paraphrase. This field is REQUIRED and serves as the source of truth for task execution.")],
        raw_reference: Annotated[Optional[str], Field(description="Optional path to reference documents, specifications, or requirement files. Use this when the user provided a separate document with detailed requirements.")] = None,
        ideas: Annotated[Optional[List[str]], Field(description="Optional list of initial solution ideas or implementation approaches. Only add ideas if you have concrete thoughts - otherwise leave empty. These will be expanded during task execution.")] = None,
        extra_fields: Annotated[Optional[Dict[str, Any]], Field(description="Optional dictionary for custom metadata. Keys cannot be reserved field names (id, status, raw_user_request, etc.). All keys must be unique - duplicates will cause validation errors.")] = None
    ) -> Dict[str, Any]:
        """Create a new task with an auto-generated readable ID (e.g., 'Task-1', 'Task-2').

        Use this tool when the user requests a new task or action that needs to be tracked.
        This is the primary way to queue work for later execution by Claude Code or other agents.

        The task will be automatically:
        - Assigned a unique readable ID (format: Task-N)
        - Persisted to heartbeat_state.json (authoritative storage)
        - Synced to HEARTBEAT.md TODO section (if AUTO_SYNC_ENABLED)

        Usage guidelines:
        - ALWAYS record the complete, unmodified user request in raw_user_request
        - Use raw_reference to link to specification documents or requirement files
        - Add initial ideas only if you have concrete implementation thoughts
        - Do NOT pre-write detailed execution instructions - write those when task starts
        - For complex requests, break into multiple smaller tasks instead of one giant task

        Common extra_fields use cases:
        - {"priority": "high"} - Mark task urgency
        - {"parent_task": "task-id"} - Link to parent task
        - {"tags": ["frontend", "ui"]} - Categorize task
        - {"estimated_hours": 4} - Time estimation
        """
        state = get_state()

        # Create new task
        task_data = {
            "raw_user_request": raw_user_request,
            "ideas": ideas or [],
            "extra_fields": extra_fields or {}
        }

        if raw_reference:
            task_data["raw_reference"] = raw_reference

        task = Task(**task_data)

        # Add to state
        state.add_task(task)
        save_and_sync(state)

        logger.info(f"Created task {task.id}: {raw_user_request[:50]}...")

        # Return as dict
        return task.model_dump()

    @mcp.tool()
    def task_update(
        task_id: Annotated[str, Field(description="The ID of the task to update (e.g., 'Task-1'). Must be an existing task ID. Use task_list() to find valid IDs.")],
        updates: Annotated[Dict[str, Any], Field(description="Dictionary of field names and their new values. Cannot update read-only fields: 'id' and 'created_at'. Can update any task field including: status, raw_reference, ideas, result, result_file, claude_session_id, or add new fields to extra_fields.")],
        append_ideas: Annotated[bool, Field(description="If True and 'ideas' is in updates, new ideas are appended to the existing ideas list instead of replacing it. Useful for adding progress notes without losing previous ideas. Default is False (replace behavior).")] = False
    ) -> Dict[str, Any]:
        """Update one or more fields of an existing task.

        Use this tool to:
        - Change task status (Pending → Running → Complete/Fail)
        - Add progress updates or new ideas during execution
        - Record results and link to output files
        - Track execution notes and findings

        Common update scenarios:
        1. Starting a task: updates={"status": "Running"}
        2. Adding progress: updates={"ideas": ["New approach discovered"]}, append_ideas=true
        3. Completing: updates={"status": "Complete", "result": "Summary", "result_file": "/path/to/report.md"}
        4. Failing: updates={"status": "Fail", "result": "Reason for failure"}
        5. Recording Claude session: updates={"claude_session_id": "wild-coral"}

        Auto-behaviors:
        - Setting status to "Complete" or "Fail" automatically sets completed_at timestamp
        - updated_at is ALWAYS updated to current time automatically
        - Unknown field names are stored in extra_fields automatically
        """
        state = get_state()

        # Validate updates
        read_only = {"id", "created_at"}
        conflicts = set(updates.keys()) & read_only
        if conflicts:
            raise ValueError(f"Cannot update read-only fields: {conflicts}")

        # Get task
        task = state.get_task(task_id)
        if not task:
            raise ValueError(f"Task not found: {task_id}")

        # Handle ideas append
        if "ideas" in updates and append_ideas:
            existing_ideas = list(task.ideas) if task.ideas else []
            new_ideas = updates["ideas"]
            if isinstance(new_ideas, str):
                new_ideas = [new_ideas]
            updates["ideas"] = existing_ideas + new_ideas

        # Handle status changes that require completed_at
        if "status" in updates and updates["status"] in ("Complete", "Fail"):
            updates["completed_at"] = datetime.now()

        # Always update updated_at
        updates["updated_at"] = datetime.now()

        # Apply updates
        for key, value in updates.items():
            if hasattr(task, key):
                setattr(task, key, value)
            else:
                # Add to extra_fields
                task.extra_fields[key] = value

        save_and_sync(state)

        logger.info(f"Updated task {task_id}: {list(updates.keys())}")

        return task.model_dump()

    @mcp.tool()
    def task_list(
        include_completed: Annotated[bool, Field(description="Whether to include tasks with status 'Complete' or 'Fail'. Default is False, which only shows active (Pending/Running) tasks. Set to True to see all historical tasks including completed ones.")] = False,
        days_to_keep_completed: Annotated[int, Field(description="Number of days to retain completed tasks in storage. This parameter affects background cleanup, not query filtering. Completed tasks older than this many days are automatically removed. Default is 7 days. Set to 0 to disable cleanup entirely.")] = 7
    ) -> Dict[str, Any]:
        """List all tasks with automated health checks.

        Use this tool to:
        - Get an overview of all pending and active work (heartbeat check)
        - Find tasks that need attention via automated hints
        - Review task history and completed work
        - Check status before updating a task

        Typical usage patterns:
        1. Heartbeat check: task_list(include_completed=False) - shows what needs attention
        2. Review completed work: task_list(include_completed=True, days_to_keep_completed=30)
        3. Find specific task: Use returned list and filter by task_id

        Automated hints include:
        - ⚠️ Running tasks not updated for > 4 hours
        - 📝 Completed tasks missing result summary

        Filtering behavior:
        - include_completed=False (default): Only returns tasks with status "Pending" or "Running"
        - include_completed=True: Returns all tasks regardless of status
        - days_to_keep_completed only affects what's stored, not the query results

        The returned 'count' field tells you the total number of tasks in the result.
        """
        state = get_state()

        if include_completed:
            tasks = state.tasks
        else:
            tasks = state.get_active_tasks(include_completed=False)

        # Generate hints
        hints = generate_hints(tasks, include_completed=include_completed)

        result = {
            "tasks": [task.model_dump() for task in tasks],
            "count": len(tasks),
            "hints": hints
        }

        logger.info(f"Listed {len(tasks)} tasks (include_completed={include_completed})")

        return result

    @mcp.tool()
    def task_get(
        task_id: Annotated[str, Field(description="The unique identifier of the task to retrieve (e.g., 'Task-1'). Must be an exact match to an existing task ID. Use task_list() to discover valid task IDs if you don't know them.")]
    ) -> Dict[str, Any]:
        """Get a single task by its ID with all details.

        Use this tool to:
        - Retrieve full task details before executing it
        - Review task status and progress
        - Check raw_user_request and reference files before starting work
        - Verify task exists before updating it

        Difference from task_list:
        - task_get returns ONE task by ID (faster, no iteration needed)
        - task_list returns MULTIPLE tasks (useful for overview)
        - Use task_get when you know the specific task_id you want

        The returned object contains ALL task data including:
        - id: Task identifier
        - status: Current status (Pending/Running/Complete/Fail)
        - raw_user_request: Original user request (source of truth)
        - raw_reference: Path to reference document (if any)
        - ideas: List of implementation ideas and progress notes
        - result: Result summary (for completed tasks)
        - result_file: Path to result output file (if any)
        - created_at, updated_at, completed_at: Timestamps
        - claude_session_id: Claude Code session (if delegated)
        - extra_fields: Any custom metadata
        """
        state = get_state()

        task = state.get_task(task_id)
        if not task:
            raise ValueError(f"Task not found: {task_id}")

        logger.debug(f"Retrieved task {task_id}")

        return task.model_dump()

    # Add resources for state inspection
    @mcp.resource("heartbeat://state")
    def get_state_resource() -> str:
        """Get current task state as JSON."""
        state = get_state()
        import json
        return json.dumps({
            "tasks": [task.model_dump() for task in state.tasks],
            "count": len(state.tasks)
        }, indent=2, default=str)

    @mcp.resource("heartbeat://config")
    def get_config_resource() -> str:
        """Get current server configuration."""
        import json
        return json.dumps({
            "heartbeat_path": HEARTBEAT_PATH,
            "state_path": STATE_PATH,
            "retention_days": RETENTION_DAYS,
            "auto_sync": AUTO_SYNC,
            "workspace_path": WORKSPACE_PATH
        }, indent=2)


else:
    # Fallback: Standard MCP SDK implementation
    # This is more complex and requires manual handler registration
    mcp = Server("heartbeat-task-manager")

    @mcp.call_tool()
    async def handle_tool_call(name: str, arguments: Dict[str, Any]) -> List[TextContent]:
        """Handle tool calls for the standard MCP SDK."""
        state = get_state()

        try:
            if name == "task_create":
                input_data = TaskCreateInput(**arguments)
                task_data = {
                    "raw_user_request": input_data.raw_user_request,
                    "ideas": input_data.ideas,
                    "extra_fields": input_data.extra_fields
                }
                if input_data.raw_reference:
                    task_data["raw_reference"] = input_data.raw_reference

                task = Task(**task_data)
                state.add_task(task)
                save_and_sync(state)

                return [TextContent(
                    type="text",
                    text=json.dumps(task.model_dump(), default=str)
                )]

            elif name == "task_update":
                input_data = TaskUpdateInput(**arguments)
                task = state.get_task(input_data.task_id)
                if not task:
                    raise ValueError(f"Task not found: {input_data.task_id}")

                # Handle ideas append
                updates = input_data.updates.copy()
                if "ideas" in updates and input_data.append_ideas:
                    existing = list(task.ideas) if task.ideas else []
                    new = updates["ideas"]
                    if isinstance(new, str):
                        new = [new]
                    updates["ideas"] = existing + new

                # Handle status changes
                if "status" in updates and updates["status"] in ("Complete", "Fail"):
                    updates["completed_at"] = datetime.now()

                updates["updated_at"] = datetime.now()

                for key, value in updates.items():
                    if hasattr(task, key):
                        setattr(task, key, value)
                    else:
                        task.extra_fields[key] = value

                save_and_sync(state)

                return [TextContent(
                    type="text",
                    text=json.dumps(task.model_dump(), default=str)
                )]

            elif name == "task_list":
                input_data = TaskListInput(**arguments)

                if input_data.include_completed:
                    tasks = state.tasks
                else:
                    tasks = state.get_active_tasks(include_completed=False)

                # Generate hints
                hints = generate_hints(tasks, include_completed=input_data.include_completed)

                result = {
                    "tasks": [t.model_dump() for t in tasks],
                    "count": len(tasks),
                    "hints": hints
                }

                return [TextContent(
                    type="text",
                    text=json.dumps(result, default=str)
                )]

            elif name == "task_get":
                input_data = TaskGetInput(**arguments)
                task = state.get_task(input_data.task_id)
                if not task:
                    raise ValueError(f"Task not found: {input_data.task_id}")

                return [TextContent(
                    type="text",
                    text=json.dumps(task.model_dump(), default=str)
                )]

            else:
                raise ValueError(f"Unknown tool: {name}")

        except Exception as e:
            logger.error(f"Error in tool call {name}: {e}")
            import traceback
            return [TextContent(
                type="text",
                text=json.dumps({"error": str(e), "traceback": traceback.format_exc()})
            )]

    # Register tools
    mcp._tools_map = {
        "task_create": Tool(
            name="task_create",
            description="Create a new task with an auto-generated readable ID",
            inputSchema=TaskCreateInput.model_json_schema()
        ),
        "task_update": Tool(
            name="task_update",
            description="Update one or more fields of an existing task",
            inputSchema=TaskUpdateInput.model_json_schema()
        ),
        "task_list": Tool(
            name="task_list",
            description="List all tasks with their details",
            inputSchema=TaskListInput.model_json_schema()
        ),
        "task_get": Tool(
            name="task_get",
            description="Get a single task by ID",
            inputSchema=TaskGetInput.model_json_schema()
        )
    }


def main():
    """Main entry point for the MCP server."""
    logger.info("Starting Heartbeat Task Manager MCP Server...")

    if USE_FASTMCP:
        # FastMCP - run with stdio transport
        mcp.run(transport="stdio")
    else:
        # Standard MCP SDK
        import asyncio
        asyncio.run(stdio_server(mcp))


if __name__ == "__main__":
    main()
