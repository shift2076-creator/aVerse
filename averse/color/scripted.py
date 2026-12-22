"""A scripted colony that climbs from the simplest scheme to the best one.

The script knows the true rules. It is a yardstick, not an agent.
"""

from itertools import product

from averse.color.world import HOME

WAIT = {"do": "wait"}
PLAN = [
    ("monochrome", [(1, 0, 1), (1, 1, 1), (1, 2, 1)]),
    ("adjacent", [(3, 1, 0), (3, 1, 2), (2, 1, 3)]),
    ("triadic", [(3, 1, 0), (-2, 2, 3), (-2, -1, -3)]),
    ("tetradic", [(3, 3, 3), (-3, -3, 3), (-3, 3, -3), (3, -3, -3)]),
    ("tetradic", [(-3, -3, -3), (3, 3, -3), (3, -3, 3), (-3, 3, 3)]),
]
ADVICE = {
    "monochrome": "Stack one color near home. That keeps us alive.",
    "adjacent": "Now find three neighbors on the color wheel.",
    "triadic": "Go wide. We need three colors, evenly spaced around home.",
    "tetradic": "Now four, one in every direction. That one stays for good.",
}


def distance(a, b):
    return sum(abs(p - q) for p, q in zip(a, b))


def errands(world, goals):
    """Who walks to which color: the closest pair first, then the next."""
    walkers = world.colonists[1:] or world.colonists
    pairs = sorted(product(range(len(walkers)), goals),
                   key=lambda pair: distance(walkers[pair[0]].pos, pair[1]))
    chosen = {}
    for n, goal in pairs:
        if walkers[n].name not in chosen and goal not in chosen.values():
            chosen[walkers[n].name] = goal
    return chosen


def toward(world, goal):
    """One step closer, over known colors where possible."""
    pos, steps = world.current.pos, []
    for axis in range(3):
        for step in (-1, 1):
            near = tuple(n + step * (i == axis) for i, n in enumerate(pos))
            if distance(near, goal) < distance(pos, goal):
                steps.append(near)
    # Otherwise along the longest way still to go.
    best = min(steps, key=lambda p: (
        p != HOME and p not in world.lit, max(abs(a - b) for a, b in zip(p, goal)),
    ))
    return {"do": "move", "to": list(best)}


def choose(world):
    """The current colonist's action and words."""
    c = world.current
    made = [event["note"] for event in world.events if event["text"].startswith("makes")]
    if len(made) == len(PLAN):
        return WAIT, None
    kind, colors = PLAN[len(made)]
    extras = None
    if c is world.colonists[0] and len(world.colonists) > 1:
        words, other = ADVICE[kind], world.colonists[-1]
        if all(event["quote"] != words for event in world.events):
            if other in world.company(c):
                extras = {"say": {"to": other.name, "say": words}}
            else:
                extras = {"raven": {"to": world.colonists[1].name, "say": words}}
    missing = [p for p in colors if p not in world.lit]
    if not missing:
        return {"do": "join", "scheme": kind, "colors": [list(p) for p in colors]}, extras
    goal = errands(world, missing).get(c.name)
    return toward(world, goal) if goal else WAIT, extras
