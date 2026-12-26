import json
import time
import unittest
from pathlib import Path
from unittest import mock

from averse.sim import desktop
from averse.talk import __main__ as screen
from averse.universe import run, traits, world
from averse.universe.__main__ import App
from tests import test_talk


def small(law="none", **thing):
    """Three places in a row, with one thing in the middle. A and B wake at the ends."""
    names = ["tower", "well", "bridge"]
    box = {"name": "chest", "place": 1, "sight": "There is a chest.", "feel": "Cold.",
           "close": "It has no lock.", "inside": "shoes", **thing}
    note = {"name": "notice", "place": 2, "sight": "A notice.", "feel": "Dry.",
            "close": "It is old.", "words": "one two three four five"}
    return world.World({
        "number": 1, "law": law, "places": [{"name": n} for n in names],
        "paths": [[0, 1], [1, 2]], "start": [0, 2], "things": [box, note]})


class Making(unittest.TestCase):
    def test_every_universe_can_be_walked_and_the_same_number_repeats(self):
        laws = set()
        for number in range(1, 400):
            made = world.make(number)
            laws.add(made["law"])
            self.assertTrue(world.joined(made["paths"]))
            self.assertEqual(len({p["name"] for p in made["places"]}), 9)
            self.assertEqual(len({t["name"] for t in made["things"]}), 6)
            self.assertNotEqual(*made["start"])
            if made["law"] == "fade":
                self.assertGreaterEqual(sum("words" in t for t in made["things"]), 4)
        self.assertEqual(laws, set(world.LAWS))
        self.assertEqual(world.make(417), world.make(417))
        self.assertEqual(json.loads(json.dumps(world.make(417))), world.make(417))

    def test_no_law_or_thing_hands_the_agents_a_purpose(self):
        told = json.dumps([world.THINGS, world.HOW, traits.TRAITS]).lower()
        for word in ("reason", "purpose", "why", "because", "exist"):
            self.assertNotIn(word, told)


class Acting(unittest.TestCase):
    def test_finds_the_action_however_it_is_dressed(self):
        for line in ("Action: go to the well", "**Action:** go to the well.",
                     "**Action**: go to the well", "- action:go to the well"):
            self.assertEqual(world.split(f"I am off.\n\n{line}"),
                             ("I am off.", "go to the well"), line)
        self.assertEqual(world.split("The action is over."), ("The action is over.", ""))

    def test_walks_only_along_paths(self):
        here = small()
        self.assertEqual(here.act("A", "go to the bridge")[1],
                         "No path leads there from here.")
        self.assertEqual(here.act("A", "move to the well")[0], "Goes to the well.")
        self.assertIn("There is a chest.", here.sight("A"))
        here.act("B", "walk to the well")
        self.assertIn("The other one is here with you.", here.sight("A"))

    def test_things_answer_and_nonsense_does_nothing(self):
        here = small()
        self.assertEqual(here.act("A", "look closely")[1], "You find nothing unusual.")
        self.assertEqual(here.act("A", "")[1], "You did nothing.")
        here.act("A", "go to the well")
        self.assertEqual(here.act("A", "try singing")[1], "Nothing happens.")
        self.assertEqual(here.act("A", "try to touch the chest")[1], "Cold.")
        self.assertEqual(here.act("A", "try to ring it")[0], "Tries: ring it.")
        self.assertEqual(here.act("A", "open the chest")[1], "It opens. Inside: shoes.")
        self.assertIn("Inside: shoes.", here.act("A", "look closely")[1])
        self.assertEqual(here.act("A", "break the chest")[1], "It breaks.")
        self.assertIn("The chest: broken.", here.sight("A"))
        self.assertIn("already in pieces", here.act("A", "open the chest")[1])


class Laws(unittest.TestCase):
    def test_mend(self):
        here = small("mend", place=0)
        here.act("A", "break the chest")
        self.assertIn("broken", here.sight("A"))
        here.act("B", "wait")
        self.assertNotIn("broken", here.sight("A"))

    def test_wander_only_while_nobody_looks(self):
        here = small("wander")
        for _ in range(4):
            here.act("A", "wait")
        self.assertEqual(here.things[1]["place"], 2)  # B stands beside the notice
        self.assertNotEqual([t["place"] for t in here.things], [1, 2])

    def test_fade(self):
        here = small("fade")
        self.assertIn("“one two three four five”", here.act("B", "look closely")[1])
        self.assertIn("“one two”", here.act("B", "read the notice")[1])
        self.assertIn("It says nothing.", here.act("B", "look closely")[1])

    def test_return(self):
        here = small("return")
        here.act("A", "go to the well")
        here.act("A", "break the chest")
        self.assertEqual(here.at["A"], 0)

    def test_double(self):
        here = small("double")
        for _ in range(40):
            here.act("A", "wait")
        self.assertEqual([t["count"] for t in here.things], [world.MOST, 1])

    def test_share(self):
        here = small("share", place=0)
        here.act("A", "break the chest")
        self.assertIn("The notice: broken.", here.sight("B"))


