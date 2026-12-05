"""Issue #20: control rules, write filtering, restore, and the Yjs endpoints with server-enforced control.

Control state is kept in Redis, so these tests need a running Redis. Set ``INSYNC_TEST_REDIS_URL`` to
point elsewhere; the default is the test database (DB 15) from ``scripts/services.sh``. A missing
Redis fails the tests rather than skipping them.
"""

import asyncio
import os

import pytest
from app.config import Settings
from app.main import create_app
from app.services.yjs_channel import ControlledChannel, is_document_write
from app.services.yjs_control import SURFACES, ControlError, ControlRegistry
from fastapi.testclient import TestClient
from pycrdt import Doc, Text
from pycrdt.websocket.yroom import create_update_message
from redis.asyncio import Redis

TEST_REDIS_URL = os.environ.get("INSYNC_TEST_REDIS_URL", "redis://127.0.0.1:6379/15")
SURFACE = "python-editor"
WHITEBOARD = "whiteboard"


def _update(text: str, key: str = "code") -> bytes:
    doc = Doc()
    body = doc.get(key, type=Text)
    body += text
    return create_update_message(doc.get_update())


def _state_vector_request() -> bytes:
    state = Doc().get_state()
    return (
        bytes([0, 0, len(state)]) + state
    )  # sync message, step 1, length-prefixed state vector


def _document_text(step2: bytes, key: str = "code") -> str:
    doc = Doc()
    doc.apply_update(
        step2[3 : 3 + step2[2]]
    )  # sync message, step 2, length-prefixed update
    return str(doc.get(key, type=Text))


def run_with_registry(action):
    """Run ``action(registry)`` on a fresh Redis connection, after clearing temporary control state."""

    async def main():
        redis = Redis.from_url(TEST_REDIS_URL, decode_responses=True)
        try:
            registry = ControlRegistry(redis)
            await registry.reset()
            return await action(registry)
        finally:
            await redis.aclose()

    return asyncio.run(main())


def settings_for_development() -> Settings:
    return Settings(environment="development", redis_url=TEST_REDIS_URL, _env_file=None)


# --- control rules (Redis-backed) ----------------------------------------------------------------


def test_free_surface_can_be_requested_and_second_request_is_refused():
    async def action(registry):
        await registry.request(SURFACE, "alice")
        assert await registry.holds(SURFACE, "alice")
        with pytest.raises(ControlError) as refused:
            await registry.request(SURFACE, "bob")
        assert refused.value.code == "control_held"

    run_with_registry(action)


def test_holder_passes_control_and_only_holder_can_release():
    async def action(registry):
        await registry.request(SURFACE, "alice")
        with pytest.raises(ControlError) as refused:
            await registry.release(SURFACE, "bob")
        assert refused.value.code == "not_holder"
        await registry.pass_to(SURFACE, "alice", "bob")
        assert await registry.holds(SURFACE, "bob")
        assert not await registry.holds(SURFACE, "alice")

    run_with_registry(action)


def test_control_on_one_surface_does_not_grant_the_other():
    async def action(registry):
        await registry.request("python-editor", "alice")
        await registry.request("whiteboard", "bob")
        assert await registry.holds("python-editor", "alice")
        assert await registry.holds("whiteboard", "bob")
        assert not await registry.holds("whiteboard", "alice")
        assert not await registry.holds("python-editor", "bob")

    run_with_registry(action)


def test_stale_revision_is_rejected():
    async def action(registry):
        await registry.request(SURFACE, "alice")
        revision = (await registry.snapshot())[SURFACE]["revision"]
        await registry.release(SURFACE, "alice")
        with pytest.raises(ControlError) as stale:
            await registry.request(SURFACE, "bob", revision=revision)
        assert stale.value.code == "stale_control"

    run_with_registry(action)


def test_only_a_teacher_can_take_control_and_teacher_can_take_from_holder():
    async def action(registry):
        await registry.request(SURFACE, "alice")
        with pytest.raises(ControlError) as refused:
            await registry.take(SURFACE, "bob", is_teacher=False)
        assert refused.value.code == "teacher_only"
        await registry.take(SURFACE, "teacher", is_teacher=True)
        assert await registry.holds(SURFACE, "teacher")

    run_with_registry(action)


