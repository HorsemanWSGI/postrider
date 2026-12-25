import smtplib
import threading
import time
from unittest.mock import patch

import pytest

from postrider import create_message
from postrider.maildir import LockableMaildir
from postrider.mailer import Courrier, SMTPConfiguration
from postrider.queue import MAX_AGE, RETRY_DELAY, ProcessorThread


def add(box, *recipients):
    return box.add(
        create_message("me@example.com", recipients, "Hi", "Hello!"))


def expire(box, key):
    message = box[key]
    message.set_date(time.time() - MAX_AGE - 60)
    box[key] = message


def process(box, **options):
    courrier = Courrier(SMTPConfiguration.factory())
    ProcessorThread(courrier, box, 0, forever=False, **options).run()


def recipients(box):
    return sorted(msg["To"] for msg in box)


def failed(box):
    return list(box.get_folder("failed")) if box.list_folders() else []


def refused(code, recipient):
    return smtplib.SMTPRecipientsRefused({recipient: (code, b"refused")})


def test_sent_messages_leave_the_box(box, server):
    add(box, "a@example.com")
    add(box, "b@example.com")
    process(box)
    assert sorted(server.sent) == ["a@example.com", "b@example.com"]
    assert len(box) == 0
    assert failed(box) == []


@pytest.mark.parametrize("error", [
    refused(550, "bad@example.com"),
    smtplib.SMTPSenderRefused(553, b"no", "me@example.com"),
    smtplib.SMTPDataError(554, b"spam"),
    smtplib.SMTPNotSupportedError("SMTPUTF8 not supported"),
    ValueError("malformed message"),
])
def test_rejected_message_is_set_aside(box, server, error):
    for name in ("a", "bad", "b"):
        add(box, f"{name}@example.com")
    server.replies["bad@example.com"] = error
    process(box)
    assert sorted(server.sent) == ["a@example.com", "b@example.com"]
    assert len(box) == 0
    [message] = failed(box)
    assert message["To"] == "bad@example.com"
    assert message["X-Postrider-Error"]


def test_failed_folder_is_configurable(box, server):
    add(box, "bad@example.com")
    server.replies["bad@example.com"] = refused(550, "bad@example.com")
    process(box, failed_folder="rejected")
    assert box.list_folders() == ["rejected"]
    assert recipients(box.get_folder("rejected")) == ["bad@example.com"]


def test_temporary_refusal_is_retried_without_blocking(box, server):
    for name in ("a", "busy", "b"):
        add(box, f"{name}@example.com")
    server.replies["busy@example.com"] = refused(451, "busy@example.com")
    process(box)
    assert sorted(server.sent) == ["a@example.com", "b@example.com"]
    assert recipients(box) == ["busy@example.com"]

    server.replies.clear()
    process(box)
    assert "busy@example.com" in server.sent
    assert len(box) == 0


@pytest.fixture
def clock():
    with patch("postrider.queue.time.monotonic", return_value=1000.0) as clock:
        yield clock


def attempts(worker, server, clock, seconds):
    """Run the worker every second, and list when it tried to send."""
    start = clock.return_value
    found = []
    for second in range(seconds + 1):
        clock.return_value = start + second
        calls = server.send_message.call_count
        worker.run()
        if server.send_message.call_count > calls:
            found.append(second)
    return found


def test_retries_are_spaced_out(box, server, clock):
    add(box, "busy@example.com")
    server.replies["busy@example.com"] = refused(451, "busy@example.com")
    worker = ProcessorThread(
        Courrier(SMTPConfiguration.factory()), box, 0, forever=False,
        retry_delay=10, max_retry_delay=40)
    assert attempts(worker, server, clock, 160) == [0, 10, 30, 70, 110, 150]
    # No useless connection between two attempts.
    assert server.ehlo.call_count == 2 * 6  # before and after STARTTLS


def test_waiting_message_does_not_delay_the_others(box, server, clock):
    add(box, "busy@example.com")
    server.replies["busy@example.com"] = refused(451, "busy@example.com")
    worker = ProcessorThread(
        Courrier(SMTPConfiguration.factory()), box, 0, forever=False)
    worker.run()
    server.replies.clear()
    add(box, "a@example.com")
    worker.run()
    assert server.sent == ["a@example.com"]
    clock.return_value += RETRY_DELAY
    worker.run()
    assert server.sent == ["a@example.com", "busy@example.com"]
    worker.run()
    assert worker.retries == {}


def test_message_removed_by_hand_is_forgotten(box, server, clock):
    key = add(box, "busy@example.com")
    server.replies["busy@example.com"] = refused(451, "busy@example.com")
    worker = ProcessorThread(
        Courrier(SMTPConfiguration.factory()), box, 0, forever=False)
    worker.run()
    assert list(worker.retries) == [key]
    box.remove(key)
    worker.run()
    assert worker.retries == {}


def test_temporary_refusal_ends_after_max_age(box, server):
    expire(box, add(box, "busy@example.com"))
    server.replies["busy@example.com"] = refused(451, "busy@example.com")
    process(box)
    assert len(box) == 0
    assert len(failed(box)) == 1


