"""Issue #20 proof: control rules, write filtering, and the Yjs endpoints with server-enforced control."""

import asyncio

import pytest
from app.config import Settings
from app.main import create_app
from app.services.yjs_channel import ControlledChannel, is_document_write
from app.services.yjs_control import ControlError, ControlRegistry
from fastapi.testclient import TestClient
from pycrdt import Doc, Text
from pycrdt.websocket.yroom import create_update_message

SURFACE = "python-editor"


def _update(text: str) -> bytes:
    doc = Doc()
    code = doc.get("code", type=Text)
    code += text
    return create_update_message(doc.get_update())


def _state_vector_request() -> bytes:
    state = Doc().get_state()
    return (
        bytes([0, 0, len(state)]) + state
    )  # sync message, step 1, length-prefixed state vector


def _document_text(step2: bytes) -> str:
    doc = Doc()
    doc.apply_update(
        step2[3 : 3 + step2[2]]
    )  # sync message, step 2, length-prefixed update
    return str(doc.get("code", type=Text))


# --- control rules -------------------------------------------------------------------------------


def test_free_surface_can_be_requested_and_second_request_is_refused():
    registry = ControlRegistry()
    registry.request(SURFACE, "alice")
    assert registry.holds(SURFACE, "alice")
    with pytest.raises(ControlError) as refused:
        registry.request(SURFACE, "bob")
    assert refused.value.code == "control_held"


def test_holder_passes_control_and_only_holder_can_release():
    registry = ControlRegistry()
    registry.request(SURFACE, "alice")
    with pytest.raises(ControlError) as refused:
        registry.release(SURFACE, "bob")
    assert refused.value.code == "not_holder"
    registry.pass_to(SURFACE, "alice", "bob")
    assert registry.holds(SURFACE, "bob") and not registry.holds(SURFACE, "alice")


def test_control_on_one_surface_does_not_grant_the_other():
    registry = ControlRegistry()
    registry.request("python-editor", "alice")
    registry.request("whiteboard", "bob")
    assert registry.holds("python-editor", "alice")
    assert registry.holds("whiteboard", "bob")
    assert not registry.holds("whiteboard", "alice")


def test_stale_revision_is_rejected():
    registry = ControlRegistry()
    registry.request(SURFACE, "alice")
    revision = registry.snapshot()[SURFACE]["revision"]
    registry.release(SURFACE, "alice")
    with pytest.raises(ControlError) as stale:
        registry.request(SURFACE, "bob", revision=revision)
    assert stale.value.code == "stale_control"


def test_only_a_teacher_can_take_control_and_teacher_can_take_from_holder():
    registry = ControlRegistry()
    registry.request(SURFACE, "alice")
    with pytest.raises(ControlError) as refused:
        registry.take(SURFACE, "bob", is_teacher=False)
    assert refused.value.code == "teacher_only"
    registry.take(SURFACE, "teacher", is_teacher=True)
    assert registry.holds(SURFACE, "teacher")


def test_disconnect_releases_every_surface_held_by_the_user():
    registry = ControlRegistry()
    registry.request("python-editor", "alice")
    registry.request("whiteboard", "alice")
    assert sorted(registry.release_for_user("alice")) == ["python-editor", "whiteboard"]
    assert registry.snapshot()["python-editor"]["holder"] is None


def test_unknown_surface_is_refused():
    with pytest.raises(ControlError) as refused:
        ControlRegistry().request("not-a-surface", "alice")
    assert refused.value.code == "unknown_surface"


# --- write filter --------------------------------------------------------------------------------


class _FakeChannel:
    path = SURFACE

    def __init__(self, messages):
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
    registry = ControlRegistry()
    registry.request(SURFACE, "alice")
    empty = create_update_message(
        Doc().get_update()
    )  # what a client sends on connect with nothing to share
    channel = ControlledChannel(_FakeChannel([empty]), "bob", SURFACE, registry)

    assert asyncio.run(channel.recv()) == empty
    assert registry.snapshot()[SURFACE]["rejected_writes"] == 0


def test_filter_drops_writes_from_non_holder_but_passes_reads_and_presence():
    registry = ControlRegistry()
    registry.request(SURFACE, "alice")
    write = _update("bad")
    read = _state_vector_request()
    presence = bytes([1, 0, 0])
    channel = ControlledChannel(
        _FakeChannel([write, read, presence]), "bob", SURFACE, registry
    )

    async def drain():
        return [await channel.recv(), await channel.recv()]

    assert asyncio.run(drain()) == [read, presence]
    assert registry.snapshot()[SURFACE]["rejected_writes"] == 1


# --- endpoints -----------------------------------------------------------------------------------


@pytest.fixture
def store(tmp_path):
    return tmp_path / "proof.sqlite3"


@pytest.fixture
def dev_client(store):
    app = create_app(
        Settings(environment="development", _env_file=None),
        collaboration_store=store,
    )
    with TestClient(app) as client:
        yield client


