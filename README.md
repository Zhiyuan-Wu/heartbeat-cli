# Heartbeat Task Manager MCP Server

A Model Context Protocol (MCP) server for managing AI Agent task lists with automatic synchronization to HEARTBEAT.md files.

## Features

- **Dual Mode Operation**: Use as MCP server or standalone CLI tool
- **Task Management**: Create, update, list, and retrieve tasks with auto-generated readable IDs (Task-1, Task-2, etc.)
- **Persistent Storage**: JSON-based state storage that survives server restarts
- **Auto-Sync**: Automatic synchronization to HEARTBEAT.md TODO section
- **Task Lifecycle**: Automatic cleanup of completed tasks after a retention period (default 7 days)
- **Recent Tasks Display**: Recently completed tasks shown for configurable period (default 4 hours)
- **Complete Task Info**: All non-empty fields are displayed in HEARTBEAT.md
- **Batch Updates**: Update multiple task fields in a single operation
- **Flexible Fields**: Support for custom extra fields

## Installation

### Requirements

- python3 3.10 or higher
- pip or poetry for package management

### Install Dependencies

```bash
pip install -r requirements.txt
```

Or with pip:

```bash
pip install fastmcp pydantic
```

## Quick Start

### Running the Server (MCP Mode)

```bash
HEARTBEAT_FILE_PATH=/path/to/HEARTBEAT.md \
HEARTBEAT_STATE_PATH=/path/to/heartbeat_state.json \
python3 mcp_server.py
```

### Using CLI Mode

You can also use the task manager directly from the command line without running an MCP server:

> **📖 Detailed CLI Documentation:** See [CLI.md](CLI.md) for complete CLI usage guide and best practices.

```bash
# Set environment variables (optional, defaults will be used if not set)
export HEARTBEAT_FILE_PATH="./HEARTBEAT.md"
export HEARTBEAT_STATE_PATH="./heartbeat_state.json"

# Create a task
python3 cli.py task_create "Implement user authentication"

# Create with ideas and extra fields
python3 cli.py task_create "Fix login bug" --ideas '["Check logs", "Reproduce issue"]' --extra-fields '{"priority": "high"}'

# List active tasks (includes Pending, Running, and recently completed within 4 hours)
python3 cli.py task_list

# List all tasks including completed
python3 cli.py task_list --include-completed

# Get a specific task
python3 cli.py task_get Task-1

# Update task status
python3 cli.py task_update Task-1 '{"status": "Running"}'

# Add progress note (ideas auto-append)
python3 cli.py task_update Task-1 '{"ideas": "Progress update"}'

# Mark task as complete
python3 cli.py task_update Task-1 '{"status": "Complete", "result": "Authentication implemented successfully"}'
```

### MCP Client Configuration

Add to your MCP client configuration:

```json
{
  "mcpServers": {
    "heartbeat-task-manager": {
      "command": "python",
      "args": ["/absolute/path/to/checklist-mcp/mcp_server.py"],
      "env": {
        "HEARTBEAT_FILE_PATH": "/path/to/HEARTBEAT.md",
        "HEARTBEAT_STATE_PATH": "/path/to/heartbeat_state.json",
        "WORKSPACE_PATH": "/path/to/workspace",
        "TASK_RETENTION_DAYS": "7",
        "TASK_RECENT_HOURS": "4",
        "AUTO_SYNC_ENABLED": "true",
        "LOG_LEVEL": "INFO"
      }
    }
  }
}
```

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `HEARTBEAT_FILE_PATH` | No* | `./HEARTBEAT.md` | Path to HEARTBEAT.md file |
| `HEARTBEAT_STATE_PATH` | No | `<heartbeat_dir>/heartbeat_state.json` | Path to JSON state file |
| `WORKSPACE_PATH` | No | Current directory | Workspace root directory |
| `TASK_RETENTION_DAYS` | No | `7` | Days to retain completed tasks (permanent removal after this period) |
| `TASK_RECENT_HOURS` | No | `4` | Hours to show recently completed tasks in HEARTBEAT.md (0 = disabled) |
| `AUTO_SYNC_ENABLED` | No | `true` | Enable auto-sync to HEARTBEAT.md |
| `LOG_LEVEL` | No | `INFO` | Logging level (DEBUG, INFO, WARNING, ERROR) |

*While not strictly required, it's highly recommended to set `HEARTBEAT_FILE_PATH`.

## Available Tools

### task_create

Create a new task with an auto-generated readable ID.

**Parameters:**
- `raw_user_request` (string, required): The user's original request text
- `raw_reference` (string, optional): Reference file path
- `ideas` (array of string, optional): Initial solution ideas
- `extra_fields` (object, optional): Additional custom fields

**Example:**
```python
{
  "raw_user_request": "Implement user authentication",
  "raw_reference": "/docs/auth-spec.md",
  "ideas": ["Use JWT tokens", "Add OAuth2 support"],
  "extra_fields": {"priority": "high", "tags": ["security", "auth"]}
}
```

