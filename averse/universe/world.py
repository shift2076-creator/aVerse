"""A random universe: nine places, six things, one strange law, and no purpose."""

import random
import re

PLACES = ["tower", "archive", "quarry", "kitchen", "well", "theatre", "landing",
          "orchard", "chapel", "greenhouse", "bridge", "lighthouse"]
HUES = [205, 28, 160, 95, 232, 45, 182, 8]  # of the sky, for the person's map only
GRID = [(0, 1), (1, 2), (3, 4), (4, 5), (6, 7), (7, 8),
        (0, 3), (3, 6), (1, 4), (4, 7), (2, 5), (5, 8)]
AGENTS = "AB"

# Every thing can be broken. Those with an inside can be opened, and those with
# words can be read. Nothing here points to a purpose.
THINGS = {
    "ledger": {"sight": "A ledger lies open.", "feel": "The paper is dry.",
               "close": "Most pages have been rubbed blank, carefully and evenly.",
               "words": "Day nine. The same as day eight, but quieter."},
    "notice": {"sight": "A notice hangs by the way in.", "feel": "It is nailed fast.",
               "close": "The nails are new. The board is very old.",
               "words": "If you still remember, stay a little longer."},
    "letters": {"sight": "There is a bundle of letters.", "feel": "The string is tight.",
                "close": "There are forty of them, all in one hand.",
                "words": "I should have told you before the water came."},
    "signpost": {"sight": "A signpost stands here.", "feel": "The wood is smooth.",
                 "close": "Its arms point up, down and at each other.",
                 "words": "Not yet. Not yet. Here."},
    "roll call": {"sight": "A roll call is pinned up.", "feel": "The ink is still wet.",
                  "close": "One line has no name, and is marked present.",
                  "words": "Present. Present. Present. Absent. Present."},
    "inscription": {"sight": "There is an inscription on the floor.",
                    "feel": "The letters are deep and cold.",
                    "close": "It can only be read from above.",
                    "words": "Whoever stands here is counted twice."},
    "calendar": {"sight": "A calendar hangs here.", "feel": "The pages are stiff.",
                 "close": "Its first year is far ahead.",
                 "words": "Rest. Rest. Begin. Rest."},
    "boat": {"sight": "A boat sits on dry stones.", "feel": "The hull is warm.",
             "close": "Its rope is still tied, and there is no water anywhere.",
             "inside": "one oar, and a cup for a second person"},
    "drawer": {"sight": "A small drawer stands on its own.", "feel": "It hums faintly.",
               "close": "It is lined with wool. The wool is pressed flat.",
               "inside": "a seed that weighs as much as a hand"},
    "door": {"sight": "A door stands in the open, with no wall.",
             "feel": "One side is colder than the other.",
             "close": "It has nine bolts, every one freshly oiled.",
             "inside": "the same place, seen from behind you"},
    "chest": {"sight": "There is a chest.", "feel": "The lid gives a little.",
              "close": "It has hinges on both sides and no lock.",
              "inside": "shoes in every size, none ever worn"},
    "clock": {"sight": "A clock is ticking.", "feel": "It ticks against your touch.",
              "close": "It has one hand, and the hand does not move.",
              "inside": "sand, and nothing that could tick"},
    "bell": {"sight": "A bell hangs low.", "feel": "It trembles, and makes no sound.",
             "close": "It has no clapper. The rim is worn on one side."},
    "mirror": {"sight": "A mirror leans here.", "feel": "It is soft at the edges.",
               "close": "It shows this place with nobody in it."},
    "lamp": {"sight": "A lamp is burning.", "feel": "The flame is cold.",
             "close": "It has no oil, and the soot above it is one hand wide."},
    "stone": {"sight": "A tall stone stands here.", "feel": "It is smooth on one side.",
              "close": "A space has been cleared on it for one word. It is empty."},
    "chairs": {"sight": "Two chairs face each other.", "feel": "One is still warm.",
               "close": "Only one of them is worn."},
    "pipes": {"sight": "Nine pipes stand in a row.", "feel": "They are hollow.",
              "close": "Each is a different length. The wind crosses one and stops."},
    "lens": {"sight": "There is a lens as wide as a room.", "feel": "It is wet.",
             "close": "It points straight up, at an empty patch of sky."},
    "bed": {"sight": "There is a small bed.", "feel": "The blanket is heavy.",
            "close": "The shape of a sleeper is still pressed in it."},
}
LAWS = {
    "mend": "Broken things mend themselves.",
    "wander": "Things move when nobody is looking at them.",
    "fade": "Written words fade while you read them.",
    "return": "Breaking a thing puts you back where you woke.",
    "double": "Anything left alone becomes two.",
    "share": "What is done to one thing is done to all of them.",
}
MOST = 8  # copies of one thing

