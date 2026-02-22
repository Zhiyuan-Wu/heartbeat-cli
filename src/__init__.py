"""Heartbeat Task Manager MCP Server.

A Model Context Protocol server for managing AI Agent task lists
with automatic synchronization to HEARTBEAT.md files.
"""

__version__ = "0.1.0"

from .models import Task, TaskState, generate_task_id
from .storage import TaskStorage
from .heartbeat_sync import HeartbeatSync

__all__ = [
    "Task",
    "TaskState",
    "generate_task_id",
    "TaskStorage",
    "HeartbeatSync",
]