**Returns:**
The created task object with its assigned ID (e.g., `"Task-1"`).

### task_update

Update one or more fields of an existing task.

**Parameters:**
- `task_id` (string, required): The ID of the task to update
- `updates` (object, required): Dictionary of field names and new values
- `append_ideas` (boolean, optional): If true and `updates` contains `ideas`, append to existing list

**Example:**
```python
{
  "task_id": "Task-1",
  "updates": {
    "status": "Running",
    "ideas": ["First step: Design database schema"],
    "result": "Schema designed, moving to implementation"
  },
  "append_ideas": true
}
```

**Returns:**
The updated task object.

### task_list

List all tasks with their details.

**Parameters:**
- `include_completed` (boolean, optional): Whether to include completed tasks (default: false)
- `days_to_keep_completed` (integer, optional): Days to retain completed tasks (default: 7)

**Returns:**
```python
{
  "tasks": [...],  # Array of task objects
  "count": 5
}
```

### task_get

Get a single task by ID.

**Parameters:**
- `task_id` (string, required): The ID of the task to retrieve

**Returns:**
The task object, or an error if not found.

## Task Object Structure

```python
{
  "id": "Task-1",                   # Auto-generated readable ID
  "status": "Pending",              # Pending/Running/Complete/Fail
  "raw_user_request": "...",        # Original request
  "raw_reference": "/path/to/ref",  # Reference file (optional)
  "ideas": ["idea1", "idea2"],      # Solution ideas
  "result": "Completed result",     # Result description (optional)
  "result_file": "/path/to/file",   # Result file path (optional)
  "created_at": "2024-01-01T...",   # ISO timestamp
  "updated_at": "2024-01-01T...",   # ISO timestamp
  "completed_at": "2024-01-02T...", # ISO timestamp (optional)
  "claude_session_id": "...",       # Session ID (optional)
  "extra_fields": {                 # Custom fields
    "priority": "high",
    "tags": ["frontend", "ui"]
  }
}
```

## Development

### Running Tests

#### Unit Tests

```bash
pytest tests/test_unit.py -v
```

#### Integration Tests (with MCP Inspector)

```bash
chmod +x tests/test_mcp_server.sh
./tests/test_mcp_server.sh
```

### Project Structure

```
checklist-mcp/
├── src/
│   ├── __init__.py
│   ├── models.py          # Data models (Task, TaskState)
│   ├── storage.py         # JSON persistence
│   ├── heartbeat_sync.py  # HEARTBEAT.md synchronization
│   └── server.py          # MCP server implementation
├── tests/
│   ├── __init__.py
│   ├── test_unit.py       # Unit tests
│   └── test_mcp_server.sh # Integration tests
├── mcp_server.py          # MCP server entry point
├── cli.py                 # CLI entry point
├── requirements.txt       # python3 dependencies
├── pyproject.toml        # Package configuration
└── README.md             # This file
```

## How It Works

### Architecture

```
┌─────────────────────┐
│   MCP Client        │
│  (AI Agent)         │
└──────────┬──────────┘
           │ MCP Protocol
           ▼
┌─────────────────────┐
│   MCP Server        │
│  ┌───────────────┐  │
│  │ Tool Handlers │  │
│  └───────┬───────┘  │
│          │          │
│  ┌───────▼───────┐  │
│  │  Task State   │  │
│  └───────┬───────┘  │
└──────────┼──────────┘
           │
     ┌─────┴─────┐
     ▼           ▼
┌─────────┐  ┌─────────┐
│  JSON   │  │HEARTBEAT│
│  State  │  │   .md   │
└─────────┘  └─────────┘
```

### Synchronization Flow

1. Agent calls MCP tool (e.g., `task_create`)
2. Server updates in-memory state
3. Server saves to JSON file (authoritative)
4. Server syncs to HEARTBEAT.md TODO section (view)
5. Returns result to Agent

### Task Lifecycle

1. **Pending**: Created, waiting to start
2. **Running**: Currently being worked on
3. **Complete**: Successfully finished
4. **Fail**: Failed or abandoned

Completed/Failed tasks are automatically cleaned up after `TASK_RETENTION_DAYS`.

## Troubleshooting

### Server Won't Start

- Check python3 version (3.10+ required)
- Verify dependencies: `pip install -r requirements.txt`
- Check environment variables are set correctly

### HEARTBEAT.md Not Updating

- Verify `AUTO_SYNC_ENABLED=true`
- Check file permissions on HEARTBEAT.md
- Look for errors in server logs

### Tasks Not Persisting

- Verify `HEARTBEAT_STATE_PATH` is writable
- Check disk space
- Review server logs for JSON serialization errors

### State Recovery

If `heartbeat_state.json` is corrupted, the server will attempt to recover from HEARTBEAT.md by parsing `<!-- task_id: ... -->` comments.

## License

MIT

## Contributing

Contributions are welcome! Please feel free to submit pull requests or open issues.
