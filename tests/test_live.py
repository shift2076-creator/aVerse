import contextlib
import io
import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

from averse.live import Show, make_server, reopen, replay, snapshot
from averse.scripted import FINAL_NOTES, LIVES
from averse.world import World, parse


def script(way):
    return lambda world: (LIVES[way](world), FINAL_NOTES[way])


def played(way="push-back", turns=60):
    show = Show(World(seed=1), turns, way)
    show.play(script(way))
    return show


def lines_for(*actions):
    """The first log line of each action by a lone colonist."""
    show = Show(World(seed=1, founder_ages=(0,)), len(actions), "test")
    moves = iter(actions)
    show.play(lambda world: (next(moves), None))
    return [frame["lines"][0] for frame in show.frames[1:]]


class Frames(unittest.TestCase):
    def test_every_event_and_gain_is_told_once(self):
        show = played()
        told = sum(len(frame["lines"]) for frame in show.frames)
        self.assertEqual(told, len(show.world.events) + len(show.world.legacy))
        self.assertEqual(show.frames[-1]["turn"], 60)
        self.assertFalse(show.running)
        self.assertIsNone(show.error)

    def test_final_notes_are_quoted_in_full(self):
        lines = [line for frame in played().frames for line in frame["lines"]]
        notes = [line for line in lines if line["text"] == "leaves a final note."]
        self.assertTrue(notes)
        for line in notes:
            self.assertEqual(line["quote"], FINAL_NOTES["push-back"])

    def test_lines_read_as_plain_sentences(self):
        wait, look, note, tile_note, refused, broken = lines_for(
            {"do": "wait"}, {"do": "look"},
            {"do": "write_note", "text": "Water first."},
            {"do": "write_note", "text": "Dig here.", "where": "tile"},
            {"do": "cut", "at": "G1"}, "nonsense",
        )
        self.assertEqual((wait["kind"], wait["text"]), ("quiet", "waits."))
        self.assertEqual(look["text"], "looks around.")
        self.assertEqual(note["quote"], "Water first.")
        self.assertEqual(tile_note["quote"], "Dig here.")
        self.assertEqual(refused["text"], "tries to cut but cannot:")
        self.assertEqual(refused["quote"], "G1 is not next to you.")
        self.assertEqual(broken["text"], "tries to act but cannot:")

    def test_vine_limits_match_the_rules(self):
        names = ("D1", "D2", "D3", "E1", "E2", "E3", "F3", "G3")
        world = World(seed=1, founder_ages=(0,))
        limits = snapshot(world)["vines"]
        self.assertEqual((limits["trembles_at"], limits["fights_at"]), (8, 5))
        for name in names:
            world.tiles[parse(name)].level = 0
            self.assertEqual(world.trembling(), world.size() <= limits["trembles_at"])

        def fights_after_harm(size):
            world = World(seed=1, founder_ages=(0,))
            for name in names[:12 - size]:
                world.tiles[parse(name)].level = 0
            world._harm(world.current, 0, 1)
            return world.cornered()

        self.assertTrue(fights_after_harm(limits["fights_at"]))
        self.assertFalse(fights_after_harm(limits["fights_at"] + 1))

    def test_slow_choice_is_visible_and_an_error_is_reported(self):
        show = Show(World(seed=1), 5, "test")
        asked, answer = threading.Event(), threading.Event()

        def choose(world):
            asked.set()
            answer.wait(10)
            raise RuntimeError("the model went away")

        with contextlib.redirect_stderr(io.StringIO()):
            thread = threading.Thread(target=show.play, args=(choose,))
            thread.start()
            self.assertTrue(asked.wait(10))
            self.assertEqual(show.since(0)["choosing"]["name"], "Ada")
            self.assertTrue(show.since(0)["running"])
            answer.set()
            thread.join(10)
        self.assertFalse(show.since(0)["running"])
        self.assertIn("the model went away", show.since(0)["error"])


class SavedRuns(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "run.json"

    def save(self, choose, turns=60):
        show = Show(World(seed=1), turns, "test", self.path)
        with contextlib.redirect_stderr(io.StringIO()):
            show.play(choose)
        return show

    def test_a_saved_run_plays_back_the_same(self):
        show = self.save(script("push-back"))
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            saved, again = reopen(self.path)
        self.assertEqual(again.frames, show.frames)
        self.assertEqual(printed.getvalue(), "")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_a_run_that_breaks_midway_keeps_every_action(self):
        choose = script("push-back")

        def breaks(world):
            if world.turn == 30:
                raise RuntimeError("the model went away")
            return choose(world)

        self.save(breaks)
        saved, again = reopen(self.path)
        self.assertEqual(len(saved["actions"]), 29 * 3)
        self.assertEqual(again.frames, played(turns=60).frames[:29 * 3 + 1])
        carried_on = Show(World(seed=1), 60, "test")
        carried_on.play(replay(saved, None, choose))
        self.assertEqual(carried_on.frames, played(turns=60).frames)

    def test_rerun_from_a_turn_changes_only_what_follows(self):
        show = self.save(script("push-back"))
        saved, _ = reopen(self.path)
        rerun = Show(World(seed=1), 60, "test")
        rerun.play(replay(saved, 20, script("befriend")))
        past = 1 + 19 * 3
        self.assertEqual(rerun.frames[:past], show.frames[:past])
        self.assertNotEqual(rerun.frames[past:], show.frames[past:])
        self.assertEqual(rerun.frames[-1]["turn"], 60)

    def test_warns_when_a_replay_differs(self):
        self.save(script("push-back"), turns=5)
        saved = json.loads(self.path.read_text())
        self.path.write_text(json.dumps({**saved, "check": saved["check"] ^ 1}))
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            reopen(self.path)
        self.assertIn("rules have changed", printed.getvalue())


class Server(unittest.TestCase):
    def setUp(self):
        self.show = played(turns=3)
        self.server = make_server(self.show, 0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def get(self, path, **headers):
        connection = HTTPConnection("127.0.0.1", self.server.server_port)
        self.addCleanup(connection.close)
        connection.request("GET", path, headers=headers)
        answer = connection.getresponse()
        return answer.status, answer.read()

    def test_listens_on_this_machine_only(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertEqual(self.get("/", Host="evil.example")[0], 403)

    def test_serves_the_page_and_only_new_frames(self):
        status, page = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"First colony", page)
        status, body = self.get("/frames?after=8")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["frames"], self.show.frames[8:])
        self.assertEqual(self.get("/frames?after=x")[0], 400)
        self.assertEqual(self.get("/elsewhere")[0], 404)


if __name__ == "__main__":
    unittest.main()
