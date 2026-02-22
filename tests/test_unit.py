"""Unit tests for Heartbeat Task Manager MCP server."""

import pytest
import tempfile
import json
from pathlib import Path
from datetime import datetime, timedelta

from src.models import Task, TaskState, generate_task_id, RESERVED_FIELDS
from src.storage import TaskStorage
from src.heartbeat_sync import HeartbeatSync


class TestTaskIdGeneration:
    """Tests for Task ID generation."""

    def test_id_format(self):
        """Test that generated IDs follow the format 'Task-N'."""
        for i in range(1, 101):
            task_id = generate_task_id(i)
            assert task_id == f"Task-{i}"
            assert '-' in task_id
            parts = task_id.split('-')
            assert len(parts) == 2
            assert parts[0] == "Task"
            assert parts[1].isdigit()

    def test_id_uniqueness(self):
        """Test that IDs are unique."""
        ids = set()
        for i in range(1, 1001):
            task_id = generate_task_id(i)
            ids.add(task_id)
        # All IDs should be unique
        assert len(ids) == 1000


class TestTaskModel:
    """Tests for the Task model."""

    def test_task_creation_minimal(self):
        """Test creating a task with minimal fields."""
        task = Task(raw_user_request="Test task")
        # ID is now assigned when added to TaskState
        assert task.status == "Pending"
        assert task.raw_user_request == "Test task"
        assert task.ideas == []
        assert task.created_at
        assert task.updated_at
        assert task.completed_at is None

    def test_task_creation_full(self):
        """Test creating a task with all fields."""
        now = datetime.now()
        task = Task(
            id="test-task",
            status="Running",
            raw_user_request="Full task",
            raw_reference="/docs/ref.md",
            ideas=["idea1", "idea2"],
            result="Done",
            result_file="/result.txt",
            created_at=now,
            updated_at=now,
            claude_session_id="session-123"
        )
        assert task.id == "test-task"
        assert task.status == "Running"
        assert len(task.ideas) == 2

    def test_ideas_normalization(self):
        """Test that ideas are normalized to a list."""
        # String becomes list
        task1 = Task(raw_user_request="Test", ideas="single idea")
        assert task1.ideas == ["single idea"]

        # List stays as list
        task2 = Task(raw_user_request="Test", ideas=["idea1", "idea2"])
        assert task2.ideas == ["idea1", "idea2"]

        # None becomes empty list
        task3 = Task(raw_user_request="Test", ideas=None)
        assert task3.ideas == []

    def test_task_serialization(self):
        """Test that tasks serialize correctly to JSON."""
        task = Task(
            raw_user_request="Test task",
            ideas=["idea1"],
            extra_fields={"priority": "high"}
        )
        data = task.model_dump()

        assert "id" in data
        assert data["status"] == "Pending"
        assert isinstance(data["created_at"], str)  # Should be ISO format
        assert data["extra_fields"]["priority"] == "high"


class TestTaskState:
    """Tests for the TaskState model."""

    def test_empty_state(self):
        """Test creating an empty state."""
        state = TaskState()
        assert state.tasks == []
        assert state.id_to_index == {}

    def test_add_task(self):
        """Test adding a task to state."""
        state = TaskState()
        task = Task(raw_user_request="Test task")
        state.add_task(task)

        assert len(state.tasks) == 1
        assert task.id in state.id_to_index
        assert state.get_task(task.id) == task

    def test_get_task(self):
        """Test retrieving a task by ID."""
        state = TaskState()
        task = Task(raw_user_request="Test task")
        state.add_task(task)

        retrieved = state.get_task(task.id)
        assert retrieved == task

        not_found = state.get_task("non-existent")
        assert not_found is None

    def test_update_task(self):
        """Test updating a task."""
        state = TaskState()
        task = Task(raw_user_request="Test task")
        state.add_task(task)

        state.update_task(task.id, status="Running", ideas=["new idea"])

        updated = state.get_task(task.id)
        assert updated.status == "Running"
        assert updated.ideas == ["new idea"]

    def test_remove_task(self):
        """Test removing a task."""
        state = TaskState()
        task = Task(raw_user_request="Test task")
        state.add_task(task)

        assert len(state.tasks) == 1

        removed = state.remove_task(task.id)
        assert removed is True
        assert len(state.tasks) == 0
        assert task.id not in state.id_to_index

        not_removed = state.remove_task("non-existent")
        assert not_removed is False

    def test_get_active_tasks(self):
        """Test filtering active tasks."""
        state = TaskState()

        pending = Task(raw_user_request="Pending task", status="Pending")
        running = Task(raw_user_request="Running task", status="Running")
        complete = Task(raw_user_request="Complete task", status="Complete")
        fail = Task(raw_user_request="Failed task", status="Fail")

        for task in [pending, running, complete, fail]:
            state.add_task(task)

        active = state.get_active_tasks(include_completed=False)
        assert len(active) == 2
        assert pending in active
        assert running in active

        all_tasks = state.get_active_tasks(include_completed=True)
        assert len(all_tasks) == 4

    def test_rebuild_index(self):
        """Test rebuilding the ID index."""
        state = TaskState()
        task1 = Task(raw_user_request="Task 1")
        task2 = Task(raw_user_request="Task 2")

        # Manually assign IDs for this test
        task1.id = "Task-1"
        task2.id = "Task-2"

        state.tasks = [task1, task2]
        state.rebuild_index()

        assert state.id_to_index[task1.id] == 0
        assert state.id_to_index[task2.id] == 1


