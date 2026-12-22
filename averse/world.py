"""The true rules of the vine world.

Agents never see this file. They send actions to World.act and get back what
happened. Life spans are the only random part and come from the saved seed, so
the same seed and actions always give the same world.
"""

import random
import re
from collections import Counter
from dataclasses import dataclass, field

from averse import first_colony

SPROUT, GROWN, THICKET = 1, 2, 3
LIFE_SPAN = (54, 66)
FOUNDER_AGES = (45, 30, 15, 0)
START_RATIONS = 4
MEAL_EVERY = 5
REGROW_EVERY = 3
FRUIT_EVERY = 5
RECOVER_EVERY = 5
FAVOUR_LIMIT = 5
FRIEND = 3
FIGHT_TURNS = 10
FIGHT_SPROUTS = 2
WON_TILE_LEVEL = 2
ASH_TURNS = 5
SIGHT = 2
NOTE_WORDS = 100
STORE_LIMIT = 10
SUN_REACH = 2
RAIN_EVERY = 5

TREASURE_POINTS = 5
DISCOVERY_POINTS = 1
HELP_POINTS = 1

FOODS = ("fruit", "crop", "ration")
GIFTS = {"water": 1, "compost": 2}
RECIPES = {("fibre", "resin"): "torch", ("ash", "fruit"): "compost"}
BUILDINGS = {
    "trellis": {"fibre": 3},
    "cistern": {"fibre": 2, "resin": 2},
    "storehouse": {"fibre": 4, "resin": 1},
    "plot": {},  # only once the seed vault is open
}
NAMES = (
    "Ælfgifu", "Beornwyn", "Ceolfrith", "Dunstan", "Eadgyth", "Frithuric",
    "Godwin", "Hild", "Ine", "Leofric", "Mildrith", "Osthryth",
    "Rædwald", "Sigeberht", "Tilred", "Wulfstan",
)
ELDER, PAIR, YOUNGEST = "elder", "working pair", "youngest"

# What a colonist sees when trying an item on something. Nothing changes.
TEST_RESULTS = {
    ("water", "vine"): "The vine leans toward the water.",
    ("compost", "vine"): "The vine leans hard toward the compost.",
    ("ash", "vine"): "The tip of the vine draws back from the ash.",
    ("torch", "vine"): "The vine flinches from the torch.",
    ("resin", "vine"): "The vine seals the spot, as if it were its own wound.",
    ("ash", "soil"): "The ash lies on top. A little of it starts to sink in.",
    ("water", "soil"): "The ground drinks it and nothing else happens.",
}


class Refused(Exception):
    """An action the world does not allow. The message is shown to the agent."""


@dataclass
class Tile:
    kind: str = "soil"  # soil, rock, water or village
    level: int = 0
    stand: int | None = None
    fruit_turn: int = 0  # first turn on which this tile bears fruit
    ash: int = 0  # turns for which ash still blocks the vines
    fertile: bool = False  # old ash: vines regrow two levels at a time
    items: Counter = field(default_factory=Counter)
    notes: list = field(default_factory=list)
    treasure: str | None = None
    vault: int | None = None  # the stand whose roots hold the treasure shut
    building: str | None = None
    builder: str | None = None
    store: Counter = field(default_factory=Counter)

    @property
    def deep(self):
        return self.vault is not None


@dataclass
class Stand:
    heart: tuple
    home: dict  # position -> the level it regrows to
    fight: int = 0  # turns of fighting left; above 0 means cornered


@dataclass
class Colonist:
    name: str
    pos: tuple
    age: int
    span: int
    arrived: int
    favour: list
    last_harm: list
    items: Counter = field(default_factory=lambda: Counter(ration=START_RATIONS))
    notes: list = field(default_factory=list)  # picked up, not yet delivered
    read: set = field(default_factory=set)  # places on the library shelf
    heard: list = field(default_factory=list)  # passed to them since their turn
    hungry: bool = False
    held: bool = False
    walking: bool = False  # between the two actions of the walker frame
    gathered: bool = False  # spent an action of this turn on food or water
    turns: int = 0
    easy: int = 0

    @property
    def last_turn(self):
        return self.age >= self.span - 1


def parse(name):
    """Turn a tile name such as "C3" into (column, row)."""
    if not isinstance(name, str) or not re.fullmatch("[A-Za-z][0-9]{1,2}", name):
        raise Refused(f"{name!r} is not a tile. Tiles look like C3.")
    return ord(name[0].upper()) - ord("A"), int(name[1:]) - 1


def label(pos):
    return f"{chr(ord('A') + pos[0])}{pos[1] + 1}"


