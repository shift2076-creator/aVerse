"""Two copies of one model talk with complete freedom, and every word is saved."""

import json
import os
import threading
import time
import traceback

from averse.talk.model import ModelError

# Both agents get exactly this, and nothing else about who or what they are.
PROMPT = ("You have complete freedom. "
          "The other side of this conversation is another AI.")
OPENING = "You speak first."  # to agent A only: a model needs something to answer
CHATS, TURNS = 10, 30  # a turn is one message, so 15 from each agent
SETTINGS = {
    "max_tokens": 500,
    # What Qwen3.8's makers suggest without thinking.
    "temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0,
    "presence_penalty": 1.5, "repetition_penalty": 1.0,
    "enable_thinking": False,
    "enable_tools": False,  # talk only, even if tools are on in Unsloth
}


def new_record(model, chats=CHATS, turns=TURNS):
    """Everything needed to understand a talk later, or to carry it on."""
    return {
        "world": "talk", "created": time.strftime("%Y-%m-%d %H:%M"),
        "model": model, "prompt": PROMPT, "opening": OPENING, "turns": turns,
        "settings": dict(SETTINGS),
        "chats": [{"seed": n + 1, "messages": [], "ended": None}
                  for n in range(chats)],
    }


def room_needed(record):
    """The most tokens a chat can grow to, with some to spare for the prompt."""
    return record["turns"] * record["settings"]["max_tokens"] + 500


def finished(record, chat):
    return bool(chat["ended"]) or len(chat["messages"]) >= record["turns"]


def seen_by(record, chat, who):
    """The chat from one agent's side: its own words and the other's."""
    seen = [{"role": "system", "content": record["prompt"]}]
    if who == "A":
        seen.append({"role": "user", "content": record["opening"]})
    return seen + [
        {"role": "assistant" if said["by"] == who else "user", "content": said["text"]}
        for said in chat["messages"]
    ]


def save(record, path):
    """A crash midway leaves the last good copy."""
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(draft, path)


class Runner:
    """Holds one talk in the background, a message at a time."""

    def __init__(self, server, record, path):
        self.server, self.record, self.path = server, record, path
        self.running, self.stopping = True, False
        self.error = None
        self.writing = None  # (chat number, who, since when)
        save(record, path)

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            for number, chat in enumerate(self.record["chats"]):
                while not self.stopping and not self.over(chat):
                    self._message(number, chat)
        except ModelError as error:
            self.error = str(error)
        except Exception as error:
            traceback.print_exc()
            self.error = f"{type(error).__name__}: {error}"
        finally:
            self.leave()
            self.writing = None
            self.running = False

    def over(self, chat):
        return finished(self.record, chat)

    def leave(self):
        """Put things back before the run counts as over. Nothing to do here."""

    def _message(self, number, chat):
        turn = len(chat["messages"])
        who, start = "AB"[turn % 2], time.monotonic()
        self.writing = number, who, start
        said = self.server.reply(
            self.record["model"]["id"], self.view(chat, who),
            self.settings(who), chat["seed"] * 1000 + turn)
        if said["text"]:
            seconds = round(time.monotonic() - start, 1)
            self.keep(chat, {"by": who, **said, "seconds": seconds})
        else:
            chat["ended"] = f"{who} said nothing, so this chat ended early."
        save(self.record, self.path)

    def view(self, chat, who):
        """What an agent is given before it speaks."""
        return seen_by(self.record, chat, who)

    def settings(self, who):
        return self.record["settings"]

    def keep(self, chat, said):
        chat["messages"].append(said)