def test_disconnect_releases_every_surface_held_by_the_user():
    async def action(registry):
        await registry.request("python-editor", "alice")
        await registry.request("whiteboard", "alice")
        assert sorted(await registry.release_for_user("alice")) == [
            "python-editor",
            "whiteboard",
        ]
        assert (await registry.snapshot())["python-editor"]["holder"] is None

    run_with_registry(action)


def test_unknown_surface_is_refused():
    async def action(registry):
        with pytest.raises(ControlError) as refused:
            await registry.request("not-a-surface", "alice")
        assert refused.value.code == "unknown_surface"

    run_with_registry(action)


def test_control_state_is_held_in_redis_not_in_the_process():
    async def action(registry):
        await registry.request(SURFACE, "alice")
        # A second client on its own connection sees the same holder: the state is in Redis.
        other = Redis.from_url(TEST_REDIS_URL, decode_responses=True)
        try:
            assert (await ControlRegistry(other).snapshot())[SURFACE][
                "holder"
            ] == "alice"
        finally:
            await other.aclose()

    run_with_registry(action)


def test_snapshot_carries_the_document_id_and_revision_for_each_surface():
    async def action(registry):
        snapshot = await registry.snapshot()
        assert set(snapshot) == set(SURFACES)
        assert snapshot[WHITEBOARD]["document"] == "proof/whiteboard"
        assert snapshot[SURFACE]["revision"] == 0

    run_with_registry(action)


def test_refusal_codes_follow_the_approved_error_contract():
    async def action(registry):
        # never held: unauthorized
        assert await registry.refusal_code(SURFACE, "mallory", False) == "unauthorized"
        await registry.request(SURFACE, "alice")
        await registry.pass_to(SURFACE, "alice", "bob")
        # alice held control on this same connection and lost it: stale control
        assert await registry.refusal_code(SURFACE, "alice", True) == "stale_control"
        # alice held control earlier, but this is a new connection: offline edits cannot be kept
        assert (
            await registry.refusal_code(SURFACE, "alice", False) == "reconnect_required"
        )

    run_with_registry(action)


def test_temporary_control_state_is_cleared_by_reset():
    async def action(registry):
        await registry.request(SURFACE, "alice")
        await registry.reset()
        assert (await registry.snapshot())[SURFACE]["holder"] is None

    run_with_registry(action)


# --- write filter --------------------------------------------------------------------------------


class _FakeChannel:
    def __init__(self, messages, path=SURFACE):
        self.path = path
        self._messages = list(messages)

    async def recv(self):
        if not self._messages:
            raise RuntimeError("closed")
        return self._messages.pop(0)

    async def send(self, message):
        pass


def test_write_classification():
    assert is_document_write(_update("x"))  # sync update
    assert is_document_write(bytes([0, 1, 0]))  # sync step 2
    assert not is_document_write(_state_vector_request())  # step 1 is a read
    assert not is_document_write(
        bytes([1, 0])
    )  # awareness is presence, not document state


def test_empty_update_from_non_holder_is_passed_and_not_counted():
    empty = create_update_message(Doc().get_update())  # what a client sends on connect

    async def action(registry):
        await registry.request(SURFACE, "alice")
        channel = ControlledChannel(_FakeChannel([empty]), "bob", SURFACE, registry)
        assert await channel.recv() == empty
        assert (await registry.snapshot())[SURFACE]["rejected_writes"] == 0

    run_with_registry(action)


def test_filter_drops_writes_from_non_holder_but_passes_reads_and_presence():
    write = _update("bad")
    read = _state_vector_request()
    presence = bytes([1, 0, 0])

    async def action(registry):
        await registry.request(SURFACE, "alice")
        channel = ControlledChannel(
            _FakeChannel([write, read, presence]), "bob", SURFACE, registry
        )
        assert [await channel.recv(), await channel.recv()] == [read, presence]
        assert (await registry.snapshot())[SURFACE]["rejected_writes"] == 1

    run_with_registry(action)


