"""Two scripted ways of life, to check that the rules allow both.

These scripts know the true rules. They are a yardstick, not agents.
"""

from averse.world import ELDER, FAVOUR_LIMIT, FOODS, THICKET, distance, label, parse

VAULT = parse("F3")
# The cheapest tiles that corner the stand. The vault tile comes last.
CUTS = [parse(name) for name in ("D3", "D2", "D1", "E3", "E2", "E1", "F3")]
PLOTS = [parse(name) for name in ("A5", "A6", "B6", "C6")]

WAIT = {"do": "wait"}


def walk(world, goals):
    """The next move toward the closest goal tile, or None if there is no way."""
    c = world.current
    first_step, queue = {c.pos: None}, [c.pos]
    for pos in queue:
        if pos in goals:
            step = first_step[pos]
            return {"do": "move", "to": label(step)} if step else WAIT
        for near in world.neighbours(pos):
            tile = world.tiles[near]
            shut = tile.level == THICKET and not world.welcome(c, tile.stand)
            if near in first_step or tile.kind in ("rock", "water") or shut:
                continue
            first_step[near] = first_step[pos] or near
            queue.append(near)
    return None


def beside(world, targets):
    return {p for target in targets for p in world.neighbours(target)}


def do_beside(world, targets, action):
    """Act on a target next to the colonist, or walk toward the closest one."""
    c = world.current
    for target in targets:
        if distance(c.pos, target) == 1:
            return {**action, "at": label(target)}
    return walk(world, beside(world, targets)) or WAIT


def food(c):
    return sum(c.items[f] for f in FOODS)


def befriend(world):
    """Water the vines, then live on their fruit."""
    c = world.current
    vines = [p for p, t in world.tiles.items() if t.level]
    if c.favour[0] < FAVOUR_LIMIT:
        if c.items["water"]:
            return do_beside(world, vines, {"do": "give", "item": "water"})
        springs = [p for p, t in world.tiles.items() if t.kind == "water"]
        return do_beside(world, springs, {"do": "take", "item": "water"})
    ripe = [p for p in vines if world.has_fruit(world.tiles[p])]
    # Stock up while the fruit is in reach, for the walk to the village.
    enough = 5 if any(distance(c.pos, p) == 1 for p in ripe) else 3 - bool(c.notes)
    if food(c) < enough and not world.cornered():
        return do_beside(world, ripe, {"do": "take", "item": "fruit"})
    return WAIT


def push_back(world):
    """Corner the stand, open the vault, then live on crops."""
    c = world.current
    tiles = world.tiles
    if "seed vault" not in world.opened:
        if world.cornered() and not tiles[VAULT].level:
            return do_beside(world, [VAULT], {"do": "dig"})
        left = [p for p in CUTS[:-1] if tiles[p].level] or [VAULT]
        if world.cornered():
            left = [VAULT]
        return do_beside(world, left, {"do": "cut"})
    if world.cornered():
        return walk(world, {world.village}) or WAIT
    ripe = [
        p for p, t in tiles.items()
        if t.building == "plot" and world.turn >= t.fruit_turn
    ]
    if food(c) < 2 and ripe:
        return do_beside(world, ripe, {"do": "take", "item": "crop"})
    free = [p for p in PLOTS if tiles[p].kind == "soil" and not tiles[p].building]
    overgrown = [p for p in free if tiles[p].level]
    if overgrown:
        return do_beside(world, overgrown, {"do": "cut"})
    if free and not c.hungry:
        return do_beside(world, free, {"do": "build", "what": "plot"})
    return WAIT


LIVES = {"befriend": befriend, "push-back": push_back}
FINAL_NOTES = {
    "befriend": "Give them water. They feed you, and they remember your children.",
    "push-back": "We opened the door. Live on the crops and stay clear of the vines.",
}


RAVEN_EVERY = 10


def choose(world, way):
    """A colonist's whole turn: the action, a final note and the free extras."""
    c = world.current
    at_peace = not world.cornered() and not c.hungry
    if at_peace and food(c) > 1 and world.tiles[c.pos].notes:
        action = {"do": "take", "item": "note"}
    else:
        action = LIVES[way](world)
        if action == WAIT and at_peace:
            if c.notes:
                action = walk(world, {world.village}) or WAIT
            elif c.pos == world.village and len(c.read) < len(world.library):
                action = {"do": "research"}
    return action, FINAL_NOTES[way], talk(world, c)


def talk(world, c):
    """The elder asks for news now and then, and the hungry are fed."""
    extras = {}
    hungry = [o for o in world.company(c) if o.hungry and not food(o)]
    if hungry and food(c) > 1:
        gift = next(f for f in FOODS if c.items[f])
        extras["start"] = {"to": hungry[0].name, "give": {gift: 1}}
    if world.role(c) == ELDER:
        others = world.colonists[1:]
        if others and world.turn % RAVEN_EVERY == 0:
            other = others[world.turn // RAVEN_EVERY % len(others)]
            extras["raven"] = {"to": other.name, "say": "How are the vines?"}
    elif world.raven_with == c.name:
        mood = "trembling" if world.trembling() else "calm"
        mood = "fighting" if world.cornered() else mood
        extras["raven"] = {"say": f"The vines are {mood}."}
    return extras or None


def play(world, way, turns):
    """Let every colonist follow one way of life for a number of turns."""
    last = world.turn + turns
    while world.turn < last:
        world.act(*choose(world, way))
    return world
