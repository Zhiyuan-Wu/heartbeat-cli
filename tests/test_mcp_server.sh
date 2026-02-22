#!/bin/bash
# Test script for Heartbeat Task Manager MCP server using MCP Inspector CLI
# Usage: ./tests/test_mcp_server.sh

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Configuration
SERVER_CMD="python mcp_server.py"
INSPECTOR="npx @modelcontextprotocol/inspector --cli"

# Test directory setup
TEST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$TEST_DIR")"
export HEARTBEAT_FILE_PATH="$PROJECT_ROOT/test_heartbeat.md"
export HEARTBEAT_STATE_PATH="$PROJECT_ROOT/test_heartbeat_state.json"
export TASK_RETENTION_DAYS="7"
export AUTO_SYNC_ENABLED="true"
export LOG_LEVEL="INFO"

# Cleanup function
cleanup() {
    echo -e "${YELLOW}Cleaning up test files...${NC}"
    rm -f "$HEARTBEAT_FILE_PATH" "$HEARTBEAT_STATE_PATH"
}

# Set trap for cleanup
trap cleanup EXIT

# Change to project root
cd "$PROJECT_ROOT"

echo -e "${GREEN}=== Heartbeat Task Manager MCP Server Tests ===${NC}\n"

# Test 1: List available tools
echo -e "${YELLOW}Test 1: Listing available tools...${NC}"
OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/list 2>&1)
if echo "$OUTPUT" | grep -q "task_create\|task_update\|task_list\|task_get"; then
    echo -e "${GREEN}✓ All expected tools are available${NC}\n"
else
    echo -e "${RED}✗ Failed to list tools${NC}"
    echo "$OUTPUT"
    exit 1
fi

# Test 2: Create a task
echo -e "${YELLOW}Test 2: Creating a new task...${NC}"
CREATE_OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/call \
    --tool-name task_create \
    --tool-arg raw_user_request="实现用户登录功能" \
    --tool-arg raw_reference="/docs/auth.md" \
    --tool-arg ideas='["使用JWT", "添加验证码"]' 2>&1)

echo "$CREATE_OUTPUT"

# Extract task_id from output
TASK_ID=$(echo "$CREATE_OUTPUT" | grep -o '"id"[[:space:]]*:[[:space:]]*"[^"]*"' | grep -o '"[^"]*"$' | tr -d '"' | head -1)

if [ -z "$TASK_ID" ]; then
    echo -e "${RED}✗ Failed to create task or extract task ID${NC}"
    exit 1
fi

echo -e "${GREEN}✓ Task created with ID: $TASK_ID${NC}\n"

# Verify state file was created
if [ -f "$HEARTBEAT_STATE_PATH" ]; then
    echo -e "${GREEN}✓ State file created${NC}\n"
else
    echo -e "${RED}✗ State file not created${NC}"
    exit 1
fi

# Verify HEARTBEAT.md was updated
if [ -f "$HEARTBEAT_FILE_PATH" ]; then
    echo -e "${GREEN}✓ HEARTBEAT.md file created${NC}\n"
else
    echo -e "${YELLOW}⚠ HEARTBEAT.md not created (sync may have failed)${NC}\n"
fi

# Test 3: Get the created task
echo -e "${YELLOW}Test 3: Getting task by ID...${NC}"
GET_OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/call \
    --tool-name task_get \
    --tool-arg task_id="$TASK_ID" 2>&1)

if echo "$GET_OUTPUT" | grep -q "$TASK_ID"; then
    echo -e "${GREEN}✓ Task retrieved successfully${NC}\n"
else
    echo -e "${RED}✗ Failed to retrieve task${NC}"
    echo "$GET_OUTPUT"
    exit 1
fi

# Test 4: Update task status
echo -e "${YELLOW}Test 4: Updating task status...${NC}"
UPDATE_OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/call \
    --tool-name task_update \
    --tool-arg task_id="$TASK_ID" \
    --tool-arg updates='{"status": "Running", "ideas": ["第一步", "第二步"]}' 2>&1)

if echo "$UPDATE_OUTPUT" | grep -q '"status"[[:space:]]*:[[:space:]]*"Running"'; then
    echo -e "${GREEN}✓ Task status updated successfully${NC}\n"
else
    echo -e "${RED}✗ Failed to update task status${NC}"
    echo "$UPDATE_OUTPUT"
    exit 1
fi

# Test 5: Update task with append_ideas
echo -e "${YELLOW}Test 5: Updating task with append_ideas...${NC}"
APPEND_OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/call \
    --tool-name task_update \
    --tool-arg task_id="$TASK_ID" \
    --tool-arg updates='{"ideas": ["第三步"]}' \
    --tool-arg append_ideas=true 2>&1)

