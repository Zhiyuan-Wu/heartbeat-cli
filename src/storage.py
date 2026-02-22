"""Storage module for persisting task state to JSON."""

import json
import os
from pathlib import Path
from typing import Optional
from datetime import datetime, timedelta
import logging

from .models import TaskState, Task


logger = logging.getLogger(__name__)


class TaskStorage:
    """Handles persistence of task state to JSON file."""

    def __init__(
        self,
        state_path: str,
        retention_days: int = 7
    ):
        """Initialize the storage manager.

        Args:
            state_path: Path to the JSON state file
            retention_days: Number of days to retain completed tasks
        """
        self.state_path = Path(state_path)
        self.retention_days = retention_days

    def load(self) -> TaskState:
        """Load task state from JSON file.

        Returns:
            The loaded TaskState, or a new empty state if file doesn't exist
        """
        if not self.state_path.exists():
            logger.info(f"State file not found: {self.state_path}, creating new state")
            return TaskState()

        try:
            with open(self.state_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            # Deserialize tasks
            tasks = []
            for task_data in data.get('tasks', []):
                # Parse datetime fields
                for key in ['created_at', 'updated_at', 'completed_at']:
                    if key in task_data and task_data[key]:
                        if isinstance(task_data[key], str):
                            task_data[key] = datetime.fromisoformat(task_data[key])
                        elif isinstance(task_data[key], float):
                            # Handle Unix timestamp
                            task_data[key] = datetime.fromtimestamp(task_data[key])
                tasks.append(Task(**task_data))

            # Get next_task_id from data or calculate from existing tasks
            next_task_id = data.get('next_task_id', 1)
            if next_task_id == 1 and tasks:
                # Calculate next_task_id from existing task IDs
                max_id = 0
                for task in tasks:
                    if task.id and task.id.startswith('Task-'):
                        try:
                            task_num = int(task.id.split('-')[1])
                            max_id = max(max_id, task_num)
                        except (ValueError, IndexError):
                            pass
                next_task_id = max_id + 1

            state = TaskState(tasks=tasks, next_task_id=next_task_id)
            state.rebuild_index()
            logger.info(f"Loaded {len(state.tasks)} tasks from {self.state_path}")
            return state

        except json.JSONDecodeError as e:
            logger.error(f"Failed to decode JSON from {self.state_path}: {e}")
            logger.warning("Starting with empty state")
            return TaskState()
        except Exception as e:
            logger.error(f"Error loading state from {self.state_path}: {e}")
            logger.warning("Starting with empty state")
            return TaskState()

    def save(self, state: TaskState) -> None:
        """Save task state to JSON file.

        Args:
            state: The TaskState to save
        """
        # Create parent directory if needed
        self.state_path.parent.mkdir(parents=True, exist_ok=True)

        # Serialize tasks
        tasks_data = [task.model_dump() for task in state.tasks]

        data = {
            'tasks': tasks_data,
            'id_to_index': state.id_to_index,
            'next_task_id': state.next_task_id,
        }

        # Write atomically using temp file
        temp_path = self.state_path.with_suffix('.tmp')
        try:
            with open(temp_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)

            # Atomic rename
            temp_path.replace(self.state_path)
            logger.debug(f"Saved state to {self.state_path}")

        except Exception as e:
            logger.error(f"Failed to save state to {self.state_path}: {e}")
            if temp_path.exists():
                temp_path.unlink()
            raise

    def cleanup_old_tasks(self, state: TaskState) -> int:
        """Remove completed tasks older than retention period.

        Args:
            state: The TaskState to clean up

        Returns:
            Number of tasks removed
        """
        if self.retention_days <= 0:
            return 0

        cutoff = datetime.now() - timedelta(days=self.retention_days)
        to_remove = []

        for task in state.tasks:
            if task.status in ("Complete", "Fail"):
                if task.completed_at and task.completed_at < cutoff:
                    to_remove.append(task.id)

        for task_id in to_remove:
            state.remove_task(task_id)
            logger.info(f"Removed old task {task_id} (completed before {cutoff})")

        return len(to_remove)

    def get_state_file_info(self) -> dict:
        """Get information about the state file.

        Returns:
            Dictionary with file info
        """
        if not self.state_path.exists():
            return {
                'exists': False,
                'path': str(self.state_path)
            }

        stat = self.state_path.stat()
        return {
            'exists': True,
            'path': str(self.state_path),
            'size_bytes': stat.st_size,
            'modified': datetime.fromtimestamp(stat.st_mtime).isoformat()
        }
