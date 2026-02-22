#!/usr/bin/env python3
"""CLI interface for Heartbeat Task Manager.

Provides command-line access to task management tools outside of MCP mode.
Usage: python cli.py <tool_name> <args>
"""

import os
import sys
import json
import argparse
from pathlib import Path
from datetime import datetime, timedelta

# Add src directory to path
src_dir = Path(__file__).parent / "src"
sys.path.insert(0, str(src_dir))

from src.models import Task, TaskState
from src.storage import TaskStorage
from src.heartbeat_sync import HeartbeatSync


# Configuration from environment
def get_config():
    """Get configuration from environment variables."""
    heartbeat_path = os.getenv("HEARTBEAT_FILE_PATH", "./HEARTBEAT.md")
    state_path = os.getenv("HEARTBEAT_STATE_PATH")

    if not state_path:
        heartbeat_dir = Path(heartbeat_path).parent
        state_path = str(heartbeat_dir / "heartbeat_state.json")

    retention_days = int(os.getenv("TASK_RETENTION_DAYS", "7"))
    auto_sync = os.getenv("AUTO_SYNC_ENABLED", "true").lower() == "true"
    recent_hours = int(os.getenv("TASK_RECENT_HOURS", "4"))

    return {
        "heartbeat_path": heartbeat_path,
        "state_path": state_path,
        "retention_days": retention_days,
        "auto_sync": auto_sync,
        "recent_hours": recent_hours
    }


def get_state_and_storage(config):
    """Get initialized state and storage objects."""
    storage = TaskStorage(config["state_path"], retention_days=config["retention_days"])
    sync = HeartbeatSync(config["heartbeat_path"], recent_hours=config["recent_hours"]) if config["auto_sync"] else None

    # Load from storage
    state = storage.load()

    # If empty, try to recover from HEARTBEAT.md
    if not state.tasks and sync:
        print(f"No tasks in storage, attempting to recover from {config['heartbeat_path']}")
        recovered_tasks = sync.parse_from_heartbeat()
        if recovered_tasks:
            for task in recovered_tasks:
                state.add_task(task)
            print(f"Recovered {len(recovered_tasks)} tasks from HEARTBEAT.md")
        # Always save to ensure storage file is created
        storage.save(state)
        if sync:
            sync.sync(state)

    # Cleanup old tasks
    removed = storage.cleanup_old_tasks(state)
    if removed > 0:
        print(f"Cleaned up {removed} old completed tasks")

    return state, storage, sync


def save_and_sync(state, storage, sync):
    """Save state to storage and sync to HEARTBEAT.md if enabled."""
    storage.save(state)
    if sync:
        sync.sync(state)


# ============================================================================
# Tool Commands
# ============================================================================

def cmd_task_create(args):
    """Create a new task."""
    config = get_config()
    state, storage, sync = get_state_and_storage(config)

    # Prepare extra fields
    extra_fields = {}
    if args.extra_fields:
        try:
            extra_fields = json.loads(args.extra_fields)
        except json.JSONDecodeError as e:
            print(f"Error: Invalid JSON in extra_fields: {e}", file=sys.stderr)
            return 1

    # Prepare ideas
    ideas = []
    if args.ideas:
        try:
            ideas = json.loads(args.ideas)
            if isinstance(ideas, str):
                ideas = [ideas]
        except json.JSONDecodeError:
            # If not JSON, treat as single idea
            ideas = [args.ideas]

    # Create task
    task_data = {
        "raw_user_request": args.raw_user_request,
        "ideas": ideas,
        "extra_fields": extra_fields
    }

    if args.raw_reference:
        task_data["raw_reference"] = args.raw_reference

    task = Task(**task_data)
    state.add_task(task)
    save_and_sync(state, storage, sync)

    print(f"Created task {task.id}")
    print(json.dumps(task.model_dump(), indent=2, ensure_ascii=False))
    return 0


def cmd_task_update(args):
    """Update an existing task."""
    config = get_config()
    state, storage, sync = get_state_and_storage(config)

    # Get task
    task = state.get_task(args.task_id)
    if not task:
        print(f"Error: Task not found: {args.task_id}", file=sys.stderr)
        return 1

    # Parse updates
    try:
        updates = json.loads(args.updates)
    except json.JSONDecodeError as e:
        print(f"Error: Invalid JSON in updates: {e}", file=sys.stderr)
        return 1

    # Validate updates
    read_only = {"id", "created_at"}
    conflicts = set(updates.keys()) & read_only
    if conflicts:
        print(f"Error: Cannot update read-only fields: {conflicts}", file=sys.stderr)
        return 1

    # Handle ideas append (default behavior - always append)
    if "ideas" in updates:
        existing_ideas = list(task.ideas) if task.ideas else []
        new_ideas = updates["ideas"]
        if isinstance(new_ideas, str):
            new_ideas = [new_ideas]
        updates["ideas"] = existing_ideas + new_ideas

    # Handle status changes
    if "status" in updates and updates["status"] in ("Complete", "Fail"):
        from datetime import datetime
        updates["completed_at"] = datetime.now()

    # Always update updated_at
    from datetime import datetime
    updates["updated_at"] = datetime.now()

    # Apply updates
    for key, value in updates.items():
        if hasattr(task, key):
            setattr(task, key, value)
        else:
            task.extra_fields[key] = value

    save_and_sync(state, storage, sync)

    print(f"Updated task {task.id}")
    print(json.dumps(task.model_dump(), indent=2, ensure_ascii=False))
    return 0