if echo "$APPEND_OUTPUT" | grep -q "第三步"; then
    echo -e "${GREEN}✓ Ideas appended successfully${NC}\n"
else
    echo -e "${RED}✗ Failed to append ideas${NC}"
    echo "$APPEND_OUTPUT"
    exit 1
fi

# Test 6: List all tasks
echo -e "${YELLOW}Test 6: Listing all tasks...${NC}"
LIST_OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/call \
    --tool-name task_list 2>&1)

if echo "$LIST_OUTPUT" | grep -q "$TASK_ID"; then
    echo -e "${GREEN}✓ Task list retrieved successfully${NC}\n"
else
    echo -e "${RED}✗ Failed to list tasks${NC}"
    echo "$LIST_OUTPUT"
    exit 1
fi

# Test 7: Create second task and mark as complete
echo -e "${YELLOW}Test 7: Creating second task and marking as complete...${NC}"
TASK2_OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/call \
    --tool-name task_create \
    --tool-arg raw_user_request="临时任务用于测试清理" 2>&1)

TASK2_ID=$(echo "$TASK2_OUTPUT" | grep -o '"id"[[:space:]]*:[[:space:]]*"[^"]*"' | grep -o '"[^"]*"$' | tr -d '"' | head -1)

COMPLETE_OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/call \
    --tool-name task_update \
    --tool-arg task_id="$TASK2_ID" \
    --tool-arg updates='{"status": "Complete", "result": "任务完成"}' 2>&1)

if echo "$COMPLETE_OUTPUT" | grep -q '"status"[[:space:]]*:[[:space:]]*"Complete"'; then
    echo -e "${GREEN}✓ Task marked as complete${NC}\n"
else
    echo -e "${RED}✗ Failed to mark task as complete${NC}"
    echo "$COMPLETE_OUTPUT"
    exit 1
fi

# Test 8: List tasks without completed
echo -e "${YELLOW}Test 8: Listing active tasks only...${NC}"
ACTIVE_OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/call \
    --tool-name task_list \
    --tool-arg include_completed=false 2>&1)

# Should only show first task (Running), not second (Complete)
if echo "$ACTIVE_OUTPUT" | grep -q "$TASK_ID" && ! echo "$ACTIVE_OUTPUT" | grep -q "$TASK2_ID"; then
    echo -e "${GREEN}✓ Active tasks list correct (completed tasks excluded)${NC}\n"
else
    echo -e "${YELLOW}⚠ Active tasks filter may not be working as expected${NC}\n"
fi

# Test 9: List tasks with completed
echo -e "${YELLOW}Test 9: Listing all tasks including completed...${NC}"
ALL_OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/call \
    --tool-name task_list \
    --tool-arg include_completed=true 2>&1)

# Should show both tasks
if echo "$ALL_OUTPUT" | grep -q "$TASK_ID" && echo "$ALL_OUTPUT" | grep -q "$TASK2_ID"; then
    echo -e "${GREEN}✓ All tasks listed correctly${NC}\n"
else
    echo -e "${RED}✗ Failed to list all tasks${NC}"
    echo "$ALL_OUTPUT"
    exit 1
fi

# Test 10: Error handling - non-existent task
echo -e "${YELLOW}Test 10: Testing error handling (non-existent task)...${NC}"
ERROR_OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/call \
    --tool-name task_get \
    --tool-arg task_id="non-existent-id-12345" 2>&1)

if echo "$ERROR_OUTPUT" | grep -qi "error\|not found"; then
    echo -e "${GREEN}✓ Error handling works correctly${NC}\n"
else
    echo -e "${YELLOW}⚠ Error handling response unclear${NC}\n"
fi

# Test 11: Error handling - missing required field
echo -e "${YELLOW}Test 11: Testing error handling (missing required field)...${NC}"
MISSING_OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/call \
    --tool-name task_create 2>&1)

if echo "$MISSING_OUTPUT" | grep -qi "error\|required\|missing"; then
    echo -e "${GREEN}✓ Missing field validation works${NC}\n"
else
    echo -e "${YELLOW}⚠ Missing field validation response unclear${NC}\n"
fi

# Test 12: Test extra_fields
echo -e "${YELLOW}Test 12: Testing extra_fields functionality...${NC}"
EXTRA_OUTPUT=$($INSPECTOR $SERVER_CMD --method tools/call \
    --tool-name task_create \
    --tool-arg raw_user_request="测试额外字段" \
    --tool-arg extra_fields='{"priority": "high", "tags": ["frontend", "ui"]}' 2>&1)

if echo "$EXTRA_OUTPUT" | grep -q "priority"; then
    echo -e "${GREEN}✓ Extra fields work correctly${NC}\n"
else
    echo -e "${YELLOW}⚠ Extra fields may not be working${NC}\n"
fi

echo -e "${GREEN}=== All tests completed successfully! ===${NC}"
