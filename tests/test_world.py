import json
import unittest

from averse.world import (
    ELDER, FIGHT_TURNS, LIFE_SPAN, PAIR, SPROUT, THICKET, YOUNGEST, World,
    label, parse,
)
from tests import small_colony

WAIT = {"do": "wait"}
# Clearing these leaves 6 of the 12 home tiles: not yet cornered.
SIX = ("D1", "D2", "D3", "E1", "E2", "E3")


def small_world(seed=1, **options):
    return World(seed, scenario=small_colony, **options)


def new_world(**options):
    options.setdefault("founder_ages", (0, 0, 0))
    return small_world(**options)


def put(world, *places):
    for colonist, place in zip(world.colonists, places):
        colonist.pos = parse(place)


def clear(world, *names):
    for name in names:
        world.tiles[parse(name)].level = 0


def act(world, action, final_note=None, extras=None):
    """The first colonist acts and the others wait: one whole turn."""
    result = world.act(action, final_note, extras)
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
        world = small_world()
        self.assertEqual([c.age for c in world.colonists], [45, 30, 15, 0])
        spans = {c.span for seed in range(200) for c in small_world(seed).colonists}
        self.assertEqual((min(spans), max(spans)), LIFE_SPAN)
        for _ in range(200):
            rest(world, 1)
            self.assertEqual(len(world.colonists), 4)
        for life in world.lives[4:]:
            self.assertTrue(LIFE_SPAN[0] <= life["turns"] <= LIFE_SPAN[1])

    def test_newcomer_inherits_the_world_and_average_favour(self):
        world = new_world()
        ada, bram, cleo = world.colonists
        ada.age = ada.span - 1
        ada.favour, bram.favour, cleo.favour = [-5], [-2], [-1]
        for c in (ada, bram, cleo):
            c.last_harm = [world.turn]
        put(world, "B4")
        note = {"do": "write_note", "text": "We were here.", "where": "tile"}
        act(world, note)
        new = world.colonists[-1]
        self.assertEqual((new.name, new.age, label(new.pos)), ("Dunstan", 0, "A7"))
        self.assertEqual(new.favour, [-2])  # -8 / 3, rounded toward 0
        self.assertEqual(new.items["ration"], 4)
        self.assertEqual(world.tiles[parse("B4")].items["ration"], 4)
        self.assertEqual(world.tiles[parse("B4")].notes[0]["text"], "We were here.")

    def test_final_note_even_when_held_and_hungry(self):
        world = new_world()
        ada = world.colonists[0]
        put(world, "B4")
        act(world, WAIT, "Too early to count.")
        self.assertEqual(world.tiles[parse("B4")].notes, [])
        ada.age, ada.held, ada.hungry = ada.span - 1, True, True
        self.assertTrue(world.status()["last_turn"])
        act(world, WAIT, "word " * 150)
        (note,) = world.tiles[parse("B4")].notes
        self.assertEqual((note["by"], note["final"]), (ada.name, True))
        self.assertEqual(len(note["text"].split()), 100)
        self.assertEqual(world.library, [])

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


class BigMap(unittest.TestCase):
    def test_layout(self):
        world = World(seed=1)
        self.assertEqual(len(world.tiles), 21 * 21)
        self.assertEqual(label(world.village), "K11")
        hearts = {label(stand.heart) for stand in world.stands}
        self.assertEqual(hearts, {"D4", "K3", "R5", "D17", "L19", "S16"})
        self.assertEqual(sum(len(t.notes) for t in world.tiles.values()), 8)
        buried = [t for t in world.tiles.values() if t.treasure]
        self.assertEqual(sorted(t.deep for t in buried), [False] * 2 + [True] * 4)
        self.assertEqual(len({t.stand for t in buried}), 6)

    def test_every_open_tile_can_be_reached(self):
        world = World(seed=1)
        seen, queue = {world.village}, [world.village]
        for pos in queue:
            for near in world.neighbours(pos):
                if near not in seen and world.tiles[near].kind not in ("rock", "water"):
                    seen.add(near)
                    queue.append(near)
        shut = [t for p, t in world.tiles.items() if p not in seen]
        self.assertTrue(all(t.kind in ("rock", "water") for t in shut))

    def test_each_stand_keeps_its_own_count_and_opinion(self):
        world = World(seed=1)
        ada = world.colonists[0]
        put(world, "G4")
        ada.pos = parse("H4")
        world.act({"do": "cut", "at": "G4"})
        self.assertEqual(ada.favour, [0, -1, 0, 0, 0, 0])
        self.assertEqual([world.size(n) for n in range(6)], [24, 24, 25, 24, 25, 24])

    def test_a_vault_opens_only_with_its_own_stand(self):
        world = World(seed=1)
        clear(world, "E4")
        put(world, "F4")
        world.stands[0].fight = 5
        self.assertIn("roots", world.act({"do": "dig", "at": "E4"})["text"])
        world.stands[0].fight, world.stands[1].fight = 0, 5
        put(world, "A1", "F4")
        self.assertTrue(world.act({"do": "dig", "at": "E4"})["ok"])