def generate_hints(tasks, include_completed=False):
    """Generate actionable hints based on task analysis."""
    hints = []
    now = datetime.now()

    # Check 1: Running tasks not updated for > 4 hours
    four_hours_ago = now - timedelta(hours=4)
    for task in tasks:
        if task.status == "Running":
            if task.updated_at < four_hours_ago:
                hours_ago = int((now - task.updated_at).total_seconds() / 3600)
                hints.append(f"⚠️  Task {task.id} hasn't been updated for {hours_ago}h. Remember to update status or add progress notes.")

    # Check 2: Completed tasks without result
    if include_completed:
        for task in tasks:
            if task.status == "Complete" and not task.result:
                hints.append(f"📝 Task {task.id} is complete but missing result summary. Consider adding: `cli.py task_update {task.id} '{{\"result\": \"Your summary here\"}}'`")

    return hints


def cmd_task_list(args):
    """List all tasks with simplified output."""
    config = get_config()
    state, storage, sync = get_state_and_storage(config)

    if args.include_completed:
        # Include all tasks when --include-completed is specified
        tasks = state.tasks
    else:
        # Default behavior: include active tasks + recently completed (default 4 hours)
        tasks = state.get_active_tasks(include_completed=False, recent_hours=config["recent_hours"])

    # Simplified output format
    print(f"Tasks: {len(tasks)}\n")

    if tasks:
        # Header
        print(f"{'ID':<10} {'Status':<12} {'Description'}")
        print("-" * 80)

        # Task rows
        for task in tasks:
            desc = task.raw_user_request[:50] + "..." if len(task.raw_user_request) > 50 else task.raw_user_request
            print(f"{task.id:<10} {task.status:<12} {desc}")

    # Generate and display hints
    hints = generate_hints(tasks, include_completed=args.include_completed)
    if hints:
        print("\n💡 Hints:")
        for hint in hints:
            print(f"  {hint}")
    else:
        print("\n✅ All checks passed!")

    print(f"\n💾 Use 'python cli.py task_get <ID>' for full details")

    # Also output JSON for scripting (can be parsed)
    result = {
        "tasks": [task.model_dump() for task in tasks],
        "count": len(tasks)
    }

    return 0


def cmd_task_get(args):
    """Get a single task by ID."""
    config = get_config()
    state, storage, sync = get_state_and_storage(config)

    task = state.get_task(args.task_id)
    if not task:
        print(f"Error: Task not found: {args.task_id}", file=sys.stderr)
        return 1

    print(json.dumps(task.model_dump(), indent=2, ensure_ascii=False))
    return 0


# ============================================================================
# Main CLI Entry Point
# ============================================================================

def main():
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Heartbeat Task Manager CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Create a task
  python cli.py task_create "Implement user authentication"

  # Create a task with reference and ideas
  python cli.py task_create "Fix bug in login" --raw-reference "/docs/bug.md" --ideas '["Check logs", "Reproduce issue"]'

  # Create a task with extra fields
  python cli.py task_create "High priority task" --extra-fields '{"priority": "high"}'

  # Update task status
  python cli.py task_update Task-1 '{"status": "Running"}'

  # Update with progress note (ideas are auto-appended)
  python cli.py task_update Task-1 '{"ideas": "New progress note"}'

  # Mark task as complete
  python cli.py task_update Task-1 '{"status": "Complete", "result": "Done!"}'

  # List active tasks
  python cli.py task_list

  # List all tasks including completed
  python cli.py task_list --include-completed

  # Get specific task
  python cli.py task_get Task-1
        """
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    subparsers.required = True

    # task_create command
    create_parser = subparsers.add_parser("task_create", help="Create a new task")
    create_parser.add_argument("raw_user_request", help="The user's original request text")
    create_parser.add_argument("--raw-reference", help="Reference file path")
    create_parser.add_argument("--ideas", help="Initial ideas (JSON array or string)")
    create_parser.add_argument("--extra-fields", help="Extra fields as JSON object")

    # task_update command
    update_parser = subparsers.add_parser("task_update", help="Update an existing task")
    update_parser.add_argument("task_id", help="The ID of the task to update")
    update_parser.add_argument("updates", help="Updates as JSON object")

    # task_list command
    list_parser = subparsers.add_parser("task_list", help="List tasks")
    list_parser.add_argument("--include-completed", action="store_true",
                            help="Include all completed tasks (not just recent ones)")

    # task_get command
    get_parser = subparsers.add_parser("task_get", help="Get a task by ID")
    get_parser.add_argument("task_id", help="The ID of the task to retrieve")

    args = parser.parse_args()

    # Route to appropriate command
    commands = {
        "task_create": cmd_task_create,
        "task_update": cmd_task_update,
        "task_list": cmd_task_list,
        "task_get": cmd_task_get,
    }

    cmd_func = commands.get(args.command)
    if cmd_func:
        return cmd_func(args)
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    sys.exit(main())
