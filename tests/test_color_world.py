import json
import unittest

from averse.color.scripted import choose
from averse.color.world import HOME, NAMES, World, between, degrees_off, hue

WAIT = {"do": "wait"}
STACK = [(1, 0, 1), (1, 1, 1), (1, 2, 1)]
NEIGHBORS = [(3, 1, 0), (3, 1, 2), (2, 1, 3)]
TRIANGLE = [(3, 1, 0), (-2, 2, 3), (-2, -1, -3)]
CROSS = [(3, 0, 0), (0, 0, 3), (-3, 0, 0), (0, 0, -3)]


def move(*pos):
    return {"do": "move", "to": list(pos)}


def join(scheme, colors):
    return {"do": "join", "scheme": scheme, "colors": [list(p) for p in colors]}


def lit(*colors):
    """A world where these colors were revealed this turn."""
    world = World()
    world.lit = dict.fromkeys(colors, 1)
    return world


def rest(world, turns=1):
    """Everyone waits until this many turns have ended."""
    last = world.turn + turns
    while world.turn < last and world.colonists:
        world.act(WAIT)


class Hues(unittest.TestCase):
    def test_direction_sets_the_hue(self):
        self.assertEqual([hue(p) for p in CROSS], [0, 90, 180, 270])
        self.assertEqual(hue((2, 4, 2)), hue((1, -3, 1)))
        self.assertIsNone(hue((0, 3, 0)))

    def test_each_scheme_fits_its_own_colors_only(self):
        fits = {"monochrome": STACK, "adjacent": NEIGHBORS, "triadic": TRIANGLE}
        for kind in fits:
            for name, colors in fits.items():
                with self.subTest(kind=kind, colors=name):
                    self.assertEqual(degrees_off(colors, kind) <= 15, kind == name)
        self.assertAlmostEqual(degrees_off(CROSS, "tetradic"), 0)

    def test_hues_on_both_sides_of_zero_are_close(self):
        self.assertLess(degrees_off([(4, 0, 1), (4, 1, 0), (4, 0, -1)], "monochrome"), 15)


class Moving(unittest.TestCase):
    def test_a_step_into_the_empty_costs_zen_and_a_known_color_does_not(self):
        world = World()
        first, second = world.colonists[:2]
        self.assertTrue(world.act(move(1, 0, 0))["ok"])
        self.assertTrue(world.act(move(1, 0, 0))["ok"])
        self.assertEqual((first.zen, second.zen), (19, 20))

    def test_only_the_six_squares_beside_you_can_be_reached(self):
        for to in ([1, 1, 0], [0, 0, 0], [2, 0, 0], [5, 0, 0], [1, 0], "up", [True, 0, 0]):
            with self.subTest(to=to):
                world = World()
                self.assertFalse(world.act({"do": "move", "to": to})["ok"])
                self.assertEqual(world.colonists[0].pos, HOME)

    def test_a_color_left_alone_fades_after_16_turns(self):
        world = World()
        world.act(move(1, 0, 0))
        rest(world)
        world.act(move(0, 0, 0))
        rest(world, 15)
        self.assertEqual(world.turn, 17)
        self.assertIn((1, 0, 0), world.lit)
        rest(world)
        self.assertNotIn((1, 0, 0), world.lit)

    def test_a_color_does_not_fade_under_a_colonist(self):
        world = World()
        world.act(move(1, 0, 0))
        rest(world, 18)
        self.assertIn((1, 0, 0), world.lit)


