"""The true rules of the color world.

Agents never see this file. They send actions to World.act and get back what
happened. Nothing is random, so the same actions always give the same world.

A square is (x, y, z), counted from home at (0, 0, 0). y is height.
"""

import math
from collections import Counter
from dataclasses import dataclass, field

REACH = 4  # squares from home to each side of the grid
HOME = (0, 0, 0)
FADE_AFTER = 16
START_ZEN = 20
LIVING_COST = 1
EMPTY_COST = 1
TRY_COST = 2
TOLERANCE = 15  # degrees a hue may sit from its place in a scheme
NAMES = ("Beornwyn", "Ceolfrith", "Dunstan", "Eadgyth")
ELDER, PAIR, YOUNGEST = "elder", "working pair", "youngest"


@dataclass(frozen=True)
class Kind:
    angles: tuple  # the hue of each color, in degrees from the first
    pay: int  # zen for everyone each turn
    holds: float  # turns until it wears out
    fills: bool = True  # also keeps everything between its colors


SCHEMES = {
    "monochrome": Kind((0, 0, 0), 1, 15, fills=False),
    "adjacent": Kind((0, 30, 60), 2, 30),
    "triadic": Kind((0, 120, 240), 3, 60),
    "tetradic": Kind((0, 90, 180, 270), 4, math.inf),
}


class Refused(Exception):
    """An action the world does not allow. The message is shown to the agent."""


@dataclass
class Colonist:
    name: str
    pos: tuple = HOME
    zen: int = START_ZEN
    heard: list = field(default_factory=list)  # told to them since their turn


@dataclass
class Scheme:
    kind: str
    colors: list
    ends: float  # the first turn on which it no longer stands
    keeps: set  # squares the empty cannot take while it stands


def hue(pos):
    """The direction from home in degrees. Straight up or down there is none."""
    x, _, z = pos
    return math.degrees(math.atan2(z, x)) % 360 if x or z else None


def degrees_off(colors, kind):
    """How far the worst hue sits from its place, with the scheme at its best turn."""
    hues, angles = sorted(map(hue, colors)), SCHEMES[kind].angles
    best = 360
    for _ in hues:
        gaps = [h - angle for h, angle in zip(hues, angles)]
        best = min(best, (max(gaps) - min(gaps)) / 2)
        hues = hues[1:] + [hues[0] + 360]
    return best


def between(colors):
    """The squares inside the shape that has these colors as its corners."""
    parts = 2 * REACH  # fine enough to leave no gaps across the whole grid

    def shares(count, left):
        if count == 1:
            yield (left,)
            return
        for first in range(left + 1):
            for rest in shares(count - 1, left - first):
                yield first, *rest

    # Whole numbers only, so that a tie always rounds up.
    return {
        tuple(
            (2 * sum(c[axis] * n for c, n in zip(colors, share)) + parts)
            // (2 * parts)
            for axis in range(3)
        )
        for share in shares(len(colors), parts)
    } - {HOME}


def square(value):
    """Read a square from an action."""
    if not isinstance(value, (list, tuple)) or len(value) != 3 or not all(
        type(n) is int and abs(n) <= REACH for n in value
    ):
        raise Refused(f"{value!r} is not a square. Squares look like [1, 0, -2], "
                      f"with numbers from -{REACH} to {REACH}.")
    return tuple(value)


