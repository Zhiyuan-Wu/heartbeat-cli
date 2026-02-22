"""Module for synchronizing task state to HEARTBEAT.md file."""

import re
from pathlib import Path
from typing import Optional, List
from datetime import datetime
import logging

from .models import Task, TaskState


logger = logging.getLogger(__name__)


# TODO section markers
TODO_SECTION_START = "## TODO"
TODO_SECTION_END_PREFIX = "## "  # Next section after TODO


def escape_markdown(text: str) -> str:
    """Escape special characters in Markdown text.

    Args:
        text: Text to escape

    Returns:
        Escaped text safe for Markdown
    """
    if not text:
        return ""
    # Only escape characters that would break Markdown structure
    # Don't escape within code blocks or inline code
    return text.replace('\\', '\\\\').replace('*', '\\*').replace('_', '\\_')


def format_task_entry(task: Task) -> str:
    """Format a task as a HEARTBEAT.md TODO entry.

    Displays all non-empty fields including extra_fields.

    Args:
        task: The task to format

    Returns:
        Formatted Markdown string
    """
    status_indicator = {
        "Pending": "Pending",
        "Running": "Running",
        "Complete": "Complete",
        "Fail": "Failed"
    }.get(task.status, " ")

    lines = []
    lines.append(f"- [{status_indicator}] {task.id}:")

    # Core fields - display all non-empty fields
    if task.raw_user_request:
        lines.append(f"  - Raw User Request: {task.raw_user_request}")

    if task.raw_reference:
        lines.append(f"  - Raw Reference: {task.raw_reference}")

    if task.ideas:
        lines.append(f"  - Idea:")
        for idea in task.ideas:
            lines.append(f"    - {idea}")

    if task.status:
        lines.append(f"  - Status: {task.status}")

    if task.result:
        result_preview = task.result[:200] + "..." if len(task.result) > 200 else task.result
        lines.append(f"  - Result: {result_preview}")

    if task.result_file:
        lines.append(f"  - Result File: {task.result_file}")

    if task.created_at:
        lines.append(f"  - Created At: {task.created_at.isoformat()}")

    if task.updated_at:
        lines.append(f"  - Updated At: {task.updated_at.isoformat()}")

    if task.completed_at:
        lines.append(f"  - Completed At: {task.completed_at.isoformat()}")

    if task.claude_session_id:
        lines.append(f"  - Claude Session ID: {task.claude_session_id}")

    # Display all non-empty extra_fields
    if task.extra_fields:
        for key, value in sorted(task.extra_fields.items()):
            if value is not None and value != "":
                # Format value based on type
                if isinstance(value, (list, dict)):
                    import json
                    value_str = json.dumps(value, ensure_ascii=False)
                else:
                    value_str = str(value)
                lines.append(f"  - {key}: {value_str}")

    # Add task ID as HTML comment for round-trip sync
    lines.append(f"  <!-- task_id: {task.id} -->")

    return "\n".join(lines)


