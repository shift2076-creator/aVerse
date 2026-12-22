"""Watch a scripted colony: python3 -m averse befriend --turns 180 --seed 1"""

import argparse

from averse.scripted import LIVES, play
from averse.world import World


def draw(world):
    marks = {"rock": "#", "water": "W", "village": "V", "soil": "."}
    rows = {}
    for (x, y), tile in sorted(world.tiles.items(), key=lambda t: t[0][::-1]):
        mark = str(tile.level) if tile.level else marks[tile.kind]
        if tile.building:
            mark = tile.building[0]
        if any(stand.heart == (x, y) for stand in world.stands):
            mark = "H"
        rows.setdefault(y, []).append(mark)
    return "\n".join(" ".join(row) for row in rows.values())


def main():
    parser = argparse.ArgumentParser(prog="python3 -m averse", description=__doc__)
    parser.add_argument("way", choices=LIVES)
    parser.add_argument("--turns", type=int, default=180)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    world = play(World(args.seed), args.way, args.turns)
    for event in world.events:
        print(f"{event['turn']:>4}  {event['who']:<9} {event['text']}")
        if event["quote"]:
            print(f"{'':16}\"{event['quote']}\"")
    print(f"\nThe land after {args.turns} turns "
          "(1-3 vines, H heart, p plot, W spring, # rock, V village)\n")
    print(draw(world))
    print("\nWhat each life added, and how easy it was")
    for life in world.scores():
        print(f"{life['name']:<9} arrived turn {life['arrived']:>3}, "
              f"legacy {life['legacy']:>2}, "
              f"{life['easy']:>2} of {life['turns']:>2} easy ({life['share']:.0%})")
    print(f"\nLegacy of the whole colony: {sum(g['points'] for g in world.legacy)}")
    for gain in world.legacy:
        print(f"{gain['turn']:>4}  {gain['by']:<9} +{gain['points']} {gain['what']}")


if __name__ == "__main__":
    main()
