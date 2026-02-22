---
name: heartbeat-cli
description: Command-line interface for Heartbeat Task Manager - Create, update, and track tasks
metadata:
  {
    "openclaw": { "emoji": "📋"},
  }
---
# Heartbeat Task Manager CLI

Use the **Heartbeat Task Manager CLI** to manage tasks directly from the command line. This tool is the trust source for all TODO operations.

---

## Quick Reference

```bash
# Create a task
python3 skills/heartbeat-cli/cli.py task_create "Raw task description"

# List active tasks
python3 skills/heartbeat-cli/cli.py task_list

# Get specific task (full details)
python3 skills/heartbeat-cli/cli.py task_get Task-1

# Update task status
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{"status": "Running"}'

# Add progress note (auto-appends to ideas)
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{"ideas": "Progress update"}'

# Complete a task
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{"status": "Complete", "result": "Done!"}'
```

---

## Command Reference

### task_create

Create a new task with auto-generated ID. When creating a task, record the complete original user request and optionally include: ideas, raw_reference (path to reference docs), claude_session_id (if delegating to Claude), and extra_fields (any additional metadata).

**Basic Usage:**
```bash
python3 skills/heartbeat-cli/cli.py task_create "Implement user authentication"
```

**Complete Example:**
```bash
python3 skills/heartbeat-cli/cli.py task_create "Refactor database layer" \
  --raw-reference "/docs/db_refactor_plan.md" \
  --ideas '["Do this after Task-XX", "Analyze current schema", "Design new abstraction"]' \
  --extra-fields '{"priority": "high", "estimated_hours": 8}'
```

### task_list

List tasks with simplified summary output and automated health checks.

```bash
# List active tasks (default) - includes Pending, Running, and recently completed tasks (within 4 hours)
python3 skills/heartbeat-cli/cli.py task_list

# List all tasks including completed
python3 skills/heartbeat-cli/cli.py task_list --include-completed
```

### task_get

Get detailed information about a specific task.

```bash
python3 skills/heartbeat-cli/cli.py task_get Task-1
```

### task_update

Update one or more fields of an existing task. **Ideas are auto-appended** - new ideas are added to existing ones rather than replacing them.

```bash
# Update status
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{"status": "Running"}'

# Add progress note (auto-appended for ideas field)
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{"ideas": "Database schema designed"}'

# Complete task
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{
  "status": "Complete",
  "result": "Authentication implemented with JWT",
  "result_file": "/reports/auth_implementation.md"
}'

# Mark as failed
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{
  "status": "Fail",
  "result": "Dependency conflict: library X incompatible with version Y"
}'
```

**Note:** When setting status to `Complete` or `Fail`, the `completed_at` timestamp is automatically set.

---

## Task Object Structure

```typescript
{
  "id": "Task-1",                   // Auto-generated, read-only
  "status": "Pending",              // Pending | Running | Complete | Fail
  "raw_user_request": "...",        // Original task description (required)
  "raw_reference": "/path/to/ref",  // Reference document path (optional)
  "ideas": ["idea1", "idea2"],      // Progress notes (auto-appended on update)
  "result": "Completion summary",   // Final result description
  "result_file": "/path/to/report", // Path to detailed report
  "created_at": "2024-01-15T...",   // Creation timestamp (auto-set)
  "updated_at": "2024-01-15T...",   // Last update timestamp (auto-set)
  "completed_at": "2024-01-16T...", // Completion timestamp (auto-set on Complete/Fail)
  "claude_session_id": "...",       // Associated Claude session (optional)
  "extra_fields": {                 // Custom metadata
    "priority": "high",
    "estimated_hours": 8,
    "assignee": "john"
  }
}
```

---

## Workflow Example: Basic Task Lifecycle

```bash
# 1. Create a task with initial plan
python3 skills/heartbeat-cli/cli.py task_create "Write unit tests for user module" \
  --ideas '["Test login function", "Test registration", "Test password reset"]'

# 2. Start working on it
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{"status": "Running"}'

# 3. Add progress notes (auto-appended)
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{"ideas": "Login tests completed - 5 cases passing"}'
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{"ideas": "Registration tests completed"}'

# 4. Complete the task
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{
  "status": "Complete",
  "result": "All 15 test cases implemented and passing",
  "result_file": "/reports/user_module_tests.md"
}'
```

---

## Best Practices

### Task Description Guidelines

**DO:**
- Be specific and clear
- Include acceptance criteria
- Reference documentation when available
- Keep under 2000 characters

**DON'T:**
- Include implementation details (save for `ideas` field)
- Make tasks too large (break into sub-tasks)
- Use vague descriptions like "fix stuff"

**Good Example:**
```bash
python3 skills/heartbeat-cli/cli.py task_create "Implement user password reset flow with email verification, including rate limiting and security best practices per /docs/security_requirements.md"
```

**Bad Example:**
```bash
python3 skills/heartbeat-cli/cli.py task_create "Fix auth"
```

### Progress Tracking

Use the `ideas` field for progress notes - they auto-append on update:

```bash
# Start with plan
python3 skills/heartbeat-cli/cli.py task_create "Refactor API" --ideas '["Analyze endpoints", "Update models"]'

# Update as you progress (each update auto-appends)
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{"ideas": "Endpoints analyzed - found 15 to refactor"}'
python3 skills/heartbeat-cli/cli.py task_update Task-1 '{"ideas": "Models updated - removed duplicates"}'
```