def test_requeued_message_gets_a_new_max_age(box, server):
    server.replies["busy@example.com"] = refused(451, "busy@example.com")
    expire(box, add(box, "busy@example.com"))
    process(box)
    [message] = failed(box)
    box.get_folder("failed").clear()

    key = box.add(message)  # keeps the old date
    process(box)
    assert failed(box) == []
    assert box[key]["X-Postrider-Error"] is None
    assert time.time() - box[key].get_date() < 60

    expire(box, key)
    process(box)
    assert len(box) == 0
    assert len(failed(box)) == 1


@pytest.mark.parametrize("error", [
    smtplib.SMTPServerDisconnected("gone"),
    ConnectionResetError("reset"),
    smtplib.SMTPSenderRefused(530, b"auth required", "me@example.com"),
    refused(530, "a@example.com"),
])
def test_session_error_keeps_every_message(box, server, error):
    for name in ("a", "b"):
        add(box, f"{name}@example.com")
        server.replies[f"{name}@example.com"] = error
    process(box)
    assert server.send_message.call_count == 1
    assert len(box) == 2
    assert failed(box) == []


def test_partially_refused_message_keeps_a_trace(box, server):
    add(box, "ok@example.com", "ko@example.com")
    [both] = recipients(box)
    server.replies[both] = {"ko@example.com": (550, b"unknown user")}
    process(box)
    process(box)
    assert server.sent == [both]
    assert len(box) == 0
    [message] = failed(box)
    assert "ko@example.com" in message["X-Postrider-Error"]
    assert "ok@example.com" not in message["X-Postrider-Error"]


def test_only_one_worker_processes_a_box(tmp_path, box, server):
    add(box, "a@example.com")
    send = server.send_message.side_effect

    def send_while_another_worker_runs(msg):
        server.send_message.side_effect = send
        process(LockableMaildir(tmp_path / "box"))
        return send(msg)

    server.send_message.side_effect = send_while_another_worker_runs
    process(box)
    assert server.sent == ["a@example.com"]
    assert len(box) == 0


def test_lock_is_released_after_a_failure(box, server):
    add(box, "a@example.com")
    server.ehlo.return_value = (500, b"no")
    process(box)
    assert len(box) == 1
    server.ehlo.return_value = (250, b"OK")
    process(box)
    assert len(box) == 0


@pytest.mark.parametrize("forever", [True, False])
def test_forever(box, server, forever):
    courrier = Courrier(SMTPConfiguration.factory())
    worker = ProcessorThread(courrier, box, 0.01, forever=forever)
    worker.start()
    worker.join(0.2)
    assert worker.is_alive() is forever
    worker.stop()
    worker.join(5)
    assert not worker.is_alive()


def test_stop_finishes_the_current_message(box, server):
    add(box, "a@example.com")
    add(box, "b@example.com")
    worker = ProcessorThread(Courrier(SMTPConfiguration.factory()), box, 60)
    send = server.send_message.side_effect

    def stop_while_sending(msg):
        worker.stop()
        return send(msg)

    server.send_message.side_effect = stop_while_sending
    worker.start()
    worker.join(5)
    assert not worker.is_alive()
    assert len(server.sent) == 1
    assert len(box) == 1


def test_stop_does_not_wait_for_the_interval(box, server):
    worker = ProcessorThread(Courrier(SMTPConfiguration.factory()), box, 60)
    processed = threading.Event()
    with patch.object(worker, "salvo", side_effect=processed.set):
        worker.start()
        assert processed.wait(5)
        worker.stop()
        worker.join(5)
    assert not worker.is_alive()


def test_empty_box_does_not_connect(box, server):
    process(box)
    server.ehlo.assert_not_called()


def test_unreadable_file_does_not_block_the_box(tmp_path, box, server, caplog):
    for name in ("a", "b", "c"):
        add(box, f"{name}@example.com")
    (tmp_path / "box" / "new" / "0broken").symlink_to(tmp_path / "missing")
    process(box)
    assert len(server.sent) == 3
    assert "0broken" in caplog.text


@pytest.mark.parametrize("code, failed", [(250, False), (500, True)])
def test_failed_is_set_when_the_box_is_not_processed(
        box, server, code, failed):
    add(box, "a@example.com")
    server.ehlo.return_value = (code, b"")
    worker = ProcessorThread(
        Courrier(SMTPConfiguration.factory()), box, 0, forever=False)
    worker.run()
    assert worker.failed is failed


@pytest.mark.parametrize("error, debug, traceback", [
    (ConnectionRefusedError("refused"), False, False),
    (ConnectionRefusedError("refused"), True, True),
    (TypeError("bug"), False, True),
])
def test_only_unexpected_errors_have_a_traceback(
        box, server, caplog, error, debug, traceback):
    caplog.set_level("DEBUG" if debug else "INFO")
    add(box, "a@example.com")
    server.ehlo.side_effect = error
    process(box)
    [record] = [r for r in caplog.records if r.levelname == "ERROR"]
    assert repr(error) in record.getMessage()
    assert bool(record.exc_info) is traceback