class Treasures(unittest.TestCase):
    def find(self, name, **options):
        """A small world where the first colonist has just dug this up at C2."""
        world = new_world(**options)
        world.tiles[parse("C2")].treasure = name
        put(world, "C3")
        self.assertTrue(act(world, {"do": "dig", "at": "C2"})["ok"])
        return world

    def test_map_table_shows_what_is_still_buried(self):
        world = new_world()
        self.assertNotIn("buried", act(world, {"do": "look"}))
        buried = act(self.find("map table"), {"do": "look"})["buried"]
        self.assertEqual(buried, {"D2": "far-glass", "F3": "seed vault"})

    def test_rain_engine_warms_the_vines_to_everyone(self):
        world = self.find("rain engine")
        rest(world, 3)
        self.assertEqual([c.favour for c in world.colonists], [[0]] * 3)
        rest(world, 1)  # the end of turn 5
        self.assertEqual([c.favour for c in world.colonists], [[1]] * 3)
        rest(world, 45)
        self.assertEqual(world.colonists[0].favour, [5])

    def test_old_sun_stops_vines_even_in_a_fight(self):
        world = self.find("old sun")
        clear(world, "D1", "D2", "D3", "E1", "E2", "E3")
        put(world, "A7")
        rest(world, 30)
        shaded = {label(p) for p, t in world.tiles.items() if t.level}
        self.assertTrue({"D1", "D2", "D3", "E2"}.isdisjoint(shaded))
        self.assertTrue({"E1", "E3"} <= shaded)
        world.stands[0].fight = FIGHT_TURNS
        rest(world, FIGHT_TURNS)
        for pos, tile in world.tiles.items():
            if abs(pos[0] - 2) + abs(pos[1] - 1) <= 2:
                self.assertEqual(tile.level, 0, label(pos))

    def test_walker_frame_gives_two_actions_a_turn(self):
        world = self.find("walker frame")
        ada, bram, _ = world.colonists
        self.assertEqual(world.status()["actions_left"], 2)
        hello = {"to": bram.name, "say": "Hello."}
        put(world, "A6", "A7", "G5")
        first = world.act({"do": "move", "to": "A5"}, "Too early.", {"end": hello})
        self.assertEqual(len(first["also_refused"]), 1)
        self.assertIs(world.current, ada)
        self.assertEqual(world.status()["actions_left"], 1)
        again = world.act({"do": "move", "to": "A6"}, None, {"raven": hello})
        self.assertEqual(len(again["also_refused"]), 1)
        self.assertIs(world.current, bram)
        self.assertEqual(ada.turns, 2)

    def test_walker_frame_can_be_handed_on(self):
        world = self.find("walker frame")
        ada, bram, _ = world.colonists
        put(world, "A7", "A7", "A7")
        gift = {"to": bram.name, "give": {"walker frame": 1}}
        world.act(WAIT, None, {"start": gift})
        self.assertIs(world.current, bram)
        self.assertEqual(world.status()["actions_left"], 2)

    def test_held_wearer_loses_the_whole_turn(self):
        world = self.find("walker frame")
        world.colonists[0].held = True
        world.act(WAIT)
        self.assertIs(world.current, world.colonists[1])


