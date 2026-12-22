import unittest

from averse.scripted import play
from averse.world import THICKET, World, parse
from tests import small_colony


class WaysOfLife(unittest.TestCase):
    def test_befriending_feeds_everyone_without_a_fight(self):
        for seed in range(20):
            with self.subTest(seed=seed):
                world = World(seed)
                homes = [len(stand.home) for stand in world.stands]
                play(world, "befriend", 180)
                texts = [e["text"] for e in world.events]
                self.assertFalse(any("hungry" in t or "cornered" in t for t in texts))
                self.assertEqual([len(s.home) for s in world.stands], homes)

    def test_pushing_back_opens_the_vault_and_costs_land(self):
        for seed in range(20):
            with self.subTest(seed=seed):
                world = play(World(seed), "push-back", 180)
                self.assertIn("seed vault", world.opened)
                before, after = World(seed).stands, world.stands
                for number, stand in enumerate(after):
                    lost = set(stand.home) - set(before[number].home)
                    self.assertEqual(bool(lost), number == 1)  # only at D4
                self.assertFalse(any(c.hungry for c in world.colonists))

    def test_hungry_and_hated_colonist_gets_back_to_food(self):
        world = World(1, (0, 0, 0), small_colony)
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