def test_refused_writer_is_told_and_the_refused_text_never_reaches_the_document(
    dev_client,
):
    with dev_client.websocket_connect("/ws/proof/control?user=alice") as alice:
        _control_snapshot(alice)
        alice.send_json({"op": "request", "surface": SURFACE})
        alice.receive_json()
    with dev_client.websocket_connect("/ws/proof/control?user=bob") as bob:
        _control_snapshot(bob)
        with dev_client.websocket_connect(f"/ws/proof/yjs/bob/{SURFACE}") as bob_yjs:
            bob_yjs.send_bytes(_update("BAD"))  # no control: refused
            _await_sync_reply(bob_yjs)  # later messages are processed in order
            assert bob.receive_json() == {"type": "rejected", "surface": SURFACE}


def test_saved_document_is_restored_after_a_server_restart(store):
    settings = Settings(environment="development", _env_file=None)
    with TestClient(create_app(settings, collaboration_store=store)) as first:
        # The control socket stays open while the editor writes: closing it releases control.
        with first.websocket_connect("/ws/proof/control?user=alice") as control:
            _control_snapshot(control)
            control.send_json({"op": "request", "surface": SURFACE})
            control.receive_json()
            with first.websocket_connect(f"/ws/proof/yjs/alice/{SURFACE}") as yjs:
                yjs.send_bytes(_update("kept"))
                _await_sync_reply(yjs)
    with TestClient(create_app(settings, collaboration_store=store)) as second:
        with second.websocket_connect(f"/ws/proof/yjs/carol/{SURFACE}") as yjs:
            assert _document_text(_await_sync_reply(yjs)) == "kept"


def test_refused_write_is_not_saved_across_a_restart(store):
    settings = Settings(environment="development", _env_file=None)
    with TestClient(create_app(settings, collaboration_store=store)) as first:
        with first.websocket_connect("/ws/proof/control?user=alice") as control:
            _control_snapshot(control)
            control.send_json({"op": "request", "surface": SURFACE})
            control.receive_json()
            with first.websocket_connect(f"/ws/proof/yjs/alice/{SURFACE}") as yjs:
                yjs.send_bytes(_update("kept"))
                _await_sync_reply(yjs)
        with first.websocket_connect(f"/ws/proof/yjs/bob/{SURFACE}") as yjs:
            yjs.send_bytes(_update("REFUSED"))  # bob holds no control
            _await_sync_reply(yjs)
    with TestClient(create_app(settings, collaboration_store=store)) as second:
        with second.websocket_connect(f"/ws/proof/yjs/carol/{SURFACE}") as yjs:
            assert _document_text(_await_sync_reply(yjs)) == "kept"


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


def test_non_holder_write_is_rejected_and_never_reaches_the_document(dev_client):
    with dev_client.websocket_connect("/ws/proof/control?user=alice") as control:
        _control_snapshot(control)
        control.send_json({"op": "request", "surface": SURFACE})
        control.receive_json()  # broadcast: alice now holds the surface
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
                step2 = _await_sync_reply(alice_yjs)
                assert _document_text(step2) == "good"
        # Bob's refusal broadcast the count; closing alice's editor then releases her control (H1).
        message = control.receive_json()
        while message["surfaces"][SURFACE]["holder"] is not None:
            message = control.receive_json()
        assert message["surfaces"][SURFACE]["rejected_writes"] == 1


def test_disconnecting_the_holder_releases_control(dev_client):
    with dev_client.websocket_connect("/ws/proof/control?user=alice") as control:
        _control_snapshot(control)
        control.send_json({"op": "request", "surface": SURFACE})
        assert control.receive_json()["surfaces"][SURFACE]["holder"] == "alice"
        with dev_client.websocket_connect(f"/ws/proof/yjs/alice/{SURFACE}"):
            pass  # the editor window closes
        message = control.receive_json()
        assert message["surfaces"][SURFACE]["holder"] is None


def test_control_errors_are_reported_to_the_sender_only(dev_client):
    with dev_client.websocket_connect("/ws/proof/control?user=alice") as alice:
        _control_snapshot(alice)
        alice.send_json({"op": "request", "surface": SURFACE})
        alice.receive_json()
        with dev_client.websocket_connect("/ws/proof/control?user=bob") as bob:
            _control_snapshot(bob)
            bob.send_json({"op": "request", "surface": SURFACE})
            assert bob.receive_json() == {"type": "error", "code": "control_held"}
            bob.send_json({"op": "take", "surface": SURFACE})
            assert bob.receive_json() == {"type": "error", "code": "teacher_only"}
            bob.send_json({"op": "explode", "surface": SURFACE})
            assert bob.receive_json() == {"type": "error", "code": "unknown_operation"}


def test_proof_routes_are_not_mounted_outside_development():
    app = create_app(Settings(environment="test", _env_file=None))
    with TestClient(app) as client:
        with pytest.raises(Exception):
            with client.websocket_connect("/ws/proof/control?user=alice"):
                pass
