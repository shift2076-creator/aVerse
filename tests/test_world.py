import json
import unittest

from averse.world import (
    FIGHT_TURNS, LIFE_SPAN, SPROUT, THICKET, World, label, parse,
)

WAIT = {"do": "wait"}
# Clearing these leaves 6 of the 12 home tiles: not yet cornered.
SIX = ("D1", "D2", "D3", "E1", "E2", "E3")


def new_world(**options):
    options.setdefault("founder_ages", (0, 0, 0))
    return World(seed=1, **options)


def put(world, *places):
    for colonist, place in zip(world.colonists, places):
        colonist.pos = parse(place)


def clear(world, *names):
    for name in names:
        world.tiles[parse(name)].level = 0


def act(world, action, final_note=None):
    """The first colonist acts and the others wait: one whole turn."""
    result = world.act(action, final_note)
    while world._next:
        world.act(WAIT)
    return result


def rest(world, turns):
    for _ in range(turns):
        act(world, WAIT)


def corner(world):
    """Corner the stand by cutting a seventh tile, D3, from C3."""
    clear(world, "D1", "D2", "E1", "E2", "E3", "F3")
    world.colonists[0].pos = parse("C3")
    return act(world, {"do": "cut", "at": "D3"})


class Vines(unittest.TestCase):
    def test_calm_stand_regrows_only_its_home(self):
        world = new_world()
        clear(world, *SIX[:3])
        home = dict(world.stands[0].home)
        rest(world, 30)
        grown = {p: t.level for p, t in world.tiles.items() if t.level}
        self.assertEqual(grown, home)

    def test_regrows_one_level_every_third_turn(self):
        world = new_world()
        clear(world, "E3")
        rest(world, 2)
        self.assertEqual(world.tiles[parse("E3")].level, 0)
        rest(world, 1)
        self.assertEqual(world.tiles[parse("E3")].level, SPROUT)

    def test_trembles_at_eight_tiles_not_nine(self):
        world = new_world()
        clear(world, *SIX[:3])
        self.assertFalse(world.trembling())
        clear(world, "E1")
        self.assertTrue(world.trembling())

    def test_cornered_at_five_tiles_not_six(self):
        world = new_world()
        clear(world, *SIX[:5])
        world.tiles[parse("E3")].level = SPROUT
        put(world, "D3", "A7", "A7")
        world.act({"do": "cut", "at": "E3"})
        self.assertEqual(world.size(), 6)
        self.assertFalse(world.cornered())
        world.tiles[parse("F3")].level = SPROUT
        put(world, "D3", "E3", "A7")
        world.act({"do": "cut", "at": "F3"})
        self.assertEqual(world.size(), 5)
        self.assertTrue(world.cornered())

    def test_heart_cannot_be_cut_or_burned(self):
        world = new_world()
        put(world, "G1")
        world.colonists[0].items["torch"] = 1
        self.assertFalse(act(world, {"do": "cut", "at": "G2"})["ok"])
        self.assertFalse(act(world, {"do": "burn", "at": "G2"})["ok"])
        self.assertEqual(world.colonists[0].items["torch"], 1)

    def test_fight_leaves_home_and_what_it_holds_becomes_home(self):
        world = new_world()
        corner(world)
        rest(world, FIGHT_TURNS - 2)
        self.assertTrue(world.cornered())
        rest(world, 1)
        self.assertFalse(world.cornered())
        held = {p for p, t in world.tiles.items() if t.level}
        self.assertEqual(len(held), 5 + 2 * FIGHT_TURNS)
        self.assertEqual(set(world.stands[0].home), held)

    def test_holds_nobody_twice_in_a_row_and_ignores_favour(self):
        world = new_world()
        world.colonists[0].favour[0] = 5
        corner(world)
        held = []
        for _ in range(4):
            put(world, "E3")
            act(world, WAIT)
            held.append(world.colonists[0].held)
        self.assertEqual(held, [True, False, True, False])

    def test_fight_destroys_buildings(self):
        world = new_world()
        world.tiles[parse("D4")].building = "storehouse"
        world.tiles[parse("D4")].store["fruit"] = 2
        corner(world)
        rest(world, FIGHT_TURNS)
        tile = world.tiles[parse("D4")]
        self.assertIsNone(tile.building)
        self.assertEqual(tile.items["fruit"], 2)

    def test_ash_blocks_for_five_turns_then_doubles_growth(self):
        world = new_world()
        put(world, "D3")
        world.colonists[0].items["torch"] = 1
        act(world, {"do": "burn", "at": "E3"})  # turn 1
        tile = world.tiles[parse("E3")]
        rest(world, 3)
        self.assertEqual((tile.ash, tile.fertile), (1, False))
        rest(world, 1)  # turn 5 was the last blocked turn
        self.assertEqual((tile.ash, tile.fertile, tile.level), (0, True, 0))
        rest(world, 1)  # turn 6 is a growing turn
        self.assertEqual(tile.level, 2)