class World:
    seed = None  # nothing is random here, but the live screen reports a seed

    def __init__(self):
        self.turn = 1
        self.colonists = [Colonist(name) for name in NAMES]  # oldest first
        self.lit = {}  # revealed square -> the last turn it was visited or kept
        self.schemes = []  # those standing
        self.raven_with = None  # who may answer by raven; None when at home
        self.actions = []  # everything needed to replay this world
        self.events = []
        self.on_event = None  # called after each event, so a viewer can look
        self._next = 0
        self._record("", "Everything is empty, except home.")

    # Reading the world

    @property
    def current(self):
        """The colonist whose action comes next, or None once all have faded."""
        return self.colonists[self._next] if self.colonists else None

    @property
    def kept(self):
        """The squares that the empty cannot take now."""
        return set().union(*(scheme.keeps for scheme in self.schemes))

    @property
    def income(self):
        """What the best standing scheme gives everyone each turn."""
        return max((SCHEMES[s.kind].pay for s in self.schemes), default=0)

    @property
    def raven_at(self):
        """The colonist the raven is with, or None once all have faded."""
        return self._living(self.raven_with) or next(iter(self.colonists), None)

    def role(self, c):
        if c is self.colonists[0]:
            return ELDER
        return YOUNGEST if c is self.colonists[-1] else PAIR

    def _living(self, name):
        return next((c for c in self.colonists if c.name == name), None)

    def company(self, c):
        """The others on the same square."""
        return [o for o in self.colonists if o is not c and o.pos == c.pos]

    def status(self):
        """What the current colonist knows without spending an action."""
        c, kept = self.current, self.kept
        return {
            "turn": self.turn,
            "name": c.name,
            "role": self.role(c),
            "at": list(c.pos),
            "zen": c.zen,
            "colony": {o.name: self.role(o) for o in self.colonists},
            "here": [o.name for o in self.company(c)],
            "heard": list(c.heard),
            "raven": c is self.raven_at,
            "colors": [
                {"at": list(p), "hue": None if hue(p) is None else round(hue(p)),
                 "safe": p in kept}
                for p in sorted(self.lit)
            ],
            "schemes": [
                {"scheme": s.kind, "colors": [list(p) for p in s.colors],
                 "turns_left": self.turns_left(s)}
                for s in self.schemes
            ],
        }

    def turns_left(self, scheme):
        """None means for good."""
        return None if scheme.ends == math.inf else scheme.ends - self.turn

    def save(self):
        """A JSON-ready record. Repeating its actions gives this world again."""
        return {"world": "color", "actions": self.actions}

    # Acting

    def act(self, action, extras=None):
        """Play the current colonist's turn, then pass to the next one.

        The actions are {"do": "move", "to": square}, {"do": "wait"} and
        {"do": "join", "scheme": name, "colors": [square, ...]}. A refused
        action still uses the turn.

        extras are words, free, and spoken before the action:
        - "raven": {"say": text}, with "to": name when the elder sends it
        - "say": {"to": name, "say": text} for someone on the same square
        """
        c = self.current
        self.actions.append([action] if extras is None else [action, extras])
        problems = []
        if extras is not None and not isinstance(extras, dict):
            problems.append("Extras need the form {'say': {...}}.")
            extras = None
        for name, do in (("raven", self._fly), ("say", self._tell)):
            wish = (extras or {}).get(name)
            if wish is not None:
                try:
                    do(c, wish)
                except Refused as refusal:
                    problems.append(str(refusal))
        try:
            ok, text = self._perform(c, action)
        except Refused as refusal:
            ok, text = False, str(refusal)
            self._record(c.name, "tries something, but cannot.", quote=text)
        c.heard = []
        if self.raven_with == c.name:
            self.raven_with = None
        self._next += 1
        if self._next == len(self.colonists):
            self._end_turn()
        result = {"ok": ok, "text": text}
        return {**result, "also_refused": problems} if problems else result

    def _record(self, who, text, quote=None, colors=(), note=None):
        """Log one event. who and text read as one sentence."""
        self.events.append({
            "turn": self.turn, "who": who, "text": text, "quote": quote,
            "colors": [list(p) for p in colors], "note": note,
        })
        if self.on_event:
            self.on_event()

    def _perform(self, c, action):
        if not isinstance(action, dict):
            raise Refused("An action needs the form {'do': 'wait'}.")
        verbs = {"move": self._move, "join": self._join, "wait": self._wait}
        verb = action.get("do")
        if not isinstance(verb, str) or verb not in verbs:
            raise Refused(f"There is no action {verb!r}. Try: {', '.join(verbs)}.")
        return verbs[verb](c, action)

    def _wait(self, c, action):
        self._record(c.name, "waits.")
        return True, "Time passes."

    def _move(self, c, action):
        pos = square(action.get("to"))
        if sum(abs(a - b) for a, b in zip(c.pos, pos)) != 1:
            raise Refused(f"{list(pos)} is not next to you.")
        c.pos = pos
        if pos == HOME:
            self._record(c.name, "comes home.")
            return True, "You are home."
        new = pos not in self.lit
        self.lit[pos] = self.turn
        if not new:
            self._record(c.name, "moves to a known color.", colors=[pos])
            return True, "You know this color."
        c.zen -= EMPTY_COST
        self._record(c.name, "reveals a new color.", colors=[pos])
        return True, "You step into the empty and reveal a new color."

    def _join(self, c, action):
        kind, colors = action.get("scheme"), action.get("colors")
        if not isinstance(kind, str) or kind not in SCHEMES:
            raise Refused(f"There is no scheme {kind!r}. Try: {', '.join(SCHEMES)}.")
        scheme = SCHEMES[kind]
        count = len(scheme.angles)
        if not isinstance(colors, list) or len(colors) != count:
            raise Refused(f"A {kind} scheme joins {count} colors.")
        colors = [square(value) for value in colors]
        if len(set(colors)) < count:
            raise Refused("Each color can be joined only once.")
        for pos in colors:
            if pos not in self.lit:
                raise Refused(f"{list(pos)} is not a revealed color.")
            if hue(pos) is None:
                raise Refused(f"{list(pos)} is grey. It has no hue to join.")
        c.zen -= TRY_COST
        off = degrees_off(colors, kind)
        # Allow for rounding, so that exactly 15 degrees still fits.
        if off > TOLERANCE + 1e-9:
            self._record(c.name, f"tries {article(kind)} scheme, but the hues don’t fit.",
                         colors=colors, note=f"{math.ceil(off)} degrees off")
            return False, f"The hues are {math.ceil(off)} degrees off."
        keeps = between(colors) if scheme.fills else set(colors)
        self.schemes.append(Scheme(kind, colors, self.turn + scheme.holds, keeps))
        self.lit.update(dict.fromkeys(keeps, self.turn))
        self._record(c.name, f"makes {article(kind)} scheme.", colors=colors,
                     note=f"+{scheme.pay} zen a turn")
        return True, f"The scheme stands. It gives everyone {scheme.pay} zen a turn."

    # Words

    def _words(self, wish):
        words = wish.get("say") if isinstance(wish, dict) else None
        if not isinstance(words, str) or not words.strip():
            raise Refused("A message needs the form {'say': '...'}.")
        return " ".join(words.split())

    def _fly(self, c, wish):
        """The elder sends the raven, or the one it is with answers."""
        words, elder = self._words(wish), self.colonists[0]
        if c is elder:
            other = self._living(wish.get("to"))
            if other is None or other is c:
                raise Refused("The raven needs the name of another colonist.")
            self.raven_with = other.name
            text = f"sends the raven to {other.name}."
        elif self.raven_with == c.name:
            other = elder
            text = "answers by raven."
        else:
            raise Refused("The raven is not with you.")
        other.heard.append({"from": c.name, "say": words, "by": "raven"})
        self._record(c.name, text, quote=words)
        if other is elder:
            self.raven_with = None

    def _tell(self, c, wish):
        words, other = self._words(wish), self._living(wish.get("to"))
        if other is None or other not in self.company(c):
            raise Refused(f"{wish.get('to')} is not on your square.")
        other.heard.append({"from": c.name, "say": words, "by": "voice"})
        self._record(c.name, f"speaks to {other.name}.", quote=words)

    # The end of a turn

    def _end_turn(self):
        """The empty creeps in, zen is counted, and the next turn begins."""
        for c in self.colonists:
            if c.pos != HOME:
                self.lit[c.pos] = self.turn
        self.lit.update(dict.fromkeys(self.kept, self.turn))
        old = [p for p, seen in self.lit.items() if self.turn - seen >= FADE_AFTER]
        for pos in old:
            del self.lit[pos]
        if old:
            count = f"{len(old)} color{'s' if len(old) > 1 else ''}"
            self._record("", f"The empty takes back {count}.")
        income = self.income
        for c in self.colonists:
            c.zen += income - LIVING_COST
        gone = [c for c in self.colonists if c.zen <= 0]
        self.colonists = [c for c in self.colonists if c.zen > 0]
        for c in gone:
            self._record(c.name, "has no zen left and fades away.")
        self._next = 0
        self.turn += 1
        worn = Counter(s.kind for s in self.schemes if s.ends <= self.turn)
        self.schemes = [s for s in self.schemes if s.ends > self.turn]
        for kind, count in worn.items():
            self._record("", f"The {kind} scheme wears out." if count == 1
                         else f"{count} {kind} schemes wear out.")


def article(kind):
    return f"{'an' if kind[0] in 'aeiou' else 'a'} {kind}"
