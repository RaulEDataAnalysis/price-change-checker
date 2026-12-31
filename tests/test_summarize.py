import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_prices import compare
from summarize import ask_model, build_facts, ollama_url, template_note, unsupported_numbers, write_note
from test_check_prices import prices

FACTS = build_facts(*compare(prices(), prices((0, "retail", 30.0), (1, "retail", None))))
GOOD = "10 rows were checked and 2 were flagged. ITEM 0 went from $15.00 to $30.00."
BAD = "10 rows were checked and 7 were flagged."


def test_facts_match_the_rules():
    assert FACTS["rows_flagged"] == "2"
    assert FACTS["check_first"][0]["change"] == "up 100.0%"
    assert FACTS["check_first"][1]["new_retail"] == "missing"


def test_number_check():
    assert unsupported_numbers(GOOD, FACTS) == set()
    assert unsupported_numbers(BAD, FACTS) == {7.0}


def test_template_passes_its_own_check():
    assert unsupported_numbers(template_note(FACTS), FACTS) == set()


def test_good_note_is_used():
    assert write_note(FACTS, "m", ask=lambda f, m: GOOD) == (GOOD, "m, number check passed")


def test_wrong_number_is_retried_then_replaced():
    replies = iter([BAD, GOOD])
    assert write_note(FACTS, "m", ask=lambda f, m: next(replies))[0] == GOOD
    assert write_note(FACTS, "m", ask=lambda f, m: BAD)[1].startswith("template")


def test_no_model_running_falls_back():
    def down(facts, model):
        raise OSError("connection refused")
    assert write_note(FACTS, ask=down)[1].startswith("template")


def test_nothing_flagged():
    assert "Nothing was flagged" in template_note(build_facts(*compare(prices(), prices())))


def test_request_format_against_a_stand_in_server():
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))), path=self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"message": {"content": GOOD}}).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.handle_request, daemon=True).start()
    assert ask_model(FACTS, "m", f"http://127.0.0.1:{server.server_port}") == GOOD
    server.server_close()
    assert seen["path"] == "/api/chat" and seen["model"] == "m" and seen["stream"] is False


@pytest.mark.parametrize("host, expected", [
    (None, "http://127.0.0.1:11434"),
    ("0.0.0.0", "http://127.0.0.1:11434"),
    ("0.0.0.0:11434", "http://127.0.0.1:11434"),
    ("http://0.0.0.0:8080/", "http://127.0.0.1:8080"),
    ("[::]:11434", "http://127.0.0.1:11434"),
    ("192.168.1.20", "http://192.168.1.20:11434"),
    ("localhost:11434", "http://localhost:11434"),
])
def test_ollama_address(host, expected):
    assert ollama_url(host) == expected