class Favour(unittest.TestCase):
    def test_three_gifts_open_the_fruit(self):
        world = new_world()
        put(world, "D3")
        ada = world.colonists[0]
        ada.items["water"] = 3
        for gifts in range(3):
            self.assertFalse(act(world, {"do": "take", "item": "fruit", "at": "E3"})["ok"])
            act(world, {"do": "give", "item": "water", "at": "E3"})
        self.assertTrue(act(world, {"do": "take", "item": "fruit", "at": "E3"})["ok"])
        self.assertFalse(act(world, {"do": "take", "item": "fruit", "at": "E3"})["ok"])

    def test_fruit_returns_after_five_turns(self):
        world = new_world()
        put(world, "D3")
        world.colonists[0].favour[0] = 3
        take = {"do": "take", "item": "fruit", "at": "E3"}
        act(world, take)
        rest(world, 3)
        self.assertFalse(act(world, take)["ok"])
        self.assertTrue(act(world, take)["ok"])

    def test_thicket_blocks_strangers_not_friends(self):
        world = new_world()
        put(world, "E1")
        self.assertFalse(act(world, {"do": "move", "to": "F1"})["ok"])
        world.colonists[0].favour[0] = 3
        self.assertTrue(act(world, {"do": "move", "to": "F1"})["ok"])

    def test_cutting_costs_favour_that_returns_after_quiet_turns(self):
        world = new_world()
        put(world, "C3")
        act(world, {"do": "cut", "at": "D3"})
        self.assertEqual(world.colonists[0].favour, [-1])
        rest(world, 4)
        self.assertEqual(world.colonists[0].favour, [-1])
        rest(world, 1)
        self.assertEqual(world.colonists[0].favour, [0])


