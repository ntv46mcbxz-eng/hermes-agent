"""Thread Hub service.

Centralized thread management, message appending, event distribution,
and channel binding resolution.
"""

import logging
import asyncio
import inspect
import threading
from typing import Any, Callable, ClassVar, Dict, List, Optional
from .thread_store import ThreadStore

logger = logging.getLogger(__name__)

ThreadEventDispatcher = Callable[[Dict[str, Any], Dict[str, Any]], Any]


class ThreadHub:
    """Unified thread hub service."""

    _dispatchers: ClassVar[dict[str, list[ThreadEventDispatcher]]] = {}
    _dispatchers_lock: ClassVar[threading.Lock] = threading.Lock()
    
    def __init__(self, store: Optional[ThreadStore] = None):
        self.store = store or ThreadStore()

    @classmethod
    def register_dispatcher(cls, channel: str, dispatcher: ThreadEventDispatcher) -> None:
        """Register an in-process event dispatcher for a channel.

        The gateway creates multiple ThreadHub instances (API server, task
        registry, platform adapters).  Dispatchers are therefore class-level so
        events appended by any hub instance can reach the live platform adapter.
        """
        normalized = str(channel or "").strip().lower()
        if not normalized:
            raise ValueError("channel is required")
        with cls._dispatchers_lock:
            existing = cls._dispatchers.setdefault(normalized, [])
            if dispatcher not in existing:
                existing.append(dispatcher)

    @classmethod
    def unregister_dispatcher(cls, channel: str, dispatcher: ThreadEventDispatcher) -> None:
        normalized = str(channel or "").strip().lower()
        with cls._dispatchers_lock:
            dispatchers = cls._dispatchers.get(normalized)
            if not dispatchers:
                return
            cls._dispatchers[normalized] = [item for item in dispatchers if item is not dispatcher]
            if not cls._dispatchers[normalized]:
                cls._dispatchers.pop(normalized, None)

    @classmethod
    def _get_dispatchers(cls, channel: str) -> list[ThreadEventDispatcher]:
        normalized = str(channel or "").strip().lower()
        with cls._dispatchers_lock:
            return list(cls._dispatchers.get(normalized, []))
    
    def create_thread(self, title: str, **kwargs) -> Dict[str, Any]:
        """Create a new thread."""
        return self.store.create_thread(title, **kwargs)
    
    def append_message(self, thread_id: str, channel: str, role: str,
                      author_ref: str, content: str) -> Dict[str, Any]:
        """Append a message to a thread."""
        # Verify thread exists
        thread = self.store.get_thread(thread_id)
        if not thread:
            raise ValueError(f"Thread {thread_id} not found")
        return self.store.append_message(thread_id, channel, role, author_ref, content)
    
    def append_event(self, thread_id: str, event_type: str, payload: Dict[str, Any],
                    task_id: Optional[str] = None, run_id: Optional[str] = None) -> Dict[str, Any]:
        """Append an event to a thread."""
        # Verify thread exists
        thread = self.store.get_thread(thread_id)
        if not thread:
            raise ValueError(f"Thread {thread_id} not found")
        event = self.store.append_event(thread_id, event_type, payload, task_id, run_id)
        # Fanout event to bound channels
        self.fanout_event(thread_id, event)
        return event
    
    def bind_channel(self, thread_id: str, channel: str,
                    external_chat_id: str, external_user_id: str) -> Dict[str, Any]:
        """Bind a channel to a thread."""
        # Verify thread exists
        thread = self.store.get_thread(thread_id)
        if not thread:
            raise ValueError(f"Thread {thread_id} not found")
        return self.store.bind_channel(thread_id, channel, external_chat_id, external_user_id)
    
    def resolve_active_thread_for_channel(self, channel: str, external_chat_id: str,
                                         external_user_id: str) -> Optional[str]:
        """Resolve active thread ID for a channel reference."""
        return self.store.resolve_thread_for_channel(channel, external_chat_id, external_user_id)
    
    def load_thread_timeline(self, thread_id: str, limit: int = 100) -> Dict[str, Any]:
        """Load thread timeline with messages and events."""
        thread = self.store.get_thread(thread_id)
        if not thread:
            raise ValueError(f"Thread {thread_id} not found")
        
        messages = self.store.get_thread_messages(thread_id, limit)
        events = self.store.get_thread_events(thread_id, limit)
        
        return {
            "thread": thread,
            "messages": messages,
            "events": events,
            "total_messages": len(messages),
            "total_events": len(events)
        }
    
    def load_task_snapshot_for_thread(self, thread_id: str, task_id: str) -> Optional[Dict[str, Any]]:
        """Load task snapshot for a thread."""
        return self.store.get_task_snapshot(thread_id, task_id)
    
    def fanout_event(self, thread_id: str, event: Dict[str, Any]):
        """Fanout event to bound channels with idempotent delivery tracking."""
        bindings = self.store.get_channel_bindings(thread_id)
        logger.info(
            "Fanout event %s to %d bound channels for thread %s",
            event.get("event_type"), len(bindings), thread_id
        )
        for binding in bindings:
            if binding.get("state") != "active":
                continue
            event_id = event.get("event_id")
            binding_id = binding.get("binding_id")
            if not event_id or not binding_id:
                continue
            dispatchers = self._get_dispatchers(binding.get("channel", ""))
            if not dispatchers:
                logger.debug(
                    "No dispatcher for thread event %s channel=%s thread=%s",
                    event.get("event_type"), binding.get("channel"), thread_id,
                )
                continue
            for dispatcher in dispatchers:
                if not self.store.claim_event_delivery(int(event_id), int(binding_id)):
                    continue
                self._deliver_event(dispatcher, binding, event)

    def _deliver_event(
        self,
        dispatcher: ThreadEventDispatcher,
        binding: Dict[str, Any],
        event: Dict[str, Any],
    ) -> None:
        event_id = int(event["event_id"])
        binding_id = int(binding["binding_id"])

        async def _run_async() -> None:
            try:
                result = dispatcher(binding, event)
                if inspect.isawaitable(result):
                    result = await result
                success = bool(result is None or result is True or getattr(result, "success", False))
                error = "" if success else str(getattr(result, "error", "") or result or "delivery failed")
                self.store.mark_event_delivery(event_id, binding_id, success=success, error=error)
            except Exception as exc:
                logger.warning(
                    "Thread event delivery failed event=%s binding=%s: %s",
                    event_id, binding_id, exc,
                    exc_info=True,
                )
                self.store.mark_event_delivery(event_id, binding_id, success=False, error=str(exc))

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            asyncio.run(_run_async())
        else:
            loop.create_task(_run_async())