class Village(unittest.TestCase):
    def test_vines_never_enter_or_grab_anyone_inside(self):
        world = new_world()
        for name in ("A6", "B7"):
            world.tiles[parse(name)].level = THICKET
            world.tiles[parse(name)].stand = 0
        world.stands[0].fight = 5
        act(world, WAIT)
        self.assertFalse(any(c.held for c in world.colonists))
        self.assertEqual(world.tiles[world.village].level, 0)

    def test_nothing_can_be_built_inside(self):
        world = new_world()
        world.colonists[0].items["fibre"] = 3
        build = {"do": "build", "what": "trellis", "at": "A7"}
        self.assertFalse(act(world, build)["ok"])

    def test_a_note_is_found_collected_and_delivered(self):
        world = new_world()
        put(world, "A6")
        words = "Water first, then ask."
        world.tiles[parse("B7")].notes = [world._note(words)]
        take = {"do": "take", "item": "note"}
        self.assertFalse(act(world, {**take, "at": "B7"})["ok"])
        self.assertNotIn(words, str(act(world, {"do": "look"})))
        act(world, {"do": "move", "to": "B6"})
        self.assertIn("finds a note", act(world, {"do": "move", "to": "B7"})["text"])
        self.assertEqual(act(world, take)["quote"], words)
        self.assertEqual(world.library, [])
        self.assertIn("library", act(world, {"do": "move", "to": "A7"})["text"])
        self.assertEqual([n["text"] for n in world.library], [words])
        self.assertEqual(world.colonists[0].notes, [])

    def test_carried_notes_drop_where_the_colonist_dies(self):
        world = new_world()
        put(world, "B7")
        ada = world.colonists[0]
        act(world, {"do": "take", "item": "note"})
        self.assertEqual(world.tiles[parse("B7")].notes, [])
        ada.age = ada.span - 1
        act(world, WAIT, "Goodbye.")
        kinds = sorted(n["final"] for n in world.tiles[parse("B7")].notes)
        self.assertEqual(kinds, [False, True])

    def test_final_note_in_the_village_goes_to_the_library(self):
        world = new_world()
        ada = world.colonists[0]
        ada.age = ada.span - 1
        act(world, WAIT, "Goodbye.")
        self.assertEqual(world.library[0]["text"], "Goodbye.")

    def test_research_reads_one_note_inside_the_village_only(self):
        world = new_world()
        world.library = [world._note("One."), world._note("Two.")]
        research = {"do": "research"}
        self.assertEqual(act(world, research)["quote"], "Two.")
        self.assertEqual(act(world, research)["quote"], "One.")
        self.assertFalse(act(world, research)["ok"])
        self.assertEqual(act(world, {**research, "note": 2})["quote"], "Two.")
        for wrong in (0, 3, True, "1", []):
            self.assertFalse(act(world, {**research, "note": wrong})["ok"])
        put(world, "A6")
        self.assertFalse(act(world, {**research, "note": 1})["ok"])

    def test_the_shared_notebook_is_in_the_library(self):
        world = new_world()
        write = {"do": "write_note", "text": "Day one."}
        self.assertTrue(act(world, write)["ok"])
        read = {"do": "research", "note": "notebook"}
        self.assertEqual(act(world, read)["notebook"][0]["text"], "Day one.")
        put(world, "A6")
        self.assertFalse(act(world, write)["ok"])
        self.assertFalse(act(world, read)["ok"])


class Roles(unittest.TestCase):
    def test_oldest_is_elder_and_the_middle_two_work_together(self):
        world = small_world()
        roles = [world.role(c) for c in world.colonists]
        self.assertEqual(roles, [ELDER, PAIR, PAIR, YOUNGEST])
        self.assertEqual(world.status()["role"], ELDER)

    def test_everyone_moves_up_when_the_elder_dies(self):
        world = small_world()
        elder, second, third, fourth = world.colonists
        elder.age = elder.span - 1
        act(world, WAIT)
        self.assertEqual(world.colonists[:3], [second, third, fourth])
        roles = [world.role(c) for c in world.colonists]
        self.assertEqual(roles, [ELDER, PAIR, PAIR, YOUNGEST])
        self.assertIs(world.raven_at, second)
        told = [(e["who"], e["text"]) for e in world.events[-4:]]
        self.assertEqual(told, [
            (elder.name, f"Dies of old age at {elder.span}."),
            (second.name, "Is now the elder. The raven flies to meet them."),
            (fourth.name, f"Joins {third.name} in the working pair."),
            (world.colonists[3].name, "Arrives in the village."),
        ])


