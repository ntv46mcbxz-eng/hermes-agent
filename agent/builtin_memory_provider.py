"""Built-in memory provider adapter.

The built-in memory surface is handled directly by ``run_agent.py``.  This
provider gives the MemoryManager a stable no-op builtin participant for tests
and plugin orchestration paths that expect one.
"""

from __future__ import annotations

import json

from agent.memory_provider import MemoryProvider


class BuiltinMemoryProvider(MemoryProvider):
    @property
    def name(self) -> str:
        return "builtin"

    def is_available(self) -> bool:
        return True

    def initialize(self, session_id: str, **kwargs) -> None:
        return None

    def system_prompt_block(self) -> str:
        return ""

    def prefetch(self, query: str, *, session_id: str = "") -> str:
        return ""

    def sync_turn(self, user_content, assistant_content, *, session_id=""):
        return None

    def get_tool_schemas(self):
        return []

    def handle_tool_call(self, tool_name, args, **kwargs):
        return json.dumps({"error": f"Unknown built-in memory tool: {tool_name}"})

    def shutdown(self):
        return None
