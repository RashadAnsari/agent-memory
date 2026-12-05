"""Minimal stdio MCP client used to drive each memory server through its real MCP interface."""

import json
import re
import os
import subprocess
import threading
import time


class McpClient:
    def __init__(self, cmd: list[str], env: dict | None = None, cwd: str | None = None, stderr_path: str | None = None):
        self._err = open(stderr_path or os.devnull, "a")
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._err,
            text=True,
            env={**os.environ, **(env or {})},
            cwd=cwd,
            bufsize=1,
        )
        self._id = 0
        self._lock = threading.Lock()
        started = time.monotonic()
        self.request(
            "initialize",
            {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "bench", "version": "1"}},
            timeout=600,
        )
        self.startup_seconds = time.monotonic() - started
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _send(self, msg: dict) -> None:
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict, timeout: float = 300) -> dict:
        with self._lock:
            self._id += 1
            rid = self._id
            self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                line = self.proc.stdout.readline()
                if not line:
                    raise RuntimeError(f"server exited during {method}")
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if msg.get("id") == rid:
                    if "error" in msg:
                        return {"error": msg["error"]}
                    return msg["result"]
            raise TimeoutError(method)

    def call(self, tool: str, args: dict, timeout: float = 300) -> tuple[dict, float]:
        """Call a tool. gbrain answers a write that outlives its 5 s window with code "unavailable" and the
        request_id to resend it with; this follows that advice, as an agent would, and counts the resends."""
        started = time.monotonic()
        result = self.request("tools/call", {"name": tool, "arguments": args}, timeout=timeout)
        resends = 0
        while resends < 12:
            m = re.search(r'awaiting completion.*?request_id ([0-9a-f-]{36})', self.text(result), re.S)
            if not m:
                break
            resends += 1
            time.sleep(10)
            result = self.request("tools/call", {"name": tool, "arguments": {**args, "request_id": m.group(1)}},
                                  timeout=timeout)
        if resends:
            result["_resends"] = resends
        return result, time.monotonic() - started

    @staticmethod
    def text(result: dict) -> str:
        if "error" in result:
            return json.dumps(result["error"])
        if result.get("structuredContent") is not None:
            return json.dumps(result["structuredContent"])
        return "\n".join(c.get("text", "") for c in result.get("content", []))

    def close(self) -> None:
        try:
            self.proc.stdin.close()
            self.proc.terminate()
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()
        self._err.close()