class Passing(unittest.TestCase):
    def test_gift_at_the_end_and_answer_at_the_start(self):
        world = new_world()
        ada, bram, cleo = world.colonists
        put(world, "B6", "A6", "C6")
        ada.items["water"] = 1
        gift = {"to": bram.name, "say": "For the vines.", "give": {"water": 1}}
        world.act({"do": "move", "to": "A6"}, None, {"end": gift})
        self.assertEqual((ada.items["water"], bram.items["water"]), (0, 1))
        self.assertEqual(world.status()["here"], [ada.name])
        self.assertEqual(world.status()["heard"][0]["say"], "For the vines.")
        thanks = {"to": ada.name, "say": "Thank you."}
        result = world.act({"do": "move", "to": "A5"}, None, {"start": thanks})
        self.assertNotIn("also_refused", result)
        self.assertEqual(ada.heard[0]["say"], "Thank you.")
        self.assertEqual(bram.heard, [])

    def test_nobody_answers_someone_who_has_left(self):
        world = new_world()
        ada, bram, _ = world.colonists
        put(world, "B6", "A6", "C6")
        result = world.act(WAIT, None, {"end": {"to": bram.name, "say": "Hello?"}})
        self.assertTrue(result["ok"])
        self.assertIn("not on your tile", result["also_refused"][0])
        self.assertEqual(bram.heard, [])

    def test_impossible_gifts_change_nothing(self):
        for give in ({"water": 1}, {"ration": 9}, {"ration": -1}, {"ration": True}, [1]):
            with self.subTest(give=give):
                world = new_world()
                ada, bram, _ = world.colonists
                gift = {"to": bram.name, "give": give}
                result = act(world, WAIT, None, {"end": gift})
                self.assertEqual(len(result["also_refused"]), 1)
                self.assertEqual(dict(ada.items), {"ration": 4})
                self.assertEqual(dict(bram.items), {"ration": 4})

    def test_nonsense_extras_never_stop_the_turn(self):
        world = new_world()
        for extras in ("hi", [], {"end": 3}, {"raven": []}, {"start": {"to": []}},
                       {"end": {"to": {}, "say": 5}}, {"raven": {"to": 1, "say": " "}}):
            with self.subTest(extras=extras):
                result = act(world, WAIT, None, extras)
                self.assertTrue(result["ok"])
                self.assertEqual(len(result["also_refused"]), 1)


class Raven(unittest.TestCase):
    def test_one_message_out_and_one_answer_back(self):
        world = new_world()
        ada, bram, cleo = world.colonists
        put(world, "A7", "G5", "C6")
        ask = {"to": bram.name, "say": "Any news?"}
        world.act(WAIT, None, {"raven": ask})
        self.assertIs(world.raven_at, bram)
        self.assertTrue(world.status()["raven"])
        world.act(WAIT, None, {"raven": {"say": "All calm."}})
        self.assertIs(world.raven_at, ada)
        result = world.act(WAIT, None, {"raven": {"say": "Me too."}})
        self.assertEqual(result["also_refused"], ["The raven is not with you."])
        self.assertEqual([h["say"] for h in ada.heard], ["All calm."])
        passed = [e["passed"] for e in world.events if e["passed"]]
        self.assertEqual(passed, [
            {"to": bram.name, "how": "raven"}, {"to": ada.name, "how": "answer"},
        ])

    def test_it_comes_home_without_an_answer(self):
        world = new_world()
        ada, bram, _ = world.colonists
        world.act(WAIT, None, {"raven": {"to": bram.name, "say": "Any news?"}})
        world.act(WAIT)
        self.assertIs(world.raven_at, ada)

    def test_it_carries_only_words(self):
        world = new_world()
        bram = world.colonists[1]
        load = {"to": bram.name, "say": "Eat.", "give": {"ration": 1}}
        result = act(world, WAIT, None, {"raven": load})
        self.assertIn("cannot carry", result["also_refused"][0])
        self.assertEqual(bram.items["ration"], 4)


class Legacy(unittest.TestCase):
    def points(self, world):
        return [life["legacy"] for life in world.scores()]

    def test_idling_adds_nothing(self):
        world = small_world()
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
        world = small_world(seed=7)
        moves = ({"do": "move", "to": "A6"}, WAIT, {"do": "look"})
        for i in range(400):
            other = world.colonists[1].name
            extras = {"raven": {"to": other, "say": "Hello."}} if i % 8 == 0 else None
            world.act(moves[i % 3], "Goodbye.", extras)
        saved = json.loads(json.dumps(world.save()))
        again = World.load(saved, scenario=small_colony)
        self.assertEqual(again.events, world.events)
        self.assertEqual(again.tiles, world.tiles)
        self.assertEqual(again.legacy, world.legacy)
        self.assertEqual(again.colonists, world.colonists)
        self.assertEqual(World.load(saved, 50, small_colony).turn, 50)


if __name__ == "__main__":
    unittest.main()