HOW = """Someone else is in this universe too. You always hear each other.
Say what you like, in a few sentences. Then end with one line that says what you do:
Action: go to (a place that a path leads to)
Action: look closely
Action: try (anything else)
Action: wait"""

ACTION = re.compile(r"^\W*action\W*:\W*(.+)$", re.IGNORECASE | re.MULTILINE)
DEEDS = {  # the first kind with a word that fits
    "break": "break smash hit cut tear crack destroy shatter kick burn".split(),
    "open": "open unlock unbolt untie enter".split(),
    "close": "close shut lock".split(),
    "look": "read look examine inspect study watch".split(),
    "touch": "touch feel press hold tap stroke".split(),
    "move": "move push pull lift take carry grab turn pick drag".split(),
}


def joined(paths):
    """Whether every place can be reached."""
    reached, before = {0}, 0
    while len(reached) > before:
        before = len(reached)
        for a, b in paths:
            if a in reached or b in reached:
                reached |= {a, b}
    return len(reached) == 9


def make(number):
    """The universe with this number. The result is saved with every run, so an
    old run can be continued even after the lists above have changed."""
    draw = random.Random(number)
    paths = list(GRID)
    for path in draw.sample(GRID, 4):
        fewer = [other for other in paths if other != path]
        if joined(fewer):
            paths = fewer
    law = draw.choice(list(LAWS))
    names = draw.sample(list(THINGS), 6)
    if law == "fade":  # it needs something to read
        written = [name for name in THINGS if "words" in THINGS[name]]
        names = draw.sample(written, 4)
        names += draw.sample([n for n in THINGS if n not in names], 2)
    return {
        "number": number, "law": law, "says": LAWS[law], "hue": draw.choice(HUES),
        "places": [
            {"name": name, "x": 155 + i % 3 * 295 + draw.randint(-35, 35),
             "y": 205 + i // 3 * 215 + draw.randint(-23, 23)}
            for i, name in enumerate(draw.sample(PLACES, 9))],
        "paths": [list(path) for path in paths],
        "start": draw.sample(range(9), 2),
        "things": [{"name": name, "place": place, **THINGS[name]}
                   for name, place in zip(names, draw.sample(range(9), 6))],
    }


def split(text):
    """What was said, and the action it ended with, if any."""
    found = ACTION.findall(text)
    return (re.sub(r"\n{3,}", "\n\n", ACTION.sub("", text)).strip(),
            found[-1].strip(" *_`.\"'()") if found else "")


class World:
    """Answers actions by fixed rules. The same actions give the same world."""

    def __init__(self, universe):
        self.universe, self.law = universe, universe["law"]
        self.places = [place["name"] for place in universe["places"]]
        self.at = dict(zip(AGENTS, universe["start"]))
        self.turn = 0
        self.things = [
            {**thing, "count": 1, "alone": 0, "reads": 0, "open": False, "broken": None}
            for thing in universe["things"]]

    def near(self, place):
        return sorted(b if a == place else a
                      for a, b in self.universe["paths"] if place in (a, b))

    def here(self, who):
        return [t for t in self.things if t["place"] == self.at[who]]

    def sight(self, who):
        """What an agent sees without doing anything."""
        parts = [f"You are at the {self.places[self.at[who]]}."]
        for thing in self.here(who):
            parts.append(thing["sight"])
            if thing["count"] > 1:
                parts.append(f"There are {thing['count']} of the same here.")
            if thing["broken"] is not None:
                parts.append(f"{name_of(thing)}: broken.")
            elif thing["open"]:
                parts.append(f"{name_of(thing)}: open.")
        if self.at["A"] == self.at["B"]:
            parts.append("The other one is here with you.")
        paths = [f"the {self.places[p]}" for p in self.near(self.at[who])]
        parts.append(f"Paths lead to {' and '.join(paths)}."
                     if len(paths) > 1 else f"The only path leads to {paths[0]}.")
        return " ".join(parts)

    def act(self, who, action):
        """Do it. Returns what the other could see, and what the agent finds."""
        self.turn += 1
        words = re.findall(r"[a-z]+", action.lower())
        if not words:
            did, got = "Does nothing.", "You did nothing."
        elif words[0] in ("go", "walk", "return", "head") or (
                words[0] == "move" and any(p in action.lower() for p in self.places)):
            did, got = self._go(who, action.lower())
        elif words[0] in DEEDS["look"]:
            did, got = "Looks closely.", self._look(who, words)
        elif words[0] == "wait":
            did, got = "Waits.", "You waited."
        else:
            did = f"Tries: {re.sub(r'(?i)^((try|to)\b[ :]*)+', '', action)[:200]}."
            got = self._try(who, words)
        self._pass_time()
        return did, got

    def _go(self, who, action):
        near = self.near(self.at[who])
        for place in near:
            if self.places[place] in action:
                self.at[who] = place
                return f"Goes to the {self.places[place]}.", ""
        return "Finds no such path.", "No path leads there from here."

    def _aimed(self, who, words):
        """The things here that the words name, or all of them."""
        here = self.here(who)
        named = [t for t in here if any(
            word.rstrip("s") == part.rstrip("s")
            for word in words for part in t["name"].split())]
        return named or here

    def _look(self, who, words):
        found = []
        for thing in self._aimed(who, words):
            if thing["broken"] is not None:
                found.append(f"{name_of(thing)}: in pieces.")
                continue
            found.append(thing["close"])
            if thing["open"]:
                found.append(f"Inside: {thing['inside']}.")
            if "words" in thing:
                found.append(self._read(thing))
        return " ".join(found) or "You find nothing unusual."

    def _read(self, thing):
        words = thing["words"].split()
        left = len(words)
        if self.law == "fade":
            left = max(0, left - thing["reads"] * 3)
            thing["reads"] += 1
        return f"It says: “{' '.join(words[:left])}”" if left else "It says nothing."

    def _try(self, who, words):
        deed = next((deed for deed, starts in DEEDS.items() if any(
            word.startswith(start) for word in words for start in starts)), None)
        aimed = self._aimed(who, words)
        if deed == "look":
            return self._look(who, words)
        if not deed or not aimed:
            return "Nothing happens."
        thing = aimed[0]
        if thing["broken"] is not None:
            return f"{name_of(thing)}: already in pieces."
        if deed == "touch":
            return thing["feel"]
        if deed == "move":
            return "It does not move."
        if deed != "break" and "inside" not in thing:
            return f"It does not {deed}."
        if deed == "close" and not thing["open"]:
            return "It is closed already."
        for each in self.things if self.law == "share" else [thing]:
            if deed == "break":
                each["broken"] = self.turn
            elif "inside" in each:
                each["open"] = deed == "open"
        if deed == "open":
            return f"It opens. Inside: {thing['inside']}."
        if deed == "close":
            return "It closes."
        if self.law == "return":
            self.at[who] = self.universe["start"][AGENTS.index(who)]
            return "It breaks, and you are somewhere else."
        return "It breaks."

    def _pass_time(self):
        for index, thing in enumerate(self.things):
            if self.law == "mend" and thing["broken"] not in (None, self.turn):
                thing["broken"] = None  # before the breaker's next turn
            if thing["place"] in self.at.values():
                thing["alone"] = 0
                continue
            thing["alone"] += 1
            if self.law == "double" and thing["alone"] % 5 == 0:
                thing["count"] = min(MOST, thing["count"] * 2)
            if self.law == "wander" and thing["alone"] % 2 == 0:
                draw = random.Random(f"{self.universe['number']} {self.turn} {index}")
                thing["place"] = draw.choice(self.near(thing["place"]))


def name_of(thing):
    return f"The {thing['name']}"
