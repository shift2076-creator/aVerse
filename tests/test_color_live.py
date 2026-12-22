import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

from averse.color.__main__ import PAGE, ColorShow, reopen, snapshot
from averse.color.scripted import choose
from averse.color.world import World
from averse.live import make_server

WAIT = {"do": "wait"}


def place(x, y, z):
    return (x + 4) * 81 + (y + 4) * 9 + z + 4


def played(turns=20, save_to=None):
    show = ColorShow(World(), turns, "test", save_to)
    show.play(choose)
    return show


class ColorFrames(unittest.TestCase):
    def test_the_grid_tells_empty_fading_and_safe_apart(self):
        world = World()
        self.assertEqual(snapshot(world)["grid"], "." * 729)
        colors = [(1, 0, 1), (1, 1, 1), (1, 2, 1)]
        world.lit = {**dict.fromkeys(colors, 1), (2, 0, 0): 1, (3, 0, 0): -14}
        world.act({"do": "join", "scheme": "monochrome",
                   "colors": [list(p) for p in colors]})
        grid = snapshot(world)["grid"]
        self.assertEqual({grid[place(*p)] for p in colors}, {"S"})
        self.assertEqual(grid[place(2, 0, 0)], "q")
        self.assertEqual(grid[place(3, 0, 0)], "b")

    def test_waiting_gets_a_frame_only_when_it_ends_a_turn(self):
        show = ColorShow(World(), 1, "test")
        show.play(lambda world: (WAIT,))
        self.assertEqual(len(show.frames), 2)
        self.assertEqual(show.frames[1]["lines"], [])
        self.assertEqual(show.frames[1]["colonists"][0]["zen"], 19)

    def test_the_run_ends_when_all_have_faded(self):
        show = ColorShow(World(), 99, "test")
        show.play(lambda world: (WAIT,))
        self.assertIsNone(show.error)
        self.assertFalse(show.running)
        self.assertEqual(show.frames[-1]["colonists"], [])

    def test_a_saved_run_plays_back_the_same(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "run.json"
            show = played(save_to=path)
            self.assertEqual(reopen(path).frames, show.frames)
            path.write_text('{"seed": 1}')
            self.assertRaises(ValueError, reopen, path)

    def test_serves_the_color_page_and_frames_the_browser_can_read(self):
        show = played(40)
        server = make_server(show, 0, PAGE)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def get(path):
            connection = HTTPConnection("127.0.0.1", server.server_port)
            self.addCleanup(connection.close)
            connection.request("GET", path)
            return connection.getresponse().read()

        self.assertEqual(get("/"), PAGE.read_bytes())
        self.assertNotIn(b"https://", PAGE.read_bytes())  # works offline
        body = get("/frames?after=0")
        self.assertNotIn(b"Infinity", body)  # not JSON, though Python allows it
        self.assertEqual(json.loads(body)["frames"], show.frames)


if __name__ == "__main__":
    unittest.main()