class HeartbeatSync:
    """Handles synchronization of task state to HEARTBEAT.md."""

    def __init__(self, heartbeat_path: str, recent_hours: int = 0):
        """Initialize the heartbeat sync manager.

        Args:
            heartbeat_path: Path to the HEARTBEAT.md file
            recent_hours: Hours to show recently completed tasks (0 = disabled)
        """
        self.heartbeat_path = Path(heartbeat_path)
        self.recent_hours = recent_hours

    def sync(self, state: TaskState) -> bool:
        """Sync task state to HEARTBEAT.md TODO section.

        This updates only the TODO section, preserving all other content.

        Args:
            state: The current task state

        Returns:
            True if sync was successful, False otherwise
        """
        try:
            # Read existing file or create new one
            if self.heartbeat_path.exists():
                content = self.heartbeat_path.read_text(encoding='utf-8')
            else:
                content = "# HEARTBEAT\n\n## Routine\n\n- (Your routine items here)\n\n"

            # Find and replace TODO section
            new_content = self._update_todo_section(content, state)

            # Write back
            self.heartbeat_path.parent.mkdir(parents=True, exist_ok=True)
            self.heartbeat_path.write_text(new_content, encoding='utf-8')
            logger.debug(f"Synced {len(state.tasks)} tasks to {self.heartbeat_path}")
            return True

        except Exception as e:
            logger.error(f"Failed to sync to {self.heartbeat_path}: {e}")
            return False

    def _update_todo_section(self, content: str, state: TaskState) -> str:
        """Update the TODO section of the HEARTBEAT.md content.

        Args:
            content: Existing file content
            state: Current task state

        Returns:
            Updated content with new TODO section
        """
        lines = content.split('\n')

        # Find TODO section
        todo_start_idx = None
        for idx, line in enumerate(lines):
            if line.strip() == TODO_SECTION_START:
                todo_start_idx = idx
                break

        # If no TODO section, append it
        if todo_start_idx is None:
            lines.append("")
            lines.append(TODO_SECTION_START)
            todo_start_idx = len(lines) - 1

        # Find end of TODO section (next ## heading or EOF)
        todo_end_idx = None
        for idx in range(todo_start_idx + 1, len(lines)):
            if lines[idx].startswith(TODO_SECTION_END_PREFIX):
                todo_end_idx = idx
                break

        # Generate new TODO content
        active_tasks = state.get_active_tasks(include_completed=False, recent_hours=self.recent_hours)
        if not active_tasks:
            todo_content = "\nNo active tasks.\n"
        else:
            todo_content = "\n" + "\n\n".join(
                format_task_entry(task) for task in active_tasks
            ) + "\n"

        # Replace or insert TODO section
        if todo_end_idx is not None:
            # Replace existing TODO section
            new_lines = (
                lines[:todo_start_idx] +
                [TODO_SECTION_START] +
                [todo_content] +
                lines[todo_end_idx:]
            )
        else:
            # Replace to end of file
            new_lines = (
                lines[:todo_start_idx] +
                [TODO_SECTION_START] +
                [todo_content]
            )

        return "\n".join(new_lines)

    def parse_from_heartbeat(self) -> Optional[List[Task]]:
        """Parse existing tasks from HEARTBEAT.md TODO section.

        This is used for recovery/migration when JSON state is missing.

        Args:
            None

        Returns:
            List of parsed tasks, or None if parsing failed
        """
        if not self.heartbeat_path.exists():
            return None

        try:
            content = self.heartbeat_path.read_text(encoding='utf-8')

            # Find TODO section
            in_todo = False
            todo_lines = []
            for line in content.split('\n'):
                if line.strip() == TODO_SECTION_START:
                    in_todo = True
                    continue
                if in_todo:
                    if line.startswith(TODO_SECTION_END_PREFIX):
                        break
                    todo_lines.append(line)

            # Parse tasks from TODO content
            # This is a simple parser - looks for <!-- task_id: ... --> comments
            tasks = []
            current_task_data = {}

            for line in todo_lines:
                # Look for task ID comment
                task_id_match = re.search(r'<!--\s*task_id:\s*(\S+)\s*-->', line)
                if task_id_match:
                    task_id = task_id_match.group(1)
                    # Create task from accumulated data
                    if current_task_data.get('id') != task_id:
                        if current_task_data:
                            tasks.append(Task(**current_task_data))
                        current_task_data = {'id': task_id}
                    continue

                # Parse task fields (simplified)
                if line.strip().startswith('- ['):
                    # Task header line
                    match = re.search(r'-\s*\[.\]\s+(\S+):\s+(.+)', line)
                    if match:
                        if current_task_data and 'id' not in current_task_data:
                            current_task_data['id'] = match.group(1)
                        current_task_data['raw_user_request'] = match.group(2).strip()

            # Add last task
            if current_task_data:
                tasks.append(Task(**current_task_data))

            return tasks if tasks else None

        except Exception as e:
            logger.error(f"Failed to parse tasks from {self.heartbeat_path}: {e}")
            return None
