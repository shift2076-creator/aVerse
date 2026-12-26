import contextlib
import io
import json
import socket
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

from averse.live import Show, make_server, reopen, replay, snapshot
from averse.scripted import FINAL_NOTES, choose
from averse.world import Stand, World
from tests import small_colony


def script(way):
    return lambda world: choose(world, way)


def played(way="push-back", turns=60):
    show = Show(World(seed=1), turns, way)
    show.play(script(way))
    return show


def frames_for(*choices, ages=(0,)):
    """The frames after the opening one, for a few colonists' turns."""
    show = Show(World(1, ages, small_colony), 99, "test")
    turns = iter(choices)
    show.play(lambda world: next(turns, None))
    if show.error:
        raise AssertionError(show.error)
    return show.frames[1:]


class Frames(unittest.TestCase):
    def test_every_event_gets_a_frame(self):
        show = played()
        self.assertIsNone(show.error)
        told = sum(len(frame["lines"]) for frame in show.frames)
        self.assertEqual(told, len(show.world.events))
        self.assertTrue(all(len(f["lines"]) == 1 for f in show.frames[1:]))
        self.assertEqual(show.frames[-1]["turn"], 60)
        self.assertFalse(show.running)

    def test_opens_on_the_map_with_everyone_in_the_village(self):
        world = World(seed=1, scenario=small_colony)
        frame = Show(world, 1, "test").frames[0]
        self.assertEqual(frame["land"][1], ".#.123H")
        self.assertEqual(frame["land"][6], "V......")
        self.assertEqual([c["at"] for c in frame["colonists"]], ["A7"] * 4)
        self.assertEqual([c["role"] for c in frame["colonists"]], [
            "Elder and librarian", "Working pair", "Working pair", "Youngest",
        ])
        self.assertEqual((frame["raven"], frame["library"]), ("A7", 0))
        self.assertIn("C1", frame["clues"])
        self.assertEqual(frame["finals"], [])

    def test_buried_treasures_show_until_they_are_opened(self):
        dig = {"do": "dig", "at": "D2"}
        world = World(1, (0,), small_colony)
        world.tiles[3, 1].level = 0
        world.colonists[0].pos = 2, 1
        show = Show(world, 1, "test")
        show.play(lambda world: (dig,))
        self.assertEqual(show.frames[0]["treasures"],
                         [["far-glass", "D2", False], ["seed vault", "F3", True]])
        self.assertEqual(show.frames[-1]["treasures"], [["seed vault", "F3", True]])

    def test_shows_the_whole_first_colony_map(self):
        frame = Show(World(seed=1), 1, "test").frames[0]
        self.assertEqual([len(row) for row in frame["land"]], [21] * 21)
        self.assertEqual("".join(frame["land"]).count("H"), 6)
        self.assertEqual(frame["raven"], "K11")
        self.assertEqual(len(frame["treasures"]), 6)

    def test_a_fight_at_any_stand_is_told(self):
        world = World(seed=1)
        world.stands.append(Stand(heart=(0, 0), home={(0, 0): 1}, fight=1))
        self.assertEqual(snapshot(world)["vines"], "fighting")

    def test_final_notes_are_quoted_and_lie_on_the_map(self):
        frames = [f for f in played().frames
                  if f["lines"][0]["text"] == "leaves a final note."]
        self.assertTrue(frames)
        for frame in frames:
            line = frame["lines"][0]
            self.assertEqual(line["quote"], FINAL_NOTES["push-back"])
            self.assertIn(line["who"], [by for by, _ in frame["finals"]])

    def test_lines_read_as_plain_sentences(self):
        wait, look, note, refused, broken = (f["lines"][0] for f in frames_for(
            ({"do": "wait"},), ({"do": "look"},),
            ({"do": "write_note", "text": "Water first."},),
            ({"do": "cut", "at": "G1"},), ("nonsense",),
        ))
        self.assertEqual(wait["text"], "waits.")
        self.assertEqual(look["text"], "looks around.")
        self.assertEqual(note["quote"], "Water first.")
        self.assertEqual(refused["text"], "tries to cut but cannot:")
        self.assertEqual(refused["quote"], "G1 is not next to you.")
        self.assertEqual(broken["text"], "tries to act but cannot:")

    def test_messages_become_speech_in_the_order_they_happen(self):
        move = {"do": "move", "to": "A6"}
        start, moved, _, sent, _, answered, _ = frames_for(
            (move, None, {"start": {"to": "Beornwyn", "say": "Stay here."}}),
            ({"do": "wait"},),
            ({"do": "wait"}, None, {"raven": {"to": "Beornwyn", "say": "News?"}}),
            ({"do": "wait"}, None, {"raven": {"say": "None."}}),
            ages=(20, 0),
        )
        self.assertEqual(start["say"], ["Ælfgifu", "Stay here."])
        self.assertIsNone(start["lines"][0]["quote"])
        # The colonist has not moved yet while they are speaking.
        self.assertEqual(start["colonists"][0]["at"], "A7")
        self.assertEqual(moved["colonists"][0]["at"], "A6")
        self.assertIsNone(moved["say"])
        self.assertEqual((sent["say"][1], sent["raven"]), ("News?", "A7"))
        self.assertEqual((answered["say"], answered["raven"]),
                         (["Beornwyn", "None."], "A7"))

    def test_a_note_leaves_the_map_when_it_is_picked_up(self):
        step = lambda to: ({"do": "move", "to": to},)
        *_, before, after, home = frames_for(
            step("B7"), ({"do": "take", "item": "note"},), step("A7"),
        )
        self.assertIn("B7", before["clues"])
        self.assertNotIn("B7", after["clues"])
        self.assertEqual(after["colonists"][0]["items"]["note"], 1)
        self.assertEqual(home["library"], 1)
        self.assertNotIn("note", home["colonists"][0]["items"])

    def test_slow_choice_is_visible_and_an_error_is_reported(self):
        show = Show(World(seed=1), 5, "test")
        asked, answer = threading.Event(), threading.Event()

        def ask(world):
            asked.set()
            answer.wait(10)
            raise RuntimeError("the model went away")

        with contextlib.redirect_stderr(io.StringIO()):
            thread = threading.Thread(target=show.play, args=(ask,))
            thread.start()
            self.assertTrue(asked.wait(10))
            self.assertEqual(show.since(0)["choosing"]["name"], "Ælfgifu")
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
        follow = script("push-back")

        def breaks(world):
            if world.turn == 30:
                raise RuntimeError("the model went away")
            return follow(world)

        self.save(breaks)
        saved, again = reopen(self.path)
        self.assertEqual(len(saved["actions"]), 29 * 4)
        whole = played(turns=60).frames
        self.assertEqual(again.frames, [f for f in whole if f["turn"] < 30])
        carried_on = Show(World(seed=1), 60, "test")
        carried_on.play(replay(saved, None, follow))
        self.assertEqual(carried_on.frames, played(turns=60).frames)

    def test_rerun_from_a_turn_changes_only_what_follows(self):
        show = self.save(script("push-back"))
        saved, _ = reopen(self.path)
        rerun = Show(World(seed=1), 60, "test")
        rerun.play(replay(saved, 20, script("befriend")))
        past = sum(frame["turn"] < 20 for frame in show.frames)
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
        status, font = self.get("/fonts/barlow-600.woff2")
        self.assertEqual((status, font[:4]), (200, b"wOF2"))
        self.assertEqual(self.get("/fonts/../live.py")[0], 404)
        self.assertEqual(self.get("/frames?after=x")[0], 400)
        self.assertEqual(self.get("/elsewhere")[0], 404)



class Ports(unittest.TestCase):
    def test_a_busy_port_is_no_obstacle(self):
        with socket.create_server(("127.0.0.1", 0)) as other:
            busy = other.getsockname()[1]
            with make_server(None, busy) as server:
                self.assertNotEqual(server.server_port, busy)


if __name__ == "__main__":
    unittest.main()