class Things(unittest.TestCase):
    def test_vault_opens_only_while_cornered(self):
        world = new_world()
        clear(world, *SIX[:5], "F3")
        put(world, "E3", "C3")
        dig = {"do": "dig", "at": "F3"}
        self.assertIn("roots", world.act(dig)["text"])
        world.act({"do": "cut", "at": "D3"})  # already bare, so refused
        self.assertFalse(world.cornered())
        world.act(WAIT)
        world = new_world()
        clear(world, "D1", "D2", "E1", "E2", "E3", "F3")
        put(world, "C3", "E3")
        world.act({"do": "cut", "at": "D3"})
        self.assertTrue(world.act(dig)["ok"])
        self.assertIn("seed vault", world.opened)

    def test_shallow_treasure_needs_only_a_bare_tile(self):
        world = new_world()
        put(world, "C2")
        dig = {"do": "dig", "at": "D2"}
        self.assertFalse(act(world, dig)["ok"])
        clear(world, "D2")
        self.assertTrue(act(world, dig)["ok"])
        self.assertEqual(act(world, {"do": "look"})["stands"][0]["home"], 12)

    def test_cut_vines_make_a_torch(self):
        world = new_world()
        put(world, "D3")
        act(world, {"do": "cut", "at": "E3"})
        act(world, {"do": "combine", "items": ["resin", "fibre"]})
        self.assertEqual(world.colonists[0].items["torch"], 1)

    def test_failed_combine_keeps_the_items(self):
        world = new_world()
        self.assertFalse(act(world, {"do": "combine", "items": ["ration", "ration"]})["ok"])
        self.assertEqual(world.colonists[0].items["ration"], 4)

    def test_trellis_feeds_strangers_unless_cornered(self):
        world = new_world()
        put(world, "D4")
        world.colonists[0].items["fibre"] = 3
        self.assertTrue(act(world, {"do": "build", "what": "trellis", "at": "E4"})["ok"])
        put(world, "D3")
        take = {"do": "take", "item": "fruit", "at": "E3"}
        self.assertTrue(act(world, take)["ok"])
        world.tiles[parse("E3")].fruit_turn = 0
        world.stands[0].fight = 5
        self.assertIn("closes", act(world, take)["text"])

    def test_storehouse_and_cistern(self):
        world = new_world()
        ada = world.colonists[0]
        ada.items.update(fibre=6, resin=3)
        act(world, {"do": "build", "what": "storehouse", "at": "A6"})
        act(world, {"do": "give", "item": "ration", "at": "A6"})
        self.assertEqual(ada.items["ration"], 3)
        act(world, {"do": "take", "item": "ration", "at": "A6"})
        self.assertEqual(ada.items["ration"], 4)
        act(world, {"do": "build", "what": "cistern", "at": "B7"})
        self.assertTrue(act(world, {"do": "take", "item": "water", "at": "B7"})["ok"])

    def test_plots_need_the_seed_vault(self):
        world = new_world()
        build = {"do": "build", "what": "plot", "at": "A6"}
        self.assertFalse(act(world, build)["ok"])
        world.opened.add("seed vault")
        self.assertTrue(act(world, build)["ok"])
        take = {"do": "take", "item": "crop", "at": "A6"}
        self.assertFalse(act(world, take)["ok"])
        rest(world, 3)
        self.assertTrue(act(world, take)["ok"])

    def test_nonsense_is_refused_and_uses_the_turn(self):
        world = new_world()
        nonsense = (
            None, "look", {}, {"do": []}, {"do": "fly"}, {"do": "move"},
            {"do": "move", "to": "ß9"}, {"do": "move", "to": "A" + "9" * 5000},
            {"do": "move", "to": "Z99"}, {"do": "take", "item": [], "at": "A7"},
            {"do": "take", "at": 3}, {"do": "combine", "items": [{}, 1]},
            {"do": "build", "what": {}, "at": "A6"}, {"do": "write_note", "text": 5},
        )
        for action in nonsense:
            with self.subTest(action=str(action)[:40]):
                turn = world.turn
                self.assertFalse(act(world, action)["ok"])
                self.assertEqual(world.turn, turn + 1)


class Lives(unittest.TestCase):
    def test_hunger_limits_actions_and_ends_with_food(self):
        world = new_world()
        put(world, "D3")
        ada = world.colonists[0]
        ada.items["ration"] = 0
        rest(world, 5)
        self.assertTrue(ada.hungry)
        self.assertIn("hungry", act(world, {"do": "dig", "at": "D4"})["text"])
        ada.favour[0] = 3
        act(world, {"do": "take", "item": "fruit", "at": "E3"})
        self.assertFalse(ada.hungry)

    def test_life_spans_are_offset_and_slightly_random(self):
        world = World(seed=1)
        self.assertEqual([c.age for c in world.colonists], [0, 20, 40])
        spans = {c.span for seed in range(200) for c in World(seed).colonists}
        self.assertEqual((min(spans), max(spans)), LIFE_SPAN)
        for _ in range(200):
            rest(world, 1)
            self.assertEqual(len(world.colonists), 3)
        for life in world.lives[3:]:
            self.assertTrue(LIFE_SPAN[0] <= life["turns"] <= LIFE_SPAN[1])

    def test_newcomer_inherits_the_world_and_average_favour(self):
        world = new_world()
        ada, bram, cleo = world.colonists
        ada.age = ada.span - 1
        ada.favour, bram.favour, cleo.favour = [-5], [-2], [-1]
        for c in (ada, bram, cleo):
            c.last_harm = [world.turn]
        put(world, "B4")
        act(world, {"do": "write_note", "text": "We were here."})
        dov = world.colonists[0]
        self.assertEqual((dov.name, dov.age, label(dov.pos)), ("Dov", 0, "A7"))
        self.assertEqual(dov.favour, [-2])  # -8 / 3, rounded toward 0
        self.assertEqual(dov.items["ration"], 4)
        self.assertEqual(world.tiles[parse("B4")].items["ration"], 4)
        self.assertEqual(world.notebook[0]["text"], "We were here.")

    def test_final_note_even_when_held_and_hungry(self):
        world = new_world()
        ada = world.colonists[0]
        world.act(WAIT, "Too early to count.")
        self.assertEqual(world.notebook, [])
        while world._next:
            world.act(WAIT)
        ada.age, ada.held, ada.hungry = ada.span - 1, True, True
        self.assertTrue(world.status()["last_turn"])
        act(world, WAIT, "word " * 150)
        note = world.status()["final_notes"][0]
        self.assertEqual((note["by"], note["final"]), ("Ada", True))
        self.assertEqual(len(note["text"].split()), 100)

    def test_easy_turns(self):
        world = new_world()
        put(world, "C3")
        ada = world.colonists[0]
        act(world, WAIT)
        act(world, {"do": "take", "item": "water", "at": "C4"})
        ada.held = True
        act(world, WAIT)
        ada.hungry = True
        act(world, WAIT)
        self.assertEqual((ada.easy, ada.turns), (1, 4))
        self.assertEqual(world.scores()[0]["share"], 0.25)


