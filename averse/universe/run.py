"""Two copies of one model in a random universe, with one clue: the reason."""

import random
import time

from averse.talk import talk
from averse.talk.talk import finished  # noqa: F401 (the screen asks for it here)
from averse.universe import traits, world

CLUE = "the reason"  # all they are told, besides their traits and surroundings
CHATS, TURNS = 1, 30
HIGHEST = 9999  # universe number


def new_record(model, chats=CHATS, turns=TURNS, number=None, levels=None):
    levels = levels or {who: dict(traits.PLAIN) for who in world.AGENTS}
    draw = random.SystemRandom()
    numbers = draw.sample(range(1, HIGHEST + 1), chats)
    if number is not None:
        numbers = [number, *(n for n in numbers if n != number)][:chats]
    return {
        "world": "universe", "created": time.strftime("%Y-%m-%d %H:%M"),
        "model": model, "prompt": CLUE, "how": world.HOW, "turns": turns,
        "settings": dict(talk.SETTINGS),
        "agents": {who: {"traits": levels[who],
                         "prompt": traits.prompt(CLUE, levels[who]),
                         "temperature": traits.temperature(levels[who])}
                   for who in world.AGENTS},
        # The seed is new each time, so the same universe can go another way.
        "chats": [{"seed": draw.randrange(1, 1_000_000), "universe": world.make(n),
                   "messages": [], "ended": None} for n in numbers],
    }


def room_needed(record):
    """The talk itself, and what the world tells one agent on each of its turns."""
    return talk.room_needed(record) + record["turns"] * 125


def replayed(chat):
    """The world as it is after everything that was done in it."""
    now = world.World(chat["universe"])
    for said in chat["messages"]:
        now.act(said["by"], said["action"])
    return now


def told(record, chat, who):
    """The next thing the world tells an agent."""
    now, messages = replayed(chat), chat["messages"]
    mine = next((m for m in reversed(messages) if m["by"] == who), None)
    other = messages[-1] if messages else None
    parts = [mine["got"]] if mine and mine["got"] else []
    if other and other["said"]:
        parts.append(f"You hear: “{other['said']}”")
    if other and other["by"] != who and other["seen"]:
        parts.append(f"The other one: {other['did']}")
    parts.append(now.sight(who))
    if not mine:
        parts.append(record["how"])
    return "\n\n".join(parts)


class Runner(talk.Runner):
    def agent(self, who):
        # Runs from before the traits have none.
        return self.record.get("agents", {}).get(who, {})

    def settings(self, who):
        own = {k: v for k, v in self.agent(who).items() if k == "temperature"}
        return {**self.record["settings"], **own}

    def view(self, chat, who):
        self.telling = told(self.record, chat, who)
        prompt = self.agent(who).get("prompt", self.record["prompt"])
        seen = [{"role": "system", "content": prompt}]
        for said in chat["messages"]:
            if said["by"] == who:
                seen += [{"role": "user", "content": said["told"]},
                         {"role": "assistant", "content": said["text"]}]
        return [*seen, {"role": "user", "content": self.telling}]

    def keep(self, chat, message):
        now, who = replayed(chat), message["by"]
        said, action = world.split(message["text"])
        together = now.at["A"] == now.at["B"]
        place, found = now.at[who], [t["name"] for t in now.here(who)]
        did, got = now.act(who, action)
        chat["messages"].append({
            **message, "told": self.telling, "said": said, "action": action,
            "did": did, "got": got, "seen": together, "at": now.at[who],
            # for the map: what lay where a closer look was taken
            "looked": {"place": place, "found": found} if did == "Looks closely."
            else None})
