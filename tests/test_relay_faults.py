"""Broken connections on either side of the direct-mode relay; loopback only."""

import http.client
import socket
import struct
import threading
import time
from contextlib import contextmanager

from protoverta.error_classes import RetryPolicy

from codexapter.retry_relay import RetryRelay

HEAD = b"HTTP/1.1 %s\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s"
GOOD = HEAD % (b"200 OK", 11, b'{"ok":true}')
CUT = HEAD % (b"200 OK", 500, b'{"ok":')
CUT_ERROR = HEAD % (b"503 Busy", 500, b'{"err')


@contextmanager
def relay(*replies):
    replies, notes = list(replies), []
    with socket.create_server(("127.0.0.1", 0)) as server:

        def answer():
            while True:
                try:
                    client, _ = server.accept()
                except OSError:
                    return
                with client:
                    received = b""
                    while not received.endswith(b"}"):
                        received += client.recv(65536)
                    client.sendall(replies.pop(0))

        threading.Thread(target=answer, daemon=True).start()
        url = f"http://127.0.0.1:{server.getsockname()[1]}/v1"
        with RetryRelay(url, RetryPolicy(delay_seconds=0.01), "responses", notes.append) as running:
            yield running, notes


def ask(running, body=b"{}", headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", running.server_port, timeout=20)
    try:
        connection.request("POST", "/v1/responses", body, headers or {})
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def test_an_answer_cut_off_by_the_provider_is_asked_for_again(capfd):
    with relay(CUT, CUT_ERROR, GOOD) as (running, notes):
        assert ask(running) == (200, b'{"ok":true}')
    assert "network (IncompleteRead); retry 1" in notes[0]
    assert capfd.readouterr().err == ""


def test_a_request_the_relay_cannot_read_gets_an_answer_and_no_traceback(capfd):
    with relay() as (running, _):
        status, _ = ask(running, b"zz\r\n", {"Transfer-Encoding": "chunked"})
    assert status == 400
    assert capfd.readouterr().err == ""


def test_a_cli_that_hangs_up_leaves_the_terminal_clean(capfd):
    with relay() as (running, notes):
        client = socket.create_connection(("127.0.0.1", running.server_port))
        client.sendall(b"POST /v1/responses HTTP/1.1\r\nContent-Length: 100\r\n\r\nab")
        time.sleep(0.2)
        client.setsockopt(
            socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if hasattr(socket, "SIO_RCVALL") else "ii", 1, 0)
        )
        client.close()  # A reset, as when the process is killed.
        time.sleep(0.5)
    assert capfd.readouterr().err == ""
    assert notes == []


def test_a_prompt_that_leaves_no_room_for_the_answer_makes_the_cli_compact(capfd):
    words = b"maximum context length is 8192 tokens. However, you requested 12000 tokens (8000 in the messages, 4000 in the completion)."
    refused = b'{"error":{"message":"%s"}}' % words
    with relay(HEAD % (b"400 Bad", len(refused), refused)) as (running, _):
        status, answer = ask(running, b'{"max_output_tokens":4000}')
    assert status == 400
    assert b"context_length_exceeded" in answer