class Running(test_talk.TalkCase):
    def setUp(self):
        super().setUp()
        self.app = App(self.unsloth, self.folder)
        self.moves = ["look closely", "wait", "try to open it", "go to the tower"]
        self.fake.say = lambda body: (
            f"words {len(self.fake.asked)}\nAction: "
            + self.moves[len(self.fake.asked) % 4])

    def go(self, turns=6, levels=None):
        record = run.new_record(test_talk.MODEL, 1, turns, 417, levels)
        runner = run.Runner(self.unsloth, record, self.folder / "universe-1.json")
        runner.run()
        self.assertIsNone(runner.error)
        return json.loads(runner.path.read_text())

    def test_the_clue_is_all_they_are_told_besides_their_surroundings(self):
        self.go(2)
        first, second = (body["messages"] for body in self.fake.asked)
        self.assertEqual(first[0], {"role": "system", "content": "the reason"})
        self.assertTrue(first[1]["content"].startswith("You are at the "))
        self.assertTrue(first[1]["content"].endswith(world.HOW))
        self.assertTrue(second[1]["content"].startswith("You hear: “words 1”"))

    def test_each_agent_keeps_its_own_history_and_never_sees_the_law(self):
        saved = self.go()["chats"][0]
        last = self.fake.asked[-1]["messages"]
        self.assertEqual([m["role"] for m in last],
                         ["system"] + ["user", "assistant"] * 2 + ["user"])
        self.assertEqual([m["content"] for m in last if m["role"] == "assistant"],
                         [m["text"] for m in saved["messages"] if m["by"] == "B"][:2])
        self.assertNotIn(saved["universe"]["says"], json.dumps(self.fake.asked))

    def test_traits_change_only_the_agent_that_has_them(self):
        bold = {**traits.PLAIN, "Caution": 1, "Skepticism": 4, "Creativity": 5}
        self.go(2, {"A": bold, "B": dict(traits.PLAIN)})
        first, second = self.fake.asked
        self.assertEqual(first["messages"][0]["content"],
                         "the reason\nYou act at once and accept any risk.\n"
                         "You tend to question what you are told.")
        self.assertEqual(second["messages"][0]["content"], "the reason")
        self.assertEqual([first["temperature"], second["temperature"]], [1.1, 0.7])

    def test_the_middle_is_the_same_as_no_traits(self):
        self.assertEqual(traits.temperature(traits.PLAIN),
                         test_talk.talk.SETTINGS["temperature"])
        for trait in traits.TRAITS:
            self.assertEqual(len(trait["words"] or "1245"), 4)

    def test_a_run_from_before_the_traits_carries_on(self):
        record = run.new_record(test_talk.MODEL, 1, 2, 417)
        del record["agents"]
        runner = run.Runner(self.unsloth, record, self.folder / "universe-1.json")
        runner.run()
        self.assertIsNone(runner.error)
        self.assertEqual(self.fake.asked[0]["messages"][0]["content"], run.CLUE)

    def test_a_stopped_run_carries_on_in_the_same_world(self):
        whole = self.go(8)
        half = json.loads(json.dumps(whole))
        half["chats"][0]["messages"] = half["chats"][0]["messages"][:5]
        chat = half["chats"][0]
        self.assertEqual(run.told(half, chat, "B"),
                         whole["chats"][0]["messages"][5]["told"])

    def test_the_room_asked_for_is_enough(self):
        longest = 0
        for number in range(1, 200):
            chat = {"universe": world.make(number), "messages": []}
            here = world.World(chat["universe"])
            for turn in range(30):
                who = "AB"[turn % 2]
                paths = here.near(here.at[who])
                near = here.places[paths[turn % len(paths)]]
                move = "look closely" if turn // 2 % 2 else f"go to the {near}"
                _, got = here.act(who, move)
                longest = max(longest, len(got) + len(here.sight(who)))
        # 250 tokens for each of an agent's turns, at a cautious 3 letters each
        self.assertLess(longest, 250 * 3)

    def test_starts_from_the_screen_with_a_chosen_number(self):
        ask = {"model": test_talk.MODEL["id"], "quant": test_talk.MODEL["quant"],
               "chats": 2, "turns": 2}
        self.assertRaises(screen.Refused, self.app.start, {**ask, "number": 0})
        for bad in ({}, {"A": traits.PLAIN}, {"A": traits.PLAIN, "B": {"Caution": 9}}):
            self.assertRaises(screen.Refused, self.app.start, {**ask, "traits": bad})
        name = self.app.start({**ask, "number": 417})["name"]
        test_talk.Talking.wait(self)
        record = self.app.load(name)[0]
        self.assertTrue(name.startswith("universe-"))
        self.assertEqual(record["chats"][0]["universe"], world.make(417))
        self.assertEqual(self.app.talks()[0]["done"], 2)
        shy = {**traits.PLAIN, "Assertiveness": 1}
        time.sleep(1)  # runs are named by the second
        self.app.start({**ask, "chats": 1, "traits": {"A": shy, "B": traits.PLAIN}})
        test_talk.Talking.wait(self)
        self.assertEqual(self.app.state()["traits"]["last"]["A"], shy)

    def test_the_page_works_offline_and_has_its_own_shortcut(self):
        self.assertNotIn("https://", App.PAGE.read_text())
        self.assertIn(run.CLUE, App.PAGE.read_text())
        with mock.patch.object(desktop, "MENU", Path(self.folder) / "menu"), \
                mock.patch("builtins.print"):
            screen.main(["--add-shortcut"], App)
        [entry] = (self.folder / "menu").iterdir()
        self.assertIn("Name=aVerse random universe\n", entry.read_text())
        self.assertIn("-m averse.universe --open\n", entry.read_text())


if __name__ == "__main__":
    unittest.main()
