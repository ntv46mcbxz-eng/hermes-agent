"""Tests for unified thread hub infrastructure.

These tests should fail initially (Phase 1, Task 1) and pass after implementation.
"""

import pytest
from pathlib import Path
import sqlite3
from unittest.mock import Mock

from gateway.thread_store import ThreadStore
from gateway.thread_hub import ThreadHub


class TestThreadStore:
    """Thread storage tests."""
    
    def test_init_creates_database(self, tmp_path: Path):
        """Test that ThreadStore creates database file."""
        db_path = tmp_path / "threads.db"
        store = ThreadStore(db_path)
        # Should create database file
        assert db_path.exists()
        # Should have necessary tables
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = {row[0] for row in cursor.fetchall()}
        expected_tables = {"threads", "messages", "events", "channel_bindings", "task_snapshots"}
        assert expected_tables.issubset(tables)
        conn.close()
    
    def test_create_thread_returns_thread_id(self, tmp_path: Path):
        """Test creating a thread returns thread with ID."""
        store = ThreadStore(tmp_path / "threads.db")
        thread = store.create_thread(title="Test Thread", status="active")
        assert "thread_id" in thread
        assert thread["title"] == "Test Thread"
        assert thread["status"] == "active"
        assert "created_at" in thread
        assert "updated_at" in thread
    
    def test_get_thread_retrieves_created(self, tmp_path: Path):
        """Test retrieving a created thread."""
        store = ThreadStore(tmp_path / "threads.db")
        created = store.create_thread(title="Retrieve Test")
        retrieved = store.get_thread(created["thread_id"])
        assert retrieved == created
    
    def test_append_message_creates_message(self, tmp_path: Path):
        """Test appending a message to a thread."""
        store = ThreadStore(tmp_path / "threads.db")
        thread = store.create_thread(title="Message Test")
        message = store.append_message(
            thread_id=thread["thread_id"],
            channel="browser",
            role="user",
            author_ref="user_123",
            content="Hello world"
        )
        assert "message_id" in message
        assert message["thread_id"] == thread["thread_id"]
        assert message["content"] == "Hello world"
        assert message["role"] == "user"
        assert message["channel"] == "browser"
    
    def test_get_thread_messages_returns_in_order(self, tmp_path: Path):
        """Test retrieving messages in chronological order."""
        store = ThreadStore(tmp_path / "threads.db")
        thread = store.create_thread(title="Order Test")
        
        # Append multiple messages
        msg1 = store.append_message(thread["thread_id"], "browser", "user", "u1", "First")
        msg2 = store.append_message(thread["thread_id"], "weixin", "assistant", "a1", "Second")
        
        messages = store.get_thread_messages(thread["thread_id"])
        assert len(messages) == 2
        # Should be in chronological order (by created_at)
        assert messages[0]["message_id"] == msg1["message_id"]
        assert messages[1]["message_id"] == msg2["message_id"]
    
    def test_bind_channel_creates_binding(self, tmp_path: Path):
        """Test binding a channel to a thread."""
        store = ThreadStore(tmp_path / "threads.db")
        thread = store.create_thread(title="Binding Test")
        
        binding = store.bind_channel(
            thread_id=thread["thread_id"],
            channel="weixin",
            external_chat_id="wx_chat_123",
            external_user_id="wx_user_456"
        )
        assert "binding_id" in binding
        assert binding["thread_id"] == thread["thread_id"]
        assert binding["channel"] == "weixin"
        assert binding["external_chat_id"] == "wx_chat_123"
        assert binding["external_user_id"] == "wx_user_456"
    
    def test_resolve_thread_for_channel(self, tmp_path: Path):
        """Test resolving thread ID for channel reference."""
        store = ThreadStore(tmp_path / "threads.db")
        thread = store.create_thread(title="Resolution Test")
        
        store.bind_channel(
            thread_id=thread["thread_id"],
            channel="weixin",
            external_chat_id="wx_chat_123",
            external_user_id="wx_user_456"
        )
        
        resolved_id = store.resolve_thread_for_channel(
            channel="weixin",
            external_chat_id="wx_chat_123",
            external_user_id="wx_user_456"
        )
        assert resolved_id == thread["thread_id"]

    def test_resolve_thread_for_channel_falls_back_to_chat_binding(self, tmp_path: Path):
        """A chat-level binding should work even when a concrete user ID arrives later."""
        store = ThreadStore(tmp_path / "threads.db")
        thread = store.create_thread(title="Chat Fallback")
        store.bind_channel(
            thread_id=thread["thread_id"],
            channel="weixin",
            external_chat_id="wx_chat_123",
            external_user_id="",
        )

        resolved_id = store.resolve_thread_for_channel(
            channel="weixin",
            external_chat_id="wx_chat_123",
            external_user_id="wx_user_999",
        )

        assert resolved_id == thread["thread_id"]
    
    def test_append_event_creates_event(self, tmp_path: Path):
        """Test appending an event to a thread."""
        store = ThreadStore(tmp_path / "threads.db")
        thread = store.create_thread(title="Event Test")
        
        event = store.append_event(
            thread_id=thread["thread_id"],
            event_type="task.started",
            payload={"task_id": "task_123", "run_id": "run_456"},
            task_id="task_123",
            run_id="run_456"
        )
        assert "event_id" in event
        assert event["thread_id"] == thread["thread_id"]
        assert event["event_type"] == "task.started"
        assert event["payload"]["task_id"] == "task_123"
    
    def test_update_and_get_task_snapshot(self, tmp_path: Path):
        """Test updating and retrieving task snapshot."""
        store = ThreadStore(tmp_path / "threads.db")
        thread = store.create_thread(title="Snapshot Test")
        
        snapshot = {
            "task_id": "task_123",
            "status": "running",
            "control_state": "idle",
            "latest_instruction": "Do something"
        }
        
        store.update_task_snapshot(
            thread_id=thread["thread_id"],
            task_id="task_123",
            snapshot=snapshot
        )
        
        retrieved = store.get_task_snapshot(thread["thread_id"], "task_123")
        assert retrieved == snapshot