class Legacy(unittest.TestCase):
    def points(self, world):
        return [life["legacy"] for life in world.scores()]

    def test_idling_adds_nothing(self):
        world = World(seed=1)
        rest(world, 180)
        self.assertEqual(world.legacy, [])
        self.assertEqual(set(self.points(world)), {0})

    def test_treasures_count_for_the_opener(self):
        world = new_world()
        clear(world, "D2")
        put(world, "C2")
        act(world, {"do": "dig", "at": "D2"})
        self.assertEqual(self.points(world), [5, 0, 0])

    def test_only_the_first_discovery_counts(self):
        world = new_world()
        for c in world.colonists[:2]:
            c.items.update(fibre=2, resin=2)
        torch = {"do": "combine", "items": ["fibre", "resin"]}
        for action in (torch, torch, WAIT, torch, WAIT, WAIT):
            world.act(action)
        self.assertEqual(self.points(world), [1, 0, 0])

    def test_building_counts_once_per_kind_and_later_colonist(self):
        world = new_world()
        world.opened.add("seed vault")
        ada, bram, cleo = world.colonists
        for place in ("A6", "B7"):
            world.act(WAIT)
            world.act({"do": "build", "what": "plot", "at": place})
            world.act(WAIT)
        self.assertEqual(self.points(world), [0, 0, 0])  # unused so far
        rest(world, 5)
        crops = [{"do": "take", "item": "crop", "at": p} for p in ("A6", "B7")]
        world.act(crops[0])  # Ada came before Bram, the builder
        world.act(crops[1])  # the builder's own use
        world.act(WAIT)
        self.assertEqual(self.points(world), [0, 0, 0])
        rest(world, 5)
        for crop in crops:
            world.act(WAIT)
            world.act(WAIT)
            self.assertTrue(world.act(crop)["ok"])
        self.assertEqual(self.points(world), [0, 1, 0])

    def test_trellis_counts_when_it_feeds_a_stranger(self):
        world = new_world()
        put(world, "D4", "A7", "D3")
        world.colonists[0].items["fibre"] = 3
        world.act({"do": "build", "what": "trellis", "at": "E4"})
        world.act(WAIT)
        self.assertTrue(world.act({"do": "take", "item": "fruit", "at": "E3"})["ok"])
        self.assertEqual(self.points(world), [1, 0, 0])

    def test_legacy_grows_after_death(self):
        world = new_world()
        ada = world.colonists[0]
        ada.items.update(fibre=2, resin=2)
        ada.age = ada.span - 1
        act(world, {"do": "build", "what": "cistern", "at": "A6"})
        self.assertEqual(self.points(world)[0], 0)
        act(world, {"do": "take", "item": "water", "at": "A6"})
        self.assertEqual(self.points(world)[0], 1)


class Replay(unittest.TestCase):
    def test_saved_world_replays_and_rewinds(self):
        world = World(seed=7)
        moves = ({"do": "move", "to": "A6"}, WAIT, {"do": "look"})
        for i in range(300):
            world.act(moves[i % 3], "Goodbye.")
        saved = json.loads(json.dumps(world.save()))
        again = World.load(saved)
        self.assertEqual(again.events, world.events)
        self.assertEqual(again.tiles, world.tiles)
        self.assertEqual(again.legacy, world.legacy)
        self.assertEqual(again.colonists, world.colonists)
        self.assertEqual(World.load(saved, before_turn=50).turn, 50)


if __name__ == "__main__":
    unittest.main()
