#!/usr/bin/env bash
set -e

MCP_PID=""

cleanup() {
  if [ -n "$MCP_PID" ] && kill -0 "$MCP_PID" 2>/dev/null; then
    kill "$MCP_PID" 2>/dev/null || true
    wait "$MCP_PID" 2>/dev/null || true
  fi
}

trap cleanup EXIT INT TERM

echo "Starting MCP server on 127.0.0.1:8000..."
uvicorn mcp_server:app --host 127.0.0.1 --port 8000 &
MCP_PID=$!

sleep 2
if ! kill -0 "$MCP_PID" 2>/dev/null; then
  echo "ERROR: MCP server failed to start."
  exit 1
fi

echo "Starting Flask web app on 0.0.0.0:${PORT:-5000}..."
gunicorn app:app --bind "0.0.0.0:${PORT:-5000}" &
GUNICORN_PID=$!

wait "$GUNICORN_PID"