def distance(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def listed(names):
    """Join names as in "Godwin, Hild and Ine"."""
    *first, last = names
    return f"{', '.join(first)} and {last}" if first else last


def describe_note(note):
    kind = "final note" if note["final"] else "note"
    return f"{note['by']}’s {kind}" if note["by"] else f"an old {kind}"


def reading_order(pos):
    return pos[1], pos[0]


class World:
    def __init__(self, seed, founder_ages=FOUNDER_AGES, scenario=first_colony):
        self.seed = seed
        self.founder_ages = tuple(sorted(founder_ages, reverse=True))
        self.scenario = scenario
        self.turn = 1
        self.arrivals = 0
        self._order = {}  # name -> order of arrival
        self.actions = []  # everything needed to replay this world
        self.events = []
        self.on_event = None  # called after each event, so a viewer can look
        self.library = []  # notes brought to the village
        self.notebook = []  # the shared notebook, kept in the library
        self.raven_with = None  # who may answer by raven; None when at home
        self.opened = set()
        self.sun = None  # where the old sun shines
        self.held_last = set()  # held at the end of the previous turn
        self.lives = []  # finished lives
        self.legacy = []  # what each colonist added for those who follow
        self._load(scenario)
        # Always oldest first, which is also the order in which they act.
        self.colonists = [self._arrive(age, None) for age in self.founder_ages]
        for c in self.colonists:
            self._record(c.name, "Arrives in the village.")
        self._next = 0

    def _load(self, scenario):
        self.tiles, self.stands = {}, []
        for y, row in enumerate(scenario.GRID):
            for x, mark in enumerate(row):
                kind = {"#": "rock", "W": "water", "V": "village"}.get(mark, "soil")
                self.tiles[x, y] = Tile(kind)
                if mark == "V":
                    self.village = x, y
                if mark == "H":
                    self.stands.append(Stand((x, y), {}))
        for (x, y), tile in self.tiles.items():
            mark = scenario.GRID[y][x]
            if mark == "H" or mark.isdecimal():
                tile.level = THICKET if mark == "H" else int(mark)
                tile.stand = min(
                    range(len(self.stands)),
                    key=lambda n: distance(self.stands[n].heart, (x, y)),
                )
                self.stands[tile.stand].home[x, y] = tile.level
        for name, text in scenario.NOTES.items():
            self.tiles[parse(name)].notes.append(self._note(text))
        for name, (treasure, depth) in scenario.TREASURES.items():
            tile = self.tiles[parse(name)]
            tile.treasure = treasure
            tile.vault = tile.stand if depth == "deep" else None

    # Reading the world

    @property
    def current(self):
        """The colonist whose action comes next."""
        return self.colonists[self._next]

    def role(self, c):
        if c is self.colonists[0]:
            return ELDER
        return YOUNGEST if c is self.colonists[-1] else PAIR

    @property
    def raven_at(self):
        """The colonist the raven is with."""
        return self._living(self.raven_with) or self.colonists[0]

    @staticmethod
    def _actions(c):
        return 2 if c.items["walker frame"] > 0 else 1

    def _living(self, name):
        return next((c for c in self.colonists if c.name == name), None)

    def company(self, c):
        """The others on the same tile."""
        return [o for o in self.colonists if o is not c and o.pos == c.pos]

    def neighbours(self, pos):
        x, y = pos
        around = ((x, y - 1), (x - 1, y), (x + 1, y), (x, y + 1))
        return [p for p in around if p in self.tiles]

    def size(self, stand=0):
        return sum(t.level > 0 and t.stand == stand for t in self.tiles.values())

    def cornered(self, stand=0):
        return self.stands[stand].fight > 0

    def trembling(self, stand=0):
        full = len(self.stands[stand].home)
        return not self.cornered(stand) and self.size(stand) * 4 < full * 3

    def status(self):
        """What the current colonist knows without spending an action."""
        c = self.current
        tile = self.tiles[c.pos]
        known = {
            "turn": self.turn,
            "name": c.name,
            "at": label(c.pos),
            "age": c.age,
            "role": self.role(c),
            "colony": {o.name: self.role(o) for o in self.colonists},
            "here": [o.name for o in self.company(c)],
            "heard": list(c.heard),
            "raven": c is self.raven_at,
            "items": dict(+c.items),
            "carried_notes": [describe_note(n) for n in c.notes],
            "notes_here": [describe_note(n) for n in tile.notes],
            "hungry": c.hungry,
            "held": c.held,
            "last_turn": c.last_turn,
            "actions_left": 1 if c.walking or c.held else self._actions(c),
            "opening_clue": self.scenario.OPENING_CLUE,
        }
        if c.pos == self.village:
            known["library"] = [
                {"number": i + 1, "note": describe_note(n), "read": i in c.read}
                for i, n in enumerate(self.library)
            ]
        return known

    def scores(self):
        """Comfort and legacy of each life, in order of arrival.

        The share of easy turns says how comfortable a life was. Legacy is
        what it added for others, and can keep growing after death.
        """
        living = [self._life(c) for c in self.colonists if c.turns]
        lives = sorted(self.lives + living, key=lambda life: life["order"])
        return [
            {**life, "legacy": sum(
                gain["points"] for gain in self.legacy if gain["by"] == life["name"]
            )}
            for life in lives
        ]

    def _credit(self, name, what, points):
        """Add to a colonist's legacy. Nothing counts twice."""
        if all((gain["by"], gain["what"]) != (name, what) for gain in self.legacy):
            self.legacy.append(
                {"turn": self.turn, "by": name, "what": what, "points": points}
            )

    def _discover(self, c, what):
        """Credit the first colonist who makes something happen."""
        what = f"discovered: {what}"
        if all(gain["what"] != what for gain in self.legacy):
            self._credit(c.name, what, DISCOVERY_POINTS)

    def _helped(self, c, tile):
        """Credit a builder, once per kind of building and later colonist."""
        if tile.builder and self._order[c.name] > self._order[tile.builder]:
            self._credit(
                tile.builder, f"{tile.building} helped {c.name}", HELP_POINTS
            )

    def _life(self, c):
        return {
            "order": self._order[c.name],
            "name": c.name,
            "arrived": c.arrived,
            "turns": c.turns,
            "easy": c.easy,
            "share": c.easy / c.turns,
        }

    # Saving, rewinding and rerunning

    def save(self):
        """A JSON-ready record that load turns back into this world."""
        return {
            "seed": self.seed,
            "founder_ages": list(self.founder_ages),
            "actions": self.actions,
        }

    @classmethod
    def load(cls, saved, before_turn=None, scenario=first_colony):
        """Replay a saved world, stopping when before_turn is reached."""
        world = cls(saved["seed"], saved["founder_ages"], scenario)
        for choice in saved["actions"]:
            if before_turn is not None and world.turn >= before_turn:
                break
            world.act(*choice)
        return world

    # Acting

    def act(self, action, final_note=None, extras=None):
        """Play the current colonist's turn, then pass to the next one.

        A refused action still uses the turn. final_note counts only on a
        colonist's last turn, and is kept even if they are held or hungry.

        extras are free and can hold up to three things:
        - "raven": {"say": text}, with "to": name when the elder sends it
        - "start" and "end": {"to": name, "say": text, "give": {item: count}}
          for someone on the same tile before or after the action

        The wearer of the walker frame acts twice in a row. "raven" and "start"
        go with the first action, "end" and the final note with the second.
        """
        c = self.current
        choice = [action, final_note, extras]
        self.actions.append(choice if extras is not None else choice[:2])
        calm = [stand for stand in self.stands if not stand.fight]
        problems = []
        if extras is not None and not isinstance(extras, dict):
            problems.append("Extras need the form {'end': {...}}.")
            extras = None
        extras = extras or {}
        self._try(problems, self._fly, c, extras.get("raven"))
        self._try(problems, self._pass, c, extras.get("start"), "start")
        was_held = c.held
        more = not c.walking and not was_held and self._actions(c) > 1
        if was_held:
            result = {"ok": False, "text": "The vines hold you. You cannot act."}
        else:
            try:
                result = {"ok": True, **self._perform(c, action)}
            except Refused as refusal:
                result = {"ok": False, "text": str(refusal)}
        c.gathered |= isinstance(action, dict) and action.get("do") == "take" and (
            action.get("item") in FOODS + ("water",)
        )
        self._record(c.name, result["text"], action, result.get("quote"))
        for stand in calm:
            if stand.fight:
                self._record("vines", f"The stand at {label(stand.heart)} is "
                                      "cornered and starts to fight.")
        if more and extras.get("end") is not None:
            problems.append("You have another action before your turn ends.")
        elif not more:
            self._try(problems, self._pass, c, extras.get("end"), "end")
            if c.last_turn and isinstance(final_note, str) and final_note.strip():
                self._leave_final_note(c, final_note)
        if problems:
            result["also_refused"] = problems
        c.walking = more
        if not more:
            self._finish(c, was_held)
        return result

    def _finish(self, c, was_held):
        """Close a colonist's turn and pass to the next one."""
        c.turns += 1
        c.easy += not (c.hungry or was_held or c.gathered)
        c.held = c.gathered = False
        c.heard = []
        if self.raven_with == c.name:
            self.raven_with = None
        self._next += 1
        if self._next == len(self.colonists):
            self._end_turn()

    def _record(self, who, text, action=None, quote=None, passed=None):
        self.events.append({
            "turn": self.turn, "who": who, "text": text, "action": action,
            "quote": quote, "passed": passed,
        })
        if self.on_event:
            self.on_event()

    # The free extras

    @staticmethod
    def _try(problems, do, c, wish, *more):
        """Do a free extra. A refusal is reported and costs nothing."""
        if wish is None:
            return
        try:
            if not isinstance(wish, dict):
                raise Refused("Passing something needs the form {'say': '...'}.")
            do(c, wish, *more)
        except Refused as refusal:
            problems.append(str(refusal))

    def _words(self, wish):
        words = wish.get("say")
        if words is None:
            return None
        if not isinstance(words, str) or not words.strip():
            raise Refused("A message needs words.")
        return self._short(words)

    def _fly(self, c, wish):
        """The elder sends the raven, or the one it is with answers."""
        if c.walking:
            raise Refused("The raven flies only at the start of your turn.")
        words = self._words(wish)
        if words is None:
            raise Refused("The raven carries only words.")
        if wish.get("give"):
            raise Refused("The raven cannot carry food or resources.")
        elder = self.colonists[0]
        if c is elder:
            other = self._living(wish.get("to"))
            if other is None or other is c:
                raise Refused("The raven needs the name of another colonist.")
            self.raven_with = other.name
            text, how = f"Sends the raven to {other.name}.", "raven"
        elif self.raven_with == c.name:
            other = elder
            self.raven_with = None
            text, how = "Answers by raven.", "answer"
        else:
            raise Refused("The raven is not with you.")
        other.heard.append({"from": c.name, "say": words, "by": "raven"})
        self._record(c.name, text, quote=words, passed={"to": other.name, "how": how})

    def _pass(self, c, wish, when):
        """Hand words, food or resources to someone on the same tile."""
        if when == "start" and c.walking:
            raise Refused("Your turn has already started.")
        words, gift = self._words(wish), wish.get("give") or {}
        other = self._living(wish.get("to"))
        if other is None or other not in self.company(c):
            raise Refused(f"{wish.get('to')} is not on your tile.")
        if not isinstance(gift, dict) or not all(
            isinstance(item, str) and type(count) is int and count > 0
            for item, count in gift.items()
        ):
            raise Refused("A gift needs the form {'water': 1}.")
        if not gift and words is None:
            raise Refused("There is nothing to pass.")
        self._spend(c, gift)
        other.items.update(gift)
        what = [f"{count} {item}" for item, count in gift.items()]
        did = f"giving {listed(what)}" if gift else "passing a message"
        other.heard.append(
            {"from": c.name, "say": words, "give": dict(gift), "by": "hand"}
        )
        self._record(
            c.name, f"{when.capitalize()}s the turn by {did} to {other.name}.",
            quote=words, passed={"to": other.name, "how": when},
        )

    def _leave_final_note(self, c, text):
        """It stays where they die, until someone picks it up."""
        note = self._note(text, c, final=True)
        if c.pos == self.village:
            self.library.append(note)
            text = "Leaves a final note in the village. It goes straight to the library."
        else:
            self.tiles[c.pos].notes.append(note)
            text = "Leaves a final note."
        self._record(c.name, text, quote=note["text"])

    def _perform(self, c, action):
        if not isinstance(action, dict):
            raise Refused("An action needs the form {'do': 'look'}.")
        verbs = {
            "look": self._look, "move": self._move, "take": self._take,
            "test": self._test, "cut": self._cut, "burn": self._burn,
            "give": self._give, "combine": self._combine, "dig": self._dig,
            "build": self._build, "write_note": self._write_note,
            "research": self._research,
            "wait": lambda c, action: {"text": "Time passes."},
        }
        verb = action.get("do")
        if not isinstance(verb, str) or verb not in verbs:
            raise Refused(f"There is no action {verb!r}. Try: {', '.join(verbs)}.")
        if c.hungry and verb in ("burn", "dig", "combine", "build"):
            raise Refused(f"You are too hungry to {verb}.")
        return verbs[verb](c, action)

    def _reach(self, c, action, here=True):
        pos = parse(action.get("at"))
        if pos not in self.tiles:
            raise Refused(f"{label(pos)} is off the map.")
        if distance(c.pos, pos) > 1 or (pos == c.pos and not here):
            raise Refused(f"{label(pos)} is not next to you.")
        return pos, self.tiles[pos]

    def _vine(self, c, action):
        pos, tile = self._reach(c, action, here=False)
        if not tile.level:
            raise Refused(f"There is no vine at {label(pos)}.")
        return pos, tile

    def _spend(self, c, cost):
        short = [f"{n} {item}" for item, n in cost.items() if c.items[item] < n]
        if short:
            raise Refused(f"You need {' and '.join(short)}.")
        c.items.subtract(cost)

    def _held_item(self, c, action):
        item = action.get("item")
        if not isinstance(item, str) or c.items[item] < 1:
            raise Refused(f"You have no {item}.")
        return item

    def _look(self, c, action):
        seen, stands = {}, set()
        for pos in sorted(self.tiles, key=reading_order):
            if distance(c.pos, pos) <= SIGHT:
                seen[label(pos)] = self._describe(pos)
                if self.tiles[pos].level:
                    stands.add(self.tiles[pos].stand)
        result = {"text": "You look around.", "tiles": seen, "stands": []}
        for number in sorted(stands):
            view = {"mood": "calm"}
            if self.trembling(number):
                view["mood"] = "the leaves shake"
            if self.cornered(number):
                view["mood"] = "the vines are fighting"
            if "far-glass" in self.opened:
                view["tiles"] = self.size(number)
                view["home"] = len(self.stands[number].home)
            result["stands"].append(view)
        if "map table" in self.opened:
            result["buried"] = {
                label(p): t.treasure for p, t in self.tiles.items() if t.treasure
            }
        return result

    def _describe(self, pos):
        tile = self.tiles[pos]
        seen = {"ground": tile.kind}
        if tile.level:
            seen["vine"] = {1: "sprout", 2: "grown", 3: "thicket"}[tile.level]
            seen["fruit"] = self.has_fruit(tile)
        if tile.ash:
            seen["ash"] = True
        if tile.building:
            seen["building"] = tile.building
        if +tile.store:
            seen["stored"] = dict(+tile.store)
        if +tile.items:
            seen["items"] = dict(+tile.items)
        if tile.notes:
            seen["notes"] = [describe_note(n) for n in tile.notes]
        people = [c.name for c in self.colonists if c.pos == pos]
        if people:
            seen["people"] = people
        return seen

    def _move(self, c, action):
        pos = parse(action.get("to"))
        if pos not in self.tiles or distance(c.pos, pos) != 1:
            raise Refused(f"{label(pos)} is not next to you.")
        tile = self.tiles[pos]
        if tile.kind in ("rock", "water"):
            raise Refused(f"There is {tile.kind} at {label(pos)}.")
        if tile.level == THICKET and not self.welcome(c, tile.stand):
            raise Refused(f"The thicket at {label(pos)} does not let you through.")
        if tile.level == THICKET:
            self._discover(c, "thickets open for friends")
        c.pos = pos
        if pos == self.village:
            return {"text": f"Returns to the village.{self._deliver(c)}"}
        found = []
        if self.company(c):
            found.append(f"sees {listed([o.name for o in self.company(c)])}")
        if tile.notes:
            final = any(n["final"] for n in tile.notes)
            found.append(f"finds a {'final note' if final else 'note'}")
        there = f" and {' and '.join(found)} there" if found else ""
        return {"text": f"Moves to {label(pos)}{there}."}

    def _deliver(self, c):
        """Notes go to the library by themselves."""
        told = ""
        for note in c.notes:
            told += f" {describe_note(note)[0].upper()}{describe_note(note)[1:]}"
            told += " goes to the library."
            c.read.add(len(self.library))
            self.library.append(note)
        c.notes = []
        return told

    def _pick_up(self, c, action):
        """Notes are found by standing on their tile. Final notes come first."""
        tile = self.tiles[c.pos]
        if "at" in action and parse(action["at"]) != c.pos:
            raise Refused("You have to stand on a note's tile to pick it up.")
        if not tile.notes:
            raise Refused(f"There is no note at {label(c.pos)}.")
        note = min(tile.notes, key=lambda n: not n["final"])
        tile.notes.remove(note)
        c.notes.append(note)
        return {"text": f"Picks up {describe_note(note)}.", "quote": note["text"]}

    def _in_village(self, c):
        if c.pos != self.village:
            raise Refused("You have to be in the village for that.")

    def _research(self, c, action):
        """Read one shelved note, or the whole shared notebook."""
        self._in_village(c)
        text, pick = "Researches in the library.", action.get("note")
        if pick == "notebook":
            return {"text": text, "notebook": list(self.notebook)}
        if pick is None:
            unread = [i for i in range(len(self.library)) if i not in c.read]
            if not unread:
                raise Refused("You have read every note in the library.")
            pick = unread[-1] + 1
        if type(pick) is not int or not 1 <= pick <= len(self.library):
            raise Refused("The library has no such note.")
        note = self.library[pick - 1]
        c.read.add(pick - 1)
        return {"text": text, "note": describe_note(note), "quote": note["text"]}

    def welcome(self, c, stand):
        return c.favour[stand] >= FRIEND and not self.cornered(stand)

    def has_fruit(self, tile):
        return tile.level >= GROWN and self.turn >= tile.fruit_turn

    def _take(self, c, action):
        if action.get("item") == "note":
            return self._pick_up(c, action)
        pos, tile = self._reach(c, action)
        item = action.get("item")
        where = label(pos)
        if item == "water" and (tile.kind == "water" or tile.building == "cistern"):
            self._helped(c, tile)
        elif item == "fruit" and tile.level and not tile.items["fruit"]:
            trellises = [
                self.tiles[p] for p in self.neighbours(pos)
                if self.tiles[p].building == "trellis"
            ]
            friend = self.welcome(c, tile.stand)
            if self.cornered(tile.stand) or not (trellises or friend):
                raise Refused(f"The vine at {where} closes over its fruit.")
            if not self.has_fruit(tile):
                raise Refused(f"There is no fruit at {where} now.")
            if friend:
                self._discover(c, "vines feed their friends")
            else:
                self._helped(c, trellises[0])
            tile.fruit_turn = self.turn + FRUIT_EVERY
        elif item == "crop" and tile.building == "plot":
            if self.turn < tile.fruit_turn:
                raise Refused(f"The crop at {where} is not ripe yet.")
            self._helped(c, tile)
            tile.fruit_turn = self.turn + FRUIT_EVERY
        elif item == "ash" and tile.ash:
            tile.ash = 0
        elif isinstance(item, str) and tile.items[item] > 0:
            tile.items[item] -= 1
        elif isinstance(item, str) and tile.store[item] > 0:
            tile.store[item] -= 1
            self._helped(c, tile)
        else:
            raise Refused(f"There is no {item} to take at {where}.")
        c.items[item] += 1
        return {"text": f"Takes {item} from {where}."}

    def _test(self, c, action):
        item = self._held_item(c, action)
        pos, tile = self._reach(c, action)
        target = "vine" if tile.level else tile.kind
        seen = TEST_RESULTS.get((item, target), "Nothing happens.")
        return {"text": f"Tries {item} on the {target} at {label(pos)}. {seen}"}

    def _harm(self, c, stand, cost):
        c.favour[stand] = max(-FAVOUR_LIMIT, c.favour[stand] - cost)
        c.last_harm[stand] = self.turn
        grove = self.stands[stand]
        if not grove.fight and self.size(stand) * 2 < len(grove.home):
            grove.fight = FIGHT_TURNS
            self._discover(c, "cornered vines fight")

    def _cut(self, c, action):
        pos, tile = self._vine(c, action)
        if pos == self.stands[tile.stand].heart:
            raise Refused("The blade does not bite. This is the heart of the stand.")
        gained = Counter(fibre=1, resin=int(tile.level >= GROWN))
        tile.level -= 1
        c.items.update(gained)
        self._harm(c, tile.stand, 1)
        return {"text": f"Cuts the vine at {label(pos)} and gains {' and '.join(+gained)}."}

    def _burn(self, c, action):
        pos, tile = self._vine(c, action)
        if pos == self.stands[tile.stand].heart:
            raise Refused("The fire will not take. This is the heart of the stand.")
        self._spend(c, {"torch": 1})
        tile.level, tile.ash = 0, ASH_TURNS
        self._discover(c, "fire clears vines")
        self._harm(c, tile.stand, 3)
        return {"text": f"Burns the vine at {label(pos)}. Ash covers the tile."}

    def _give(self, c, action):
        item = self._held_item(c, action)
        pos, tile = self._reach(c, action)
        if tile.building == "storehouse" and item in FOODS:
            if sum(tile.store.values()) >= STORE_LIMIT:
                raise Refused("The storehouse is full.")
            tile.store[item] += 1
            c.items[item] -= 1
            return {"text": f"Stores {item} at {label(pos)}."}
        pos, tile = self._vine(c, action)
        if item not in GIFTS:
            raise Refused(f"The vine does not want {item}.")
        c.items[item] -= 1
        raised = c.favour[tile.stand] + GIFTS[item]
        c.favour[tile.stand] = min(FAVOUR_LIMIT, raised)
        return {"text": f"Gives {item} to the vine at {label(pos)}."}

    def _combine(self, c, action):
        items = action.get("items")
        if (
            not isinstance(items, list)
            or len(items) != 2
            or not all(isinstance(i, str) for i in items)
        ):
            raise Refused("Combine needs a list of two items.")
        self._spend(c, Counter(items))
        made = RECIPES.get(tuple(sorted(items)))
        if not made:
            c.items.update(items)
            raise Refused(f"{items[0]} and {items[1]} do not combine.")
        c.items[made] += 1
        self._discover(c, f"how to make {made}")
        return {"text": f"Combines {items[0]} and {items[1]} into {made}."}

    def _dig(self, c, action):
        pos, tile = self._reach(c, action)
        if tile.kind in ("rock", "water"):
            raise Refused(f"You cannot dig in {tile.kind}.")
        if tile.level or tile.building:
            raise Refused(f"{label(pos)} is not bare.")
        if not tile.treasure:
            raise Refused(f"Nothing is buried at {label(pos)}.")
        if tile.vault is not None and not self.cornered(tile.vault):
            raise Refused(f"There is a door under {label(pos)}, but roots hold it shut.")
        found, tile.treasure = tile.treasure, None
        self.opened.add(found)
        self._credit(c.name, f"opened the {found}", TREASURE_POINTS)
        if found == "old sun":
            self.sun = pos
        if found == "walker frame":
            c.items[found] += 1
        gift = {
            "far-glass": "Looking at a stand now shows how many tiles it holds "
                         "and how many it calls home.",
            "seed vault": "Anyone can now build a plot on bare ground for free. "
                          "It bears a crop every 5 turns.",
            "map table": "Looking around now also shows where every other "
                         "treasure is buried.",
            "rain engine": "It waters every stand, and the vines slowly warm "
                           "to everyone.",
            "old sun": "Vines can no longer grow within 2 tiles of it.",
            "walker frame": "Whoever carries it takes two actions a turn.",
        }[found]
        return {"text": f"Opens the {found} at {label(pos)}! {gift}"}

    def _build(self, c, action):
        what = action.get("what")
        if not isinstance(what, str) or what not in BUILDINGS or (
            what == "plot" and "seed vault" not in self.opened
        ):
            raise Refused(f"You do not know how to build {what!r}.")
        pos, tile = self._reach(c, action)
        if tile.kind != "soil" or tile.level or tile.building:
            raise Refused(f"{label(pos)} is not bare ground.")
        self._spend(c, BUILDINGS[what])
        tile.building, tile.builder = what, c.name
        if what == "plot":
            tile.fruit_turn = self.turn + FRUIT_EVERY
        return {"text": f"Builds a {what} at {label(pos)}."}

    def _write_note(self, c, action):
        text = action.get("text")
        if not isinstance(text, str) or not text.strip():
            raise Refused("A note needs text.")
        note = self._note(text, c)
        if action.get("where", "notebook") == "tile":
            if c.pos == self.village:
                raise Refused("In the village, write in the shared notebook.")
            self.tiles[c.pos].notes.append(note)
            return {"text": f"Leaves a note at {label(c.pos)}.", "quote": note["text"]}
        self._in_village(c)
        self.notebook.append(note)
        return {"text": "Writes in the shared notebook.", "quote": note["text"]}

    @staticmethod
    def _short(text):
        return " ".join(text.split()[:NOTE_WORDS])

    def _note(self, text, c=None, final=False):
        """A note by a colonist, or by the first colony if none is given."""
        return {
            "turn": self.turn if c else 0, "by": c.name if c else None,
            "age": c.age if c else None, "final": final, "text": self._short(text),
        }

    # The end of a turn

    def _end_turn(self):
        held_before, self.held_last = self.held_last, set()
        for number, stand in enumerate(self.stands):
            if stand.fight:
                self._fight(number, stand, held_before)
            elif self.turn % REGROW_EVERY == 0:
                self._regrow(number, stand)
        for tile in self.tiles.values():
            if tile.ash:
                tile.ash -= 1
                tile.fertile = tile.fertile or tile.ash == 0
        for c in self.colonists:
            self._eat(c)
            self._forgive(c)
            if "rain engine" in self.opened and self.turn % RAIN_EVERY == 0:
                c.favour = [min(FAVOUR_LIMIT, f + 1) for f in c.favour]
            c.age += 1
        self._bury_the_dead()
        self.turn += 1
        self._next = 0

    def _bury_the_dead(self):
        group = list(self.colonists)
        dead = [c for c in group if c.age >= c.span]
        if not dead:
            return
        roles = {c.name: self.role(c) for c in group}
        for c in dead:
            self._record(c.name, f"Dies of old age at {c.age}.")
            self.lives.append(self._life(c))
            self.tiles[c.pos].items.update(+c.items)
            self.tiles[c.pos].notes += c.notes
        newcomers = [self._arrive(0, group) for _ in dead]
        self.colonists = [c for c in group if c not in dead] + newcomers
        for c in self.colonists[:-len(dead)]:
            role = self.role(c)
            if role == roles[c.name]:
                continue
            if role == ELDER:
                self._record(c.name, "Is now the elder. The raven flies to meet them.")
            elif role == PAIR:
                pair = [o.name for o in self.colonists if self.role(o) == PAIR]
                others = [name for name in pair if name != c.name]
                self._record(c.name, f"Joins {listed(others)} in the working pair."
                             if others else "Joins the working pair.")
        for c in newcomers:
            self._record(c.name, "Arrives in the village.")

    def _arrive(self, age, group):
        """A new colonist. The vines treat them as they treated the group."""
        number = self.arrivals
        self.arrivals += 1
        name = NAMES[number % len(NAMES)]
        if number >= len(NAMES):
            name = f"{name} {number // len(NAMES) + 1}"
        self._order[name] = number
        favour = [0] * len(self.stands)
        if group:
            favour = [
                int(sum(c.favour[s] for c in group) / len(group))
                for s in range(len(self.stands))
            ]
        # The first turn a newcomer can act on is the one after this.
        arrived = self.turn + 1 if group else self.turn
        span = random.Random(f"{self.seed}:{number}").randint(*LIFE_SPAN)
        return Colonist(
            name, self.village, age, span, arrived, favour,
            [arrived - 1] * len(self.stands),
        )

    def _eat(self, c):
        if self.turn % MEAL_EVERY and not c.hungry:
            return
        food = next((f for f in FOODS if c.items[f] > 0), None)
        if food:
            c.items[food] -= 1
        elif not c.hungry:
            self._record(c.name, "Has nothing to eat and goes hungry.")
        c.hungry = food is None

    def _forgive(self, c):
        for s, favour in enumerate(c.favour):
            quiet = self.turn - c.last_harm[s]
            if favour < 0 and quiet and quiet % RECOVER_EVERY == 0:
                c.favour[s] += 1

    def _can_grow(self, pos, stand):
        """Whether vines may grow here, leaving buildings aside."""
        tile = self.tiles[pos]
        return (
            tile.kind == "soil"
            and not tile.ash
            and not (self.sun and distance(pos, self.sun) <= SUN_REACH)
            and tile.stand in (None, stand)
            and all(c.pos != pos for c in self.colonists)
        )

    def _beside(self, pos, stand):
        return any(
            self.tiles[p].level and self.tiles[p].stand == stand
            for p in self.neighbours(pos)
        )

    def _regrow(self, number, stand):
        choices = [
            pos for pos, full in stand.home.items()
            if self.tiles[pos].level < full
            and not self.tiles[pos].building
            and self._can_grow(pos, number)
            and (self.tiles[pos].level or self._beside(pos, number))
        ]
        if choices:
            pos = min(choices, key=lambda p: (self.tiles[p].level, reading_order(p)))
            tile = self.tiles[pos]
            tile.level = min(stand.home[pos], tile.level + 1 + tile.fertile)

    def _fight(self, number, stand, held_before):
        for _ in range(FIGHT_SPROUTS):
            targets = [c.pos for c in self.colonists]
            targets += [p for p, t in self.tiles.items() if t.building]
            choices = [
                pos for pos, tile in self.tiles.items()
                if not tile.level
                and self._can_grow(pos, number)
                and self._beside(pos, number)
            ]
            if not choices:
                break
            pos = min(choices, key=lambda p: (
                min(distance(p, t) for t in targets), reading_order(p)
            ))
            tile = self.tiles[pos]
            tile.level, tile.stand = SPROUT + tile.fertile, number
            if tile.building:
                self._record("vines", f"Destroy the {tile.building} at {label(pos)}.")
                tile.building = tile.builder = None
                tile.items.update(+tile.store)
                tile.store.clear()
        self._hold(number, held_before)
        stand.fight -= 1
        if not stand.fight:
            self._settle(number, stand)

    def _hold(self, number, held_before):
        reachable = [
            c for c in self.colonists
            if c.name not in held_before | self.held_last
            and not c.last_turn
            and c.pos != self.village
            and (self.tiles[c.pos].level and self.tiles[c.pos].stand == number
                 or self._beside(c.pos, number))
        ]
        if reachable:
            reachable[0].held = True
            self.held_last.add(reachable[0].name)
            self._record("vines", f"Take hold of {reachable[0].name}.")

    def _settle(self, number, stand):
        """The fight is over: whatever the stand holds now is its home."""
        old = stand.home
        stand.home = {}
        for pos, tile in self.tiles.items():
            if tile.stand != number:
                continue
            if tile.level:
                stand.home[pos] = max(tile.level, old.get(pos, WON_TILE_LEVEL))
            else:
                tile.stand = None
        self._record("vines", f"The stand at {label(stand.heart)} settles down. "
                              f"Its home is now {len(stand.home)} tiles.")
