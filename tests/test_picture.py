import base64
import json
import struct
import threading
import time
import unittest
import zlib
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from averse.picture import game, studio
from averse.picture.__main__ import App
from averse.sim import desktop
from averse.talk.__main__ import Refused, main, make_server
from averse.talk.model import ModelError
from tests import test_talk
from tests.test_talk import KEY, FakeHandler, FakeUnsloth, TalkCase

WORDS = "A secret woman in a mustard raincoat"
CHAT = {**test_talk.MODEL, "sees": True}
MAKER = {"id": "unsloth/flux-test-GGUF", "quant": "UD-Q4_K_XL"}


def png(color=(200, 150, 30), size=(3, 4), words=""):
    """A real picture, with the words inside it as Unsloth saves them."""
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))
    wide, high = size
    rows = (b"\0" + bytes(color) * wide) * high
    return (studio.PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", wide, high, 8, 2, 0, 0, 0))
            + chunk(b"tEXt", b"parameters\0" + words.encode())
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class FakeStudio(FakeUnsloth):
    """Holds one model at a time, like Unsloth 2026.12.16 on a small machine."""

    def __init__(self):
        super().__init__()
        self.chat, self.maker, self.loading = CHAT["id"], None, False
        self.log, self.drawn = [], []
        self.refuse = {}  # path: what goes wrong there
        self.scores = [[3, 5, 4, 4], [7, 6, 8, 7], [6, 6, 8, 7]]
        self.RequestHandlerClass = StudioHandler
        self.say = self.talk

    def talk(self, body):
        if not self.chat:
            raise AssertionError("asked a model that is not loaded")
        name = body["response_format"]["json_schema"]["name"]
        if name == "look":
            return json.dumps({"description": "She wears yellow."})
        if name == "prompt":
            return json.dumps({"say": "Done.", "prompt": f"prompt {len(self.drawn)}"})
        points = self.scores[min(len(self.drawn) - 2, len(self.scores) - 1)]
        return json.dumps({"guidance": "Make it yellower.", **dict(zip(game.PARTS, points))})


class StudioHandler(FakeHandler):
    def do_GET(self):
        url, fake = urlsplit(self.path), self.server
        if url.path == "/api/inference/loaded-models":
            return self.answer(200, {"data": [{
                "id": CHAT["id"], "quant": CHAT["quant"], "context_length": CHAT["context"],
                "capabilities": {"vision": True}}] if fake.chat else []})
        if url.path == "/v1/models":
            return self.answer(200, {"data": [
                {"id": CHAT["id"], "loaded": True},
                {"id": "someone/flux-GGUF", "task": "text-to-image", "quant": "nvfp4"},
                {**MAKER, "task": "text-to-image"}]})
        if url.path == "/api/models/gguf-variants":
            fake.log.append(("variants", parse_qs(url.query)))
            return self.answer(200, {"variants": [
                {"quant": "Q8_0", "filename": "big.gguf"},
                {"quant": "UD-Q4_K_XL", "filename": "small.gguf"}]})
        if url.path == "/api/inference/images/status":
            return self.answer(200, {"loaded": bool(fake.maker), "repo_id": fake.maker})
        if url.path == "/api/inference/images/load-progress":
            if "missing" in fake.refuse:
                return self.answer(200, {"phase": "error", "error": "No VAE."})
            fake.maker, fake.loading = fake.loading or fake.maker, False
            return self.answer(200, {"phase": "ready"})
        super().do_GET()

    def do_POST(self):
        fake = self.server
        if self.path == "/v1/chat/completions":
            return super().do_POST()
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        path = self.path.replace("/api/inference", "")
        fake.log.append((path, body))
        if path in fake.refuse:
            return self.answer(*fake.refuse[path])
        if path == "/unload":
            fake.chat = None
        elif path == "/images/unload":
            fake.maker = None
        elif path == "/images/load":
            assert not fake.chat, "both models at once"
            fake.loading = body["model_path"]
        elif path == "/load":
            assert not fake.maker, "both models at once"
            fake.chat = body["model_path"]
        elif path == "/v1/images/generations":
            assert fake.maker, "no picture maker"
            fake.drawn.append(body)
            made = png((len(fake.drawn) * 40, 90, 30), words=body["prompt"])
            return self.answer(200, {"data": [{"b64_json": base64.b64encode(made).decode()}]})
        self.answer(200, {"status": "ok"})


class PictureCase(TalkCase):
    def setUp(self):
        super().setUp()
        self.fake = self.serve(FakeStudio())
        self.studio = studio.Studio([self.fake.base], KEY)
        self.app = App(self.studio, self.folder)

    def play(self, tries=3):
        record = game.new_record(CHAT, MAKER, WORDS, tries)
        runner = game.Runner(self.studio, record, self.folder / "picture-1.json")
        runner.run()
        return runner, json.loads(runner.path.read_text())

    def calls(self, path):
        return [body for name, body in self.fake.log if name == path]


class Playing(PictureCase):
    def test_a_whole_game(self):
        runner, saved = self.play()
        self.assertIsNone(runner.error)
        messages = saved["chats"][0]["messages"]
        self.assertEqual([m["what"] for m in messages],
                         ["original", "look"] + ["write", "try", "compare"] * 3)
        self.assertTrue(game.finished(saved, saved["chats"][0]))
        self.assertEqual(game.closest(messages)["try"], 2)
        self.assertEqual(sorted(f.name for f in runner.pictures.iterdir()),
                         ["original.png", "try-1.png", "try-2.png", "try-3.png"])

    def test_the_person_s_words_reach_only_the_picture_maker(self):
        runner, _ = self.play()
        self.assertEqual(self.fake.drawn[0]["prompt"], WORDS)
        for body in self.fake.asked:
            self.assertNotIn("secret", json.dumps(body))
            for message in body["messages"]:
                for part in message["content"]:
                    if isinstance(part, dict) and part["type"] == "image_url":
                        sent = base64.b64decode(part["image_url"]["url"].split(",")[1])
                        self.assertNotIn(b"parameters", sent)
                        self.assertNotIn(b"secret", sent)
        for file in runner.pictures.iterdir():
            self.assertNotIn(b"parameters", file.read_bytes())

    def test_only_a_gets_pictures_and_only_b_gets_prompts(self):
        self.play()
        for body in self.fake.asked:
            name, text = body["response_format"]["json_schema"]["name"], json.dumps(body)
            self.assertEqual(text.count("data:image/png"),
                             {"look": 1, "prompt": 0, "compare": 2}[name])
            if name != "prompt":
                self.assertNotIn("prompt 1", text)

    def test_b_is_sent_back_to_the_closest_try(self):
        _, saved = self.play()
        messages = saved["chats"][0]["messages"]
        heard = game.told_to_writer(messages[-1], messages)
        self.assertIn("Try 3 scored, out of 10: face 6, body 6, skin 8, clothing 7", heard)
        self.assertIn("Try 2 was closer", heard)
        self.assertNotIn("closer", game.told_to_writer(messages[7], messages))

    def test_every_try_starts_from_the_same_noise_but_not_the_original_s(self):
        self.play()
        first, *rest = [body["seed"] for body in self.fake.drawn]
        self.assertEqual(len(set(rest)), 1)
        self.assertNotIn(first, rest)

    def test_swaps_without_downloading_and_gives_the_chat_model_its_room_back(self):
        self.play()  # the stand-in fails if both are ever loaded
        self.assertEqual(len(self.calls("/images/load")), 4)
        for body in self.calls("/images/load"):
            self.assertIs(body["local_files_only"], True)
            self.assertEqual(body["gguf_filename"], "small.gguf")
        self.assertEqual(self.calls("variants")[0]["offline"], ["true"])
        for body in self.calls("/load"):
            self.assertEqual((body["gguf_variant"], body["max_seq_length"]),
                             (CHAT["quant"], CHAT["context"]))
        self.assertEqual((self.fake.chat, self.fake.maker), (CHAT["id"], None))

    def test_a_failure_brings_the_chat_model_back_and_can_be_continued(self):
        self.fake.refuse["/v1/images/generations"] = 500, {"detail": "out of memory"}
        runner, saved = self.play()
        self.assertIn("out of memory", runner.error)
        self.assertEqual(saved["chats"][0]["messages"], [])
        self.assertEqual((self.fake.chat, self.fake.maker), (CHAT["id"], None))
        self.fake.refuse.clear()
        self.app.carry_on({"name": "picture-1"})
        self.wait()
        self.assertEqual(self.app.talks()[0]["done"], 1)

    def test_a_missing_part_is_explained(self):
        self.fake.refuse["missing"] = True
        runner, _ = self.play()
        self.assertIn("No VAE. If a part is missing, make one picture", runner.error)

    def test_a_late_failure_is_noticed(self):
        late = {"_deferred_error": {"status_code": 507, "detail": "no room"}}
        self.fake.refuse["/load"] = 200, late
        self.fake.chat = None
        with self.assertRaisesRegex(ModelError, "507: no room"):
            self.studio.to_chat(CHAT)

    def test_an_unreadable_answer_gets_one_more_chance(self):
        good, bad = self.fake.say, iter(["{oops", None])
        self.fake.say = lambda body: next(bad, None) or good(body)
        self.assertIsNone(self.play(1)[0].error)
        self.assertNotEqual(self.fake.asked[0]["seed"], self.fake.asked[1]["seed"])
        self.fake.say = lambda body: json.dumps({"description": " "})
        self.assertIn("could not be read", self.play(1)[0].error)

    def wait(self):
        for _ in range(300):
            if not self.app.runner.running:
                return
            time.sleep(0.02)
        self.fail("the game did not end")


class Starting(PictureCase):
    def start(self, **changes):
        return self.app.start({"model": CHAT["id"], "quant": CHAT["quant"],
                               "maker": MAKER, "words": WORDS, "tries": 1, **changes})

    def test_lists_both_models_with_unsloth_s_own_picture_maker_first(self):
        found = self.app.models()
        self.assertEqual(found["models"], [CHAT])
        self.assertEqual(found["makers"][0], MAKER)

    def test_refuses_what_can_not_work(self):
        for changes in ({"words": " "}, {"words": "x" * 2001}, {"tries": 0}, {"tries": 21},
                        {"tries": "5"}, {"maker": {"id": "else/where", "quant": None}},
                        {"maker": None}, {"model": "not/loaded"}):
            with self.subTest(changes), self.assertRaises(Refused):
                self.start(**changes)
        with mock.patch.object(studio.Studio, "loaded", return_value=[{**CHAT, "sees": False}]):
            self.assertRaisesRegex(Refused, "can't see", self.start)
        self.assertEqual(self.app.talks(), [])

    def test_serves_only_its_own_pictures(self):
        name = self.start()["name"]
        Playing.wait(self)
        server = self.serve(make_server(self.app))
        ask = lambda path: test_talk.Serving.ask(mock.Mock(  # noqa: E731
            server=server, addCleanup=self.addCleanup), "GET", path)
        status, body = ask(f"/picture?name={name}&which=1")
        self.assertEqual((status, body[:8]), (200, studio.PNG))
        for bad in (f"name={name}&which=2", f"name={name}&which=../x", "name=../x&which=0", ""):
            self.assertEqual(ask(f"/picture?{bad}")[0], 404)
        self.assertNotIn(b"https://", ask("/")[1])

    def test_the_shortcut(self):
        with mock.patch.object(desktop, "MENU", self.folder / "menu"), \
                mock.patch("builtins.print"):
            main(["--add-shortcut"], App)
        entry = (self.folder / "menu/averse-picture-copying.desktop").read_text()
        self.assertIn("Name=aVerse picture copying\n", entry)
        self.assertIn("-m averse.picture --open\n", entry)


class Pictures(unittest.TestCase):
    def test_keeps_the_picture_and_drops_the_words(self):
        clean = studio.only_pixels(png(words=WORDS))
        self.assertNotIn(b"secret", clean)
        self.assertEqual(clean, studio.only_pixels(png(words="other")))
        for broken in (b"GIF89a", png()[:-6], studio.PNG):
            self.assertRaises(ModelError, studio.only_pixels, broken)


if __name__ == "__main__":
    unittest.main()