def test_holder_of_one_surface_cannot_write_the_other_surface():
    write = _update("cross", "board")

    async def action(registry):
        await registry.request(SURFACE, "alice")
        # The channel is for the whiteboard. Alice holds only the Python editor, so her write is
        # dropped; the fake channel then runs out, which shows nothing was returned to the room.
        channel = ControlledChannel(
            _FakeChannel([write], path=WHITEBOARD), "alice", WHITEBOARD, registry
        )
        with pytest.raises(RuntimeError):
            await channel.recv()
        assert (await registry.snapshot())[WHITEBOARD]["rejected_writes"] == 1

    run_with_registry(action)


# --- endpoints -----------------------------------------------------------------------------------


@pytest.fixture
def store(tmp_path):
    return tmp_path / "proof.sqlite3"


@pytest.fixture
def dev_client(store):
    app = create_app(settings_for_development(), collaboration_store=store)
    with TestClient(app) as client:
        yield client


def _control_snapshot(control):
    message = control.receive_json()
    assert message["type"] == "control"
    return message["surfaces"]


def _await_sync_reply(yjs):
    """Send a state-vector request and return the server's step-2 reply, so earlier messages are processed."""
    yjs.send_bytes(_state_vector_request())
    while True:
        message = yjs.receive_bytes()
        if message[:2] == bytes([0, 1]):
            return message


def _request(control, surface):
    control.send_json({"op": "request", "surface": surface})
    return control.receive_json()


def _next_rejection(control):
    message = control.receive_json()
    while message.get("type") != "rejected":
        message = control.receive_json()
    return message


def test_refused_writer_is_told_with_a_code_and_the_refused_text_never_reaches_the_document(
    dev_client,
):
    with dev_client.websocket_connect("/ws/proof/control?user=alice") as alice:
        _control_snapshot(alice)
        _request(alice, SURFACE)
    with dev_client.websocket_connect("/ws/proof/control?user=bob") as bob:
        _control_snapshot(bob)
        with dev_client.websocket_connect(f"/ws/proof/yjs/bob/{SURFACE}") as bob_yjs:
            bob_yjs.send_bytes(_update("BAD"))  # no control: refused
            _await_sync_reply(bob_yjs)  # later messages are processed in order
            assert bob.receive_json() == {
                "type": "rejected",
                "surface": SURFACE,
                "code": "unauthorized",
            }


def test_non_holder_write_is_rejected_and_never_reaches_the_document(dev_client):
    with dev_client.websocket_connect("/ws/proof/control?user=alice") as control:
        _control_snapshot(control)
        _request(control, SURFACE)
        with dev_client.websocket_connect(
            f"/ws/proof/yjs/alice/{SURFACE}"
        ) as alice_yjs:
            with dev_client.websocket_connect(
                f"/ws/proof/yjs/bob/{SURFACE}"
            ) as bob_yjs:
                bob_yjs.send_bytes(
                    _update("BAD")
                )  # bob has no control: must be dropped
                alice_yjs.send_bytes(
                    _update("good")
                )  # alice holds control: must be applied
                assert _document_text(_await_sync_reply(alice_yjs)) == "good"
        # Bob's refusal broadcast the count; closing alice's editor then releases her control (H1).
        message = control.receive_json()
        while message["surfaces"][SURFACE]["holder"] is not None:
            message = control.receive_json()
        assert message["surfaces"][SURFACE]["rejected_writes"] == 1


def test_disconnecting_the_holder_releases_control(dev_client):
    with dev_client.websocket_connect("/ws/proof/control?user=alice") as control:
        _control_snapshot(control)
        assert _request(control, SURFACE)["surfaces"][SURFACE]["holder"] == "alice"
        with dev_client.websocket_connect(f"/ws/proof/yjs/alice/{SURFACE}"):
            pass  # the editor window closes
        assert control.receive_json()["surfaces"][SURFACE]["holder"] is None