class TestThreadHub:
    """Thread hub service tests."""
    
    @pytest.fixture
    def hub(self, tmp_path: Path):
        """Create a ThreadHub with temporary database."""
        db_path = tmp_path / "threads.db"
        store = ThreadStore(db_path)
        return ThreadHub(store)
    
    def test_create_thread_via_hub(self, hub):
        """Test creating thread through hub."""
        thread = hub.create_thread(title="Hub Test")
        assert "thread_id" in thread
        assert thread["title"] == "Hub Test"
        
        # Should be retrievable via store
        retrieved = hub.store.get_thread(thread["thread_id"])
        assert retrieved == thread
    
    def test_append_message_via_hub(self, hub):
        """Test appending message through hub."""
        thread = hub.create_thread(title="Hub Message Test")
        message = hub.append_message(
            thread_id=thread["thread_id"],
            channel="browser",
            role="user",
            author_ref="user_123",
            content="Hello from hub"
        )
        assert "message_id" in message
        
        # Should be in thread messages
        messages = hub.store.get_thread_messages(thread["thread_id"])
        assert len(messages) == 1
        assert messages[0]["content"] == "Hello from hub"
    
    def test_bind_channel_via_hub(self, hub):
        """Test binding channel through hub."""
        thread = hub.create_thread(title="Hub Binding Test")
        binding = hub.bind_channel(
            thread_id=thread["thread_id"],
            channel="weixin",
            external_chat_id="wx_chat_123",
            external_user_id="wx_user_456"
        )
        assert "binding_id" in binding
        
        # Should be resolvable
        resolved = hub.resolve_active_thread_for_channel(
            channel="weixin",
            external_chat_id="wx_chat_123",
            external_user_id="wx_user_456"
        )
        assert resolved == thread["thread_id"]
    
    def test_append_event_and_fanout(self, hub):
        """Test appending event and fanout (mocked)."""
        thread = hub.create_thread(title="Event Fanout Test")
        
        # Mock fanout method
        hub.fanout_event = Mock()
        
        event = hub.append_event(
            thread_id=thread["thread_id"],
            event_type="task.started",
            payload={"task_id": "task_123"},
            task_id="task_123"
        )
        assert "event_id" in event
        
        # Fanout should be called
        # Note: actual fanout implementation will be async
        # For now, just verify event is created
        hub.fanout_event.assert_called_once_with(thread["thread_id"], event)

    def test_fanout_dispatches_bound_channel_once(self, hub):
        """Fanout should call registered channel dispatchers idempotently."""
        thread = hub.create_thread(title="Fanout Dispatch Test")
        binding = hub.bind_channel(
            thread_id=thread["thread_id"],
            channel="weixin",
            external_chat_id="wx_chat_123",
            external_user_id="",
        )
        seen = []

        def dispatcher(delivery_binding, event):
            seen.append((delivery_binding["binding_id"], event["event_id"], event["event_type"]))
            return True

        ThreadHub.register_dispatcher("weixin", dispatcher)
        try:
            event = hub.append_event(
                thread_id=thread["thread_id"],
                event_type="task.started",
                payload={"task_id": "task_123"},
                task_id="task_123",
            )
            hub.fanout_event(thread["thread_id"], event)
        finally:
            ThreadHub.unregister_dispatcher("weixin", dispatcher)

        assert seen == [(binding["binding_id"], event["event_id"], "task.started")]
    
    def test_load_thread_timeline(self, hub):
        """Test loading thread timeline with messages and events."""
        thread = hub.create_thread(title="Timeline Test")
        
        # Add some messages and events
        hub.append_message(thread["thread_id"], "browser", "user", "u1", "Msg1")
        hub.append_event(thread["thread_id"], "task.started", {"task_id": "t1"}, task_id="t1")
        hub.append_message(thread["thread_id"], "weixin", "assistant", "a1", "Resp1")
        
        timeline = hub.load_thread_timeline(thread["thread_id"])
        assert "thread" in timeline
        assert "messages" in timeline
        assert "events" in timeline
        # Should have 2 messages and 1 event
        assert len(timeline["messages"]) == 2
        assert len(timeline["events"]) == 1
        # Should be interleaved in chronological order
        # (implementation detail)
    
    def test_load_task_snapshot(self, hub):
        """Test loading task snapshot for thread."""
        thread = hub.create_thread(title="Snapshot Load Test")
        
        snapshot = {
            "task_id": "task_123",
            "status": "running",
            "control_state": "idle"
        }
        hub.store.update_task_snapshot(thread["thread_id"], "task_123", snapshot)
        
        loaded = hub.load_task_snapshot_for_thread(thread["thread_id"], "task_123")
        assert loaded == snapshot