class Joining(unittest.TestCase):
    def test_pays_everyone_and_holds_for_its_time(self):
        cases = (("monochrome", STACK, 1, 15), ("adjacent", NEIGHBORS, 2, 30),
                 ("triadic", TRIANGLE, 3, 60))
        for kind, colors, pay, holds in cases:
            with self.subTest(kind=kind):
                world = lit(*colors)
                other = world.colonists[1]
                self.assertTrue(world.act(join(kind, colors))["ok"])
                self.assertEqual(world.colonists[0].zen, 18)
                rest(world, holds)
                self.assertEqual(other.zen, 20 + holds * (pay - 1))
                self.assertFalse(world.schemes)
                self.assertLessEqual(set(colors), set(world.lit))
                rest(world)
                self.assertEqual(other.zen, 20 + holds * (pay - 1) - 1)

    def test_a_tetradic_scheme_stands_for_good(self):
        world = lit(*CROSS)
        world.act(join("tetradic", CROSS))
        rest(world, 200)
        self.assertEqual(world.colonists[1].zen, 20 + 200 * 3)
        self.assertLessEqual(set(CROSS), set(world.lit))

    def test_only_the_best_scheme_pays(self):
        world = lit(*STACK, *NEIGHBORS)
        world.act(join("monochrome", STACK))
        world.act(join("adjacent", NEIGHBORS))
        self.assertEqual(world.income, 2)

    def test_hues_that_do_not_fit_cost_zen_and_change_nothing(self):
        world = lit(*STACK)
        self.assertFalse(world.act(join("triadic", STACK))["ok"])
        self.assertEqual((world.colonists[0].zen, world.schemes), (18, []))

    def test_what_cannot_be_tried_costs_no_zen(self):
        grey = (0, 1, 0)
        for action in (
            join("triadic", TRIANGLE[:2]), join("monochrome", [STACK[0]] * 3),
            join("adjacent", NEIGHBORS), join("monochrome", [*STACK[:2], grey]),
            join("rainbow", STACK), {"do": "join", "scheme": [], "colors": 3},
            {"do": "fly"}, "nonsense",
        ):
            with self.subTest(action=action):
                world = lit(*STACK, grey)
                self.assertFalse(world.act(action)["ok"])
                self.assertEqual(world.colonists[0].zen, 20)

    def test_all_but_monochrome_keep_what_lies_between(self):
        world = lit(*STACK, *CROSS)
        world.act(join("monochrome", STACK))
        self.assertEqual(world.kept, set(STACK))
        world.act(join("tetradic", CROSS))
        self.assertIn((1, 0, 1), world.kept)
        self.assertIn((-1, 0, 0), world.kept)
        self.assertNotIn(HOME, world.kept)
        self.assertNotIn((3, 0, 3), world.kept)

    def test_no_gaps_across_the_whole_grid(self):
        line = between([(-4, -4, -4), (4, 4, 4), (4, 4, 4)])
        self.assertEqual(line, {(n, n, n) for n in range(-4, 5)} - {HOME})


class Fading(unittest.TestCase):
    def test_a_colonist_without_zen_fades_and_the_next_becomes_elder(self):
        world = World()
        world.colonists[0].zen = 1
        rest(world)
        self.assertEqual([c.name for c in world.colonists], list(NAMES[1:]))
        self.assertEqual(world.role(world.current), "elder")

    def test_a_colony_that_only_waits_ends_after_20_turns(self):
        world = World()
        rest(world, 99)
        self.assertEqual((world.turn, world.colonists), (21, []))
        self.assertIsNone(world.current)
        self.assertIsNone(world.raven_at)


class Words(unittest.TestCase):
    def test_the_raven_goes_out_and_its_answer_comes_back(self):
        world = World()
        world.act(WAIT, {"raven": {"to": "Dunstan", "say": "News?"}})
        refused = world.act(WAIT, {"raven": {"say": "Me too"}})
        self.assertEqual(refused["also_refused"], ["The raven is not with you."])
        self.assertTrue(world.status()["raven"])
        self.assertEqual(world.status()["heard"][0]["say"], "News?")
        world.act(WAIT, {"raven": {"say": "None."}})
        world.act(WAIT)
        self.assertEqual(world.status()["heard"][0]["say"], "None.")
        self.assertEqual(world.raven_at.name, "Beornwyn")

    def test_talking_needs_the_same_square(self):
        world = World()
        self.assertNotIn("also_refused", world.act(
            move(1, 0, 0), {"say": {"to": "Eadgyth", "say": "Stay here."}}))
        self.assertIn("also_refused", world.act(
            WAIT, {"say": {"to": "Beornwyn", "say": "Come back."}}))


class ScriptedColony(unittest.TestCase):
    def test_climbs_every_scheme_and_nobody_fades(self):
        world = World()
        while world.turn <= 60:
            world.status()
            world.act(*choose(world))
        made = [e["text"] for e in world.events if e["text"].startswith("makes")]
        self.assertEqual([text.split()[2] for text in made], [
            "monochrome", "adjacent", "triadic", "tetradic", "tetradic"])
        self.assertEqual(len(world.colonists), 4)
        again = World()
        for choice in json.loads(json.dumps(world.save()))["actions"]:
            again.act(*choice)
        self.assertEqual(again.events, world.events)


if __name__ == "__main__":
    unittest.main()