def test_control_errors_are_reported_to_the_sender_only(dev_client):
    with dev_client.websocket_connect("/ws/proof/control?user=alice") as alice:
        _control_snapshot(alice)
        _request(alice, SURFACE)
        with dev_client.websocket_connect("/ws/proof/control?user=bob") as bob:
            _control_snapshot(bob)
            bob.send_json({"op": "request", "surface": SURFACE})
            assert bob.receive_json() == {"type": "error", "code": "control_held"}
            bob.send_json({"op": "take", "surface": SURFACE})
            assert bob.receive_json() == {"type": "error", "code": "teacher_only"}
            bob.send_json({"op": "explode", "surface": SURFACE})
            assert bob.receive_json() == {"type": "error", "code": "unknown_operation"}


def test_two_learners_hold_the_two_surfaces_and_neither_grant_covers_the_other(
    dev_client,
):
    with dev_client.websocket_connect("/ws/proof/control?user=alice") as alice:
        _control_snapshot(alice)
        _request(alice, SURFACE)
        with dev_client.websocket_connect("/ws/proof/control?user=bob") as bob:
            _control_snapshot(bob)
            state = _request(bob, WHITEBOARD)["surfaces"]
            assert (
                state[SURFACE]["holder"] == "alice"
                and state[WHITEBOARD]["holder"] == "bob"
            )
            with dev_client.websocket_connect(
                f"/ws/proof/yjs/alice/{WHITEBOARD}"
            ) as alice_board:
                alice_board.send_bytes(
                    _update("alice on the board", "board")
                )  # no board control
                _await_sync_reply(alice_board)
                assert _next_rejection(alice) == {
                    "type": "rejected",
                    "surface": WHITEBOARD,
                    "code": "unauthorized",
                }
            with dev_client.websocket_connect(
                f"/ws/proof/yjs/bob/{WHITEBOARD}"
            ) as bob_board:
                bob_board.send_bytes(_update("bob sketch", "board"))
                assert (
                    _document_text(_await_sync_reply(bob_board), "board")
                    == "bob sketch"
                )


def test_stale_control_is_refused_on_the_connection_that_lost_it(dev_client):
    with dev_client.websocket_connect("/ws/proof/control?user=alice") as alice:
        _control_snapshot(alice)
        _request(alice, SURFACE)
        with dev_client.websocket_connect("/ws/proof/control?user=bob") as bob:
            _control_snapshot(bob)
            with dev_client.websocket_connect(
                f"/ws/proof/yjs/alice/{SURFACE}"
            ) as alice_yjs:
                alice_yjs.send_bytes(_update("before"))
                _await_sync_reply(alice_yjs)
                alice.send_json({"op": "pass", "surface": SURFACE, "target": "bob"})
                alice.receive_json()
                alice_yjs.send_bytes(
                    _update("after the pass")
                )  # alice no longer holds control
                assert _next_rejection(alice)["code"] == "stale_control"
                assert "after the pass" not in _document_text(
                    _await_sync_reply(alice_yjs)
                )


def test_reconnect_after_losing_control_is_refused_as_reconnect_required(dev_client):
    with dev_client.websocket_connect("/ws/proof/control?user=alice") as alice:
        _control_snapshot(alice)
        _request(alice, SURFACE)
        with dev_client.websocket_connect(f"/ws/proof/yjs/alice/{SURFACE}"):
            pass  # alice's editor drops while she holds control; control is released
        with dev_client.websocket_connect(
            f"/ws/proof/yjs/alice/{SURFACE}"
        ) as reconnected:
            reconnected.send_bytes(
                _update("offline edit")
            )  # made offline, sent on reconnect
            _await_sync_reply(reconnected)
            assert _next_rejection(alice)["code"] == "reconnect_required"


def test_saved_document_is_restored_after_a_server_restart(store):
    settings = settings_for_development()
    with TestClient(create_app(settings, collaboration_store=store)) as first:
        with first.websocket_connect("/ws/proof/control?user=alice") as control:
            _control_snapshot(control)
            _request(control, SURFACE)
            with first.websocket_connect(f"/ws/proof/yjs/alice/{SURFACE}") as yjs:
                yjs.send_bytes(_update("kept"))
                _await_sync_reply(yjs)
    with TestClient(create_app(settings, collaboration_store=store)) as second:
        with second.websocket_connect(f"/ws/proof/yjs/carol/{SURFACE}") as yjs:
            assert _document_text(_await_sync_reply(yjs)) == "kept"


