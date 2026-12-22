import unittest

from averse.scripted import play
from averse.world import THICKET, World, parse


class WaysOfLife(unittest.TestCase):
    def test_befriending_feeds_everyone_without_a_fight(self):
        for seed in range(20):
            with self.subTest(seed=seed):
                world = play(World(seed), "befriend", 180)
                texts = [e["text"] for e in world.events]
                self.assertFalse(any("hungry" in t or "cornered" in t for t in texts))
                self.assertEqual(world.size(), 12)

    def test_pushing_back_opens_the_vault_and_costs_land(self):
        for seed in range(20):
            with self.subTest(seed=seed):
                world = play(World(seed), "push-back", 180)
                self.assertIn("seed vault", world.opened)
                self.assertGreater(len(world.stands[0].home), 12)
                self.assertFalse(any(c.hungry for c in world.colonists))

    def test_hungry_and_hated_colonist_gets_back_to_food(self):
        world = World(seed=1, founder_ages=(0, 0, 0))
        ada = world.colonists[0]
        ada.pos = parse("B4")
        ada.items.clear()
        ada.hungry, ada.favour = True, [-5]
        world.tiles[parse("B3")].level = THICKET
        world.tiles[parse("B3")].stand = 0
        steps = [
            {"do": "take", "item": "water", "at": "C4"},
            {"do": "give", "item": "water", "at": "B3"},
        ] * 8 + [{"do": "take", "item": "fruit", "at": "B3"}]
        for step in steps:
            self.assertTrue(world.act(step)["ok"])
            while world.current is not ada:
                world.act({"do": "wait"})
        self.assertFalse(ada.hungry)


if __name__ == "__main__":
    unittest.main()
