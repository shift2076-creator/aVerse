import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from averse.sim import desktop
from averse.talk import __main__ as app_module
from averse.talk import model, talk
from averse.talk.__main__ import PAGE, App, close_when_idle, main, make_server

KEY = "sk-unsloth-test"
MODEL = {"id": "unsloth/Test-GGUF", "quant": "UD-Q4_K_XL", "context": 49152}


class FakeUnsloth(ThreadingHTTPServer):
    """Answers like Unsloth 2026.12.16, as read from its source."""

    def __init__(self):
        self.asked, self.loaded = [], True
        self.say = lambda body: f"reply {len(self.asked)}"
        self.finish = "stop"
        super().__init__(("127.0.0.1", 0), FakeHandler)
        self.base = f"http://127.0.0.1:{self.server_port}"


class FakeHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/health":
            return self.answer(200, {"service": "Unsloth UI Backend"})
        if self.headers.get("Authorization") != f"Bearer {KEY}":
            return self.answer(401, {"detail": "Invalid API key"})
        rows = [
            {"id": MODEL["id"], "quant": MODEL["quant"], "context_length": 49152},
            {"id": "a-voice", "task": "text-to-speech"},
        ]
        self.answer(200, {"data": rows if self.server.loaded else []})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.asked.append(body)
        text = self.server.say(body)
        if text is None:
            return self.answer(400, {"error": {"message": "context is full"}})
        self.answer(200, {
            "choices": [{"message": {"content": text},
                         "finish_reason": self.server.finish}],
            "usage": {"completion_tokens": 3}})

    def answer(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class TalkCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.fake = self.serve(FakeUnsloth())
        self.unsloth = model.Unsloth([self.fake.base], KEY)
        self.app = App(self.unsloth, self.folder)

    def serve(self, server):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def held(self, chats=1, turns=4):
        """Hold a talk to its end and return what was saved."""
        record = talk.new_record(MODEL, chats, turns)
        runner = talk.Runner(self.unsloth, record, self.folder / "talk-1.json")
        runner.run()
        return runner, json.loads(runner.path.read_text())


class Talking(TalkCase):
    def test_each_agent_sees_its_own_words_as_its_own(self):
        _, saved = self.held()
        self.assertEqual([m["by"] for m in saved["chats"][0]["messages"]], list("ABAB"))
        system = {"role": "system", "content": talk.PROMPT}
        self.assertEqual(self.fake.asked[2]["messages"], [
            system, {"role": "user", "content": talk.OPENING},
            {"role": "assistant", "content": "reply 1"},
            {"role": "user", "content": "reply 2"}])
        self.assertEqual(self.fake.asked[3]["messages"], [
            system, {"role": "user", "content": "reply 1"},
            {"role": "assistant", "content": "reply 2"},
            {"role": "user", "content": "reply 3"}])

    def test_every_request_has_the_same_settings_and_its_own_seed(self):
        self.held(chats=2)
        for body in self.fake.asked:
            self.assertEqual({k: body[k] for k in talk.SETTINGS}, talk.SETTINGS)
            self.assertIs(body["enable_thinking"], False)
            self.assertIs(body["enable_tools"], False)
        self.assertEqual(len({body["seed"] for body in self.fake.asked}), 8)

    def test_chats_do_not_leak_into_each_other(self):
        self.held(chats=2)
        self.assertEqual(self.fake.asked[4]["messages"], self.fake.asked[0]["messages"])

    def test_a_reply_at_the_longest_length_is_marked(self):
        self.fake.finish = "length"
        _, saved = self.held(turns=2)
        self.assertTrue(saved["chats"][0]["messages"][0]["cut"])

    def test_silence_ends_only_that_chat(self):
        self.fake.say = lambda body: "" if len(self.fake.asked) == 2 else "words"
        _, saved = self.held(chats=2)
        self.assertEqual([len(c["messages"]) for c in saved["chats"]], [1, 4])
        self.assertIn("B said nothing", saved["chats"][0]["ended"])

    def test_a_failure_keeps_what_was_said_and_can_be_continued(self):
        self.fake.say = lambda body: "words" if len(self.fake.asked) < 3 else None
        runner, saved = self.held()
        self.assertIn("context is full", runner.error)
        self.assertEqual(len(saved["chats"][0]["messages"]), 2)
        self.fake.say = lambda body: "more"
        self.app.carry_on({"name": "talk-1"})
        self.wait()
        said = [m["text"] for m in self.app.load("talk-1")[0]["chats"][0]["messages"]]
        self.assertEqual(said, ["words", "words", "more", "more"])

    def wait(self):
        for _ in range(200):
            if not self.app.runner.running:
                return
            time.sleep(0.02)
        self.fail("the talk did not end")


class Asking(TalkCase):
    def test_finds_only_loaded_chat_models(self):
        self.assertEqual(self.app.models(), {"models": [MODEL], "need": None})
        self.fake.loaded = False
        self.assertEqual(self.app.models()["models"], [])
        with self.assertRaisesRegex(app_module.Refused, "Load unsloth/Test-GGUF UD-Q4"):
            self.start()

    def test_says_when_the_key_or_the_server_is_missing(self):
        self.unsloth.key = ""
        self.assertEqual(self.app.models()["need"], "key")
        self.unsloth.places = ["http://127.0.0.1:1"]
        self.assertEqual(self.app.models()["need"], "server")

    def test_a_key_is_kept_only_if_it_works_and_only_for_this_user(self):
        file = self.folder / "config/key"
        with mock.patch.object(model, "save_key") as save:
            self.assertRaises(app_module.Refused, self.app.use_key, {"key": "wrong"})
            self.assertRaises(app_module.Refused, self.app.use_key, {"key": "a\nb"})
            save.assert_not_called()
            self.assertEqual(self.unsloth.key, KEY)
        model.save_key(KEY, file)
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        with mock.patch.dict(os.environ, {"UNSLOTH_API_KEY": ""}):
            self.assertEqual(model.read_key(file), KEY)

    def start(self, **changes):
        return self.app.start({"model": MODEL["id"], "quant": MODEL["quant"],
                               "chats": 1, "turns": 2, **changes})

    def test_refuses_a_talk_that_could_outgrow_the_model(self):
        with self.assertRaisesRegex(app_module.Refused, "larger context length"):
            self.start(turns=200)
        self.assertRaises(app_module.Refused, self.start, chats=0)
        self.assertRaises(app_module.Refused, self.start, turns="30")
        self.assertEqual(self.app.talks(), [])

    def test_one_talk_at_a_time_and_stop_lets_the_message_finish(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        self.fake.say = lambda body: gate.wait(5) and "words"
        self.start()
        self.assertRaisesRegex(app_module.Refused, "still running", self.start)
        self.app.stop({})
        gate.set()
        Talking.wait(self)
        self.assertEqual(self.app.state()["now"]["said"], 1)


class Serving(TalkCase):
    def setUp(self):
        super().setUp()
        self.server = self.serve(make_server(self.app, 0))

    def ask(self, method, path, body=None, **headers):
        connection = HTTPConnection("127.0.0.1", self.server.server_port)
        self.addCleanup(connection.close)
        connection.request(method, path, body, headers)
        reply = connection.getresponse()
        return reply.status, reply.read()

    def test_serves_a_page_that_works_offline(self):
        self.assertEqual(self.ask("GET", "/"), (200, PAGE.read_bytes()))
        self.assertNotIn(b"https://", PAGE.read_bytes())
        self.assertIn(talk.PROMPT, PAGE.read_text())  # the setup shows the real words

    def test_never_sends_the_key_to_the_page(self):
        for path in ("/state", "/models"):
            self.assertNotIn(KEY.encode(), self.ask("GET", path)[1])

    def test_other_websites_and_other_files_are_refused(self):
        json_type = {"Content-Type": "application/json"}
        self.assertEqual(self.ask("GET", "/state", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/stop", "{}")[0], 403)
        self.assertEqual(self.ask("POST", "/stop", "{}", Origin="http://evil.example",
                                  **json_type)[0], 403)
        self.assertEqual(self.ask("POST", "/stop", "{}", **json_type)[0], 200)
        self.assertEqual(self.ask("GET", "/talk?name=../secret")[0], 409)

    def test_closes_by_itself_only_when_unused(self):
        ended = threading.Thread(
            target=close_when_idle, args=(self.app, self.server, 0.3, 0.02), daemon=True)
        self.app.runner = mock.Mock(running=True)
        ended.start()
        ended.join(0.6)
        self.assertTrue(ended.is_alive())
        self.app.runner.running = False
        ended.join(3)
        self.assertFalse(ended.is_alive())

    def test_the_shortcut_starts_this_and_leaves_the_sim_report_alone(self):
        with mock.patch.object(desktop, "MENU", self.folder / "menu"), \
                mock.patch("builtins.print"):
            main(["--add-shortcut"])
        [entry] = (self.folder / "menu").iterdir()
        self.assertIn("Name=aVerse free talk\n", entry.read_text())
        self.assertIn("-m averse.talk --open\n", entry.read_text())


class Opening(unittest.TestCase):
    """Real programs, started the way the start menu starts them."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.opened = self.folder / "opened"
        browser = self.folder / "xdg-open"
        browser.write_text(f'#!/bin/sh\necho "$1" >> "{self.opened}"\n')
        browser.chmod(0o755)

    def start(self, module="averse.talk"):
        program = subprocess.Popen(
            [sys.executable, "-m", module, "--open"], cwd=desktop.HOME,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
            env={**os.environ, "XDG_RUNTIME_DIR": str(self.folder),
                 "PATH": f"{self.folder}:{os.environ['PATH']}"})
        self.addCleanup(program.stderr.close)
        self.addCleanup(program.wait)
        self.addCleanup(program.kill)
        return program

    def addresses(self, count):
        for _ in range(400):
            found = self.opened.read_text().split() if self.opened.exists() else []
            if len(found) >= count:
                return found
            time.sleep(0.05)
        self.fail(f"the browser was opened {len(found)} times, not {count}")

    def test_opens_while_other_programs_hold_the_old_ports(self):
        for port in (8765, 8766, 8767):
            other = socket.socket()
            self.addCleanup(other.close)
            try:
                other.bind(("127.0.0.1", port))
                other.listen()
            except OSError:
                pass  # held by something else already, which is the point
        for count, module in enumerate(("averse.talk", "averse.universe"), 1):
            program = self.start(module)
            address = self.addresses(count)[-1]
            self.assertEqual(app_module.ask_open(address, "/state")["talks"].__class__,
                             list)
            self.assertIsNone(program.poll())

    def test_a_second_start_opens_the_one_already_running(self):
        self.start()
        [first] = self.addresses(1)
        self.assertEqual(self.start().wait(10), 0)
        self.assertEqual(self.addresses(2), [first, first])

    def test_two_quick_clicks_open_one_program(self):
        self.start(), self.start()
        self.assertEqual(len(set(self.addresses(2))), 1)

    def test_a_crash_leaves_nothing_in_the_way(self):
        crashed = self.start()
        self.addresses(1)
        crashed.kill()
        crashed.wait()
        again = self.start()
        self.assertIsNotNone(app_module.ask_open(self.addresses(2)[-1], "/state"))
        self.assertIsNone(again.poll())

    def test_a_stuck_one_does_not_keep_the_app_shut(self):
        stuck = self.start()
        [first] = self.addresses(1)
        stuck.send_signal(signal.SIGSTOP)
        self.start()
        self.assertNotEqual(self.addresses(2)[-1], first)

    def test_one_from_before_an_update_makes_way(self):
        old = self.start()
        [first] = self.addresses(1)
        with mock.patch.object(app_module, "VERSION", 1):
            held, address = app_module.claim(self.folder / "averse/talk")
        self.assertIsNone(address)
        held.close()
        self.assertEqual(old.wait(10), 0)


if __name__ == "__main__":
    unittest.main()