class TestTaskStorage:
    """Tests for the TaskStorage class."""

    @pytest.fixture
    def temp_storage_file(self):
        """Create a temporary file for storage testing."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            temp_path = f.name
        yield temp_path
        # Cleanup
        Path(temp_path).unlink(missing_ok=True)

    def test_save_and_load(self, temp_storage_file):
        """Test saving and loading task state."""
        storage = TaskStorage(temp_storage_file, retention_days=7)

        # Create and save state
        state = TaskState()
        task = Task(raw_user_request="Test task")
        state.add_task(task)
        storage.save(state)

        # Load and verify
        loaded_state = storage.load()
        assert len(loaded_state.tasks) == 1
        assert loaded_state.tasks[0].raw_user_request == "Test task"

    def test_load_nonexistent_file(self, temp_storage_file):
        """Test loading from a non-existent file."""
        Path(temp_storage_file).unlink(missing_ok=True)
        storage = TaskStorage(temp_storage_file)
        state = storage.load()
        assert state.tasks == []

    def test_cleanup_old_tasks(self, temp_storage_file):
        """Test that old completed tasks are cleaned up."""
        storage = TaskStorage(temp_storage_file, retention_days=7)

        state = TaskState()

        # Recent task (should be kept)
        recent_task = Task(
            raw_user_request="Recent task",
            status="Complete",
            completed_at=datetime.now() - timedelta(days=3)
        )

        # Old task (should be removed)
        old_task = Task(
            raw_user_request="Old task",
            status="Complete",
            completed_at=datetime.now() - timedelta(days=10)
        )

        # Active task (should be kept even though old)
        active_task = Task(
            raw_user_request="Active task",
            status="Running",
            created_at=datetime.now() - timedelta(days=20)
        )

        state.add_task(recent_task)
        state.add_task(old_task)
        state.add_task(active_task)

        removed = storage.cleanup_old_tasks(state)

        assert removed == 1
        assert len(state.tasks) == 2
        assert recent_task in state.tasks
        assert active_task in state.tasks
        assert old_task not in state.tasks

    def test_cleanup_disabled(self, temp_storage_file):
        """Test that cleanup can be disabled."""
        storage = TaskStorage(temp_storage_file, retention_days=0)

        state = TaskState()
        old_task = Task(
            raw_user_request="Old task",
            status="Complete",
            completed_at=datetime.now() - timedelta(days=100)
        )
        state.add_task(old_task)

        removed = storage.cleanup_old_tasks(state)
        assert removed == 0
        assert old_task in state.tasks


class TestHeartbeatSync:
    """Tests for the HeartbeatSync class."""

    @pytest.fixture
    def temp_heartbeat_file(self):
        """Create a temporary HEARTBEAT.md file."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False) as f:
            temp_path = f.name
        yield temp_path
        Path(temp_path).unlink(missing_ok=True)

    def test_sync_creates_file(self, temp_heartbeat_file):
        """Test that sync creates a new HEARTBEAT.md if it doesn't exist."""
        sync = HeartbeatSync(temp_heartbeat_file)
        state = TaskState()

        task = Task(raw_user_request="Test task")
        state.add_task(task)

        result = sync.sync(state)

        assert result is True
        assert Path(temp_heartbeat_file).exists()

        content = Path(temp_heartbeat_file).read_text()
        assert "## TODO" in content
        assert task.id in content

    def test_sync_updates_todo_section(self, temp_heartbeat_file):
        """Test that sync updates only the TODO section."""
        # Create initial file with Routine section
        Path(temp_heartbeat_file).write_text("""# HEARTBEAT

## Routine

- Daily standup at 9am
- Review PRs

## TODO

- Old task

## Notes

Some notes here
""")

        sync = HeartbeatSync(temp_heartbeat_file)
        state = TaskState()
        task = Task(raw_user_request="New task")
        state.add_task(task)

        sync.sync(state)

        content = Path(temp_heartbeat_file).read_text()

        # Routine should be preserved
        assert "Daily standup at 9am" in content

        # Notes should be preserved
        assert "Some notes here" in content

        # TODO should be updated
        assert "New task" in content
        assert "Old task" not in content or "- Old task" not in content.split("## TODO")[1].split("##")[0]

    def test_sync_with_no_active_tasks(self, temp_heartbeat_file):
        """Test sync when there are no active tasks."""
        sync = HeartbeatSync(temp_heartbeat_file)
        state = TaskState()

        sync.sync(state)

        content = Path(temp_heartbeat_file).read_text()
        assert "No active tasks" in content


class TestReservedFields:
    """Tests for reserved field validation."""

    def test_reserved_fields_set(self):
        """Test that all expected fields are reserved."""
        expected = {
            "id", "status", "raw_user_request", "raw_reference", "ideas",
            "result", "result_file", "created_at", "updated_at", "completed_at",
            "claude_session_id", "extra_fields", "next_task_id"
        }
        assert RESERVED_FIELDS == expected


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
