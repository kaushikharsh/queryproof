import json
import threading
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer

import pytest
from langchain_core.messages import AIMessage

from queryproof import model as model_module
from queryproof.agent import FINAL_TOOLS, LOOK_TOOLS
from queryproof.model import ask, cost_usd, load_model


@pytest.fixture
def settings(monkeypatch):
    """Use only these settings, never the real .env file."""
    monkeypatch.setattr(model_module, "load_dotenv", lambda: None)
    for name in ("QP_MODEL", "QP_PRICE", "QP_REQUESTS_PER_MINUTE", "GOOGLE_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return lambda **values: [monkeypatch.setenv(name, value) for name, value in values.items()]


@pytest.mark.parametrize("choice, key, kind", [
    ("google_genai:gemini-3.5-flash-lite", "GOOGLE_API_KEY", "ChatGoogleGenerativeAI"),
    ("openai:gpt-6.1-terra", "OPENAI_API_KEY", "ChatOpenAI"),
])
def test_one_setting_switches_provider(settings, choice, key, kind):
    settings(QP_MODEL=choice, **{key: "not-a-real-key"})
    model, price = load_model()
    assert type(model).__name__ == kind
    assert price.name == choice
    model.bind_tools(LOOK_TOOLS + FINAL_TOOLS, tool_choice="any")  # both accept the agent's tools


def test_the_free_model_is_the_default(settings):
    settings(GOOGLE_API_KEY="not-a-real-key")
    assert load_model()[1].name == "google_genai:gemini-3.5-flash-lite"


@pytest.mark.parametrize("values, message", [
    ({}, "GOOGLE_API_KEY"),
    ({"QP_MODEL": "openai:gpt-6.1-terra"}, "OPENAI_API_KEY"),
    ({"QP_MODEL": "gemini-3.5-flash-lite"}, "provider:model"),
    ({"QP_MODEL": "ollama:some-model"}, "QP_PRICE"),
    ({"QP_MODEL": "ollama:some-model", "QP_PRICE": "free"}, "QP_PRICE"),
    ({"QP_MODEL": "nobody:some-model", "QP_PRICE": "0,0,0"}, "nobody"),
])
def test_wrong_settings_say_what_to_fix(settings, values, message):
    settings(**values)
    with pytest.raises(SystemExit, match=message):
        load_model()


def test_cost_uses_the_chosen_models_price(settings):
    settings(QP_MODEL="openai:gpt-6.1-terra", QP_PRICE="2,1,10", OPENAI_API_KEY="not-a-real-key")
    _, price = load_model()
    reply = AIMessage("", usage_metadata={"input_tokens": 1_000_000, "output_tokens": 100_000, "total_tokens": 1_100_000,
                                          "input_token_details": {"cache_read": 500_000}})
    assert cost_usd(reply, price) == pytest.approx(1.0 + 0.5 + 1.0)


def test_requests_can_be_slowed_to_fit_a_free_limit(settings):
    settings(GOOGLE_API_KEY="not-a-real-key", QP_REQUESTS_PER_MINUTE="6")
    assert load_model()[0].rate_limiter.requests_per_second == pytest.approx(0.1)


@pytest.fixture
def gemini(settings, monkeypatch):
    """A local stand-in for Google. It hangs up without a reply on the first `drops` requests, says it is
    busy on the first `busy`, then answers."""
    class Server(BaseHTTPRequestHandler):
        drops, busy, requests = 0, 0, 0

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            Server.requests += 1
            if Server.requests <= Server.drops:
                self.close_connection = True
                return
            if Server.requests <= Server.busy:
                self.send_error(503)
                return
            body = json.dumps({"candidates": [{"content": {"role": "model", "parts": [{"text": "OK"}]}, "finishReason": "STOP"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    # Not HTTPServer, which looks up its own name and can take 35 seconds.
    server = TCPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(model_module, "RETRY_WAITS_S", (0, 0))
    settings(GOOGLE_API_KEY="not-a-real-key", GOOGLE_GEMINI_BASE_URL=f"http://127.0.0.1:{server.server_address[1]}")
    yield Server
    server.shutdown()
    server.server_close()


def test_a_dropped_connection_is_tried_again(gemini):
    gemini.drops = 2
    assert ask(load_model()[0], "Reply with OK").text == "OK"
    assert gemini.requests == 3


def test_a_connection_that_keeps_dropping_gives_up(gemini):
    gemini.drops = 99
    with pytest.raises(Exception, match="disconnected"):
        ask(load_model()[0], "Reply with OK")
    assert gemini.requests == 3


def test_a_busy_provider_is_tried_again(gemini):
    gemini.busy = 2
    assert ask(load_model()[0], "Reply with OK").text == "OK"
    assert gemini.requests == 3