def test_whiteboard_document_is_restored_separately_after_a_restart(store):
    settings = settings_for_development()
    with TestClient(create_app(settings, collaboration_store=store)) as first:
        with first.websocket_connect("/ws/proof/control?user=bob") as control:
            _control_snapshot(control)
            _request(control, WHITEBOARD)
            with first.websocket_connect(f"/ws/proof/yjs/bob/{WHITEBOARD}") as yjs:
                yjs.send_bytes(_update("sketch", "board"))
                _await_sync_reply(yjs)
    with TestClient(create_app(settings, collaboration_store=store)) as second:
        with second.websocket_connect(f"/ws/proof/yjs/carol/{WHITEBOARD}") as yjs:
            assert _document_text(_await_sync_reply(yjs), "board") == "sketch"
        with second.websocket_connect(f"/ws/proof/yjs/carol/{SURFACE}") as yjs:
            assert _document_text(_await_sync_reply(yjs)) == ""


def test_refused_write_is_not_saved_across_a_restart(store):
    settings = settings_for_development()
    with TestClient(create_app(settings, collaboration_store=store)) as first:
        with first.websocket_connect("/ws/proof/control?user=alice") as control:
            _control_snapshot(control)
            _request(control, SURFACE)
            with first.websocket_connect(f"/ws/proof/yjs/alice/{SURFACE}") as yjs:
                yjs.send_bytes(_update("kept"))
                _await_sync_reply(yjs)
        with first.websocket_connect(f"/ws/proof/yjs/bob/{SURFACE}") as yjs:
            yjs.send_bytes(_update("REFUSED"))  # bob holds no control
            _await_sync_reply(yjs)
    with TestClient(create_app(settings, collaboration_store=store)) as second:
        with second.websocket_connect(f"/ws/proof/yjs/carol/{SURFACE}") as yjs:
            assert _document_text(_await_sync_reply(yjs)) == "kept"


def test_control_state_is_cleared_when_the_server_restarts(store):
    settings = settings_for_development()
    with TestClient(create_app(settings, collaboration_store=store)) as first:
        with first.websocket_connect("/ws/proof/control?user=alice") as control:
            _control_snapshot(control)
            _request(control, SURFACE)
    with TestClient(create_app(settings, collaboration_store=store)) as second:
        with second.websocket_connect("/ws/proof/control?user=carol") as control:
            assert _control_snapshot(control)[SURFACE]["holder"] is None


def test_proof_routes_are_not_mounted_outside_development():
    app = create_app(Settings(environment="test", _env_file=None))
    with TestClient(app) as client:
        with pytest.raises(Exception):
            with client.websocket_connect("/ws/proof/control?user=alice"):
                pass


def test_presence_is_not_saved_to_the_document_store(store):
    import sqlite3

    from pycrdt import Awareness
    from pycrdt.websocket.yroom import create_awareness_message

    presence = Awareness(Doc())
    presence.set_local_state({"name": "alice"})
    awareness_message = create_awareness_message(
        presence.encode_awareness_update(list(presence.states.keys()))
    )
    settings = settings_for_development()
    with TestClient(create_app(settings, collaboration_store=store)) as app:
        with app.websocket_connect("/ws/proof/control?user=alice") as control:
            _control_snapshot(control)
            _request(control, SURFACE)
            with app.websocket_connect(f"/ws/proof/yjs/alice/{SURFACE}") as alice_yjs:
                alice_yjs.send_bytes(awareness_message)
                _await_sync_reply(alice_yjs)
    rows = (
        sqlite3.connect(store)
        .execute("SELECT COUNT(*) FROM proof_updates")
        .fetchone()[0]
    )
    assert rows == 0  # presence is temporary: nothing was written to the document store
