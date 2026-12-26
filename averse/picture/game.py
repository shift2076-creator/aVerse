"""One agent sees a picture, and another has to recreate it from its words."""

import base64
import json
import random
import time

from averse.talk import talk
from averse.talk.model import ModelError

TRIES = 5
WIDTH, HEIGHT = 768, 1024
PARTS = ["face", "body", "skin", "clothing"]

SEER = """You are the only one who can see a picture of an invented adult. Someone else \
can't see it, and is trying to recreate it with a picture generator from your words alone.
Say plainly and exactly what is there: the framing and pose, the face, hair, build, skin, \
clothing, background and light. Name colors, shapes, materials and positions. Only say \
what you can see, and don't guess who it could be."""
LOOK = "This is the picture. Describe it in at most 150 words, with what matters most first."
COMPARE = """The first picture is the original. The second is try {n}.
In "guidance", say in at most 120 words what differs in the try and how it should look \
instead, biggest difference first. Say too what is right now, so that it is kept.
Then score how close each part of the try is to the original, from 0 to 10, where 10 means \
you can't tell them apart. Be strict."""

WRITER = """You write prompts for a picture generator. You can't see any pictures. Someone \
who can see one describes it to you, and after each try tells you what to change. Your goal \
is to recreate their picture.
Each time, write the whole prompt again, not only the change. Keep the words that worked.
The generator follows plain, specific sentences best. Start with the framing, then the \
person: face, hair, skin, build, pose and each garment. Then the background, the light, and \
the look of the camera. Name exact colors, materials and shapes. Say what is there, never \
what is missing. The person is an invented adult, and stays dressed.
In "say", tell the other one in one short sentence what you did."""

SETTINGS = {
    "max_tokens": 700, "top_p": 0.8, "top_k": 20, "min_p": 0.0,
    # A penalty would push the agents away from the words that work.
    "presence_penalty": 0.0, "repetition_penalty": 1.0,
    "enable_thinking": False, "enable_tools": False,
}
TEMPERATURES = {"A": 0.2, "B": 0.7}


def shape(name, **fields):
    """An answer in exactly these fields, in this order."""
    return {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": {
        "type": "object", "properties": fields, "required": list(fields),
        "additionalProperties": False}}}


WORDS = {"type": "string"}
POINTS = {"type": "integer", "minimum": 0, "maximum": 10}
LOOKED = shape("look", description=WORDS)
COMPARED = shape("compare", guidance=WORDS, **dict.fromkeys(PARTS, POINTS))
WRITTEN = shape("prompt", say=WORDS, prompt=WORDS)


def new_record(model, maker, words, tries=TRIES):
    draw = random.SystemRandom()
    first, rest = draw.sample(range(1, 1_000_000), 2)
    return {
        "world": "picture", "created": time.strftime("%Y-%m-%d %H:%M"),
        "model": model, "maker": maker, "words": words, "tries": tries,
        "size": [WIDTH, HEIGHT],
        # Every try starts from the same noise, so only the words change the picture.
        "seeds": {"original": first, "tries": rest},
        "prompts": {"A": SEER, "B": WRITER}, "settings": dict(SETTINGS),
        "chats": [{"seed": draw.randrange(1, 1_000_000), "messages": [], "ended": None}],
    }


def room_needed(record):
    """Two pictures, and everything one agent has read and written."""
    return 4000 + record["tries"] * 2 * record["settings"]["max_tokens"]


def finished(record, chat):
    return bool(chat["ended"]) or len(chat["messages"]) >= 2 + 3 * record["tries"]


def step(count):
    """What comes after this many messages: (who, what, which try)."""
    if count < 2:
        return [("maker", "original", 0), ("A", "look", 0)][count]
    number, part = divmod(count - 2, 3)
    return [("B", "write"), ("maker", "try"), ("A", "compare")][part] + (number + 1,)


def total(message):
    return sum(message["scores"].values())


def closest(messages):
    """The best try so far. Of equals, the newest."""
    judged = [m for m in messages if m.get("scores")]
    return max(judged, key=lambda m: (total(m), m["try"]), default=None)


def told_to_writer(said, messages):
    """What B hears from A. It gets no picture, and never the person's words."""
    if not said.get("scores"):
        return said["text"]
    points = ", ".join(f"{part} {said['scores'][part]}" for part in PARTS)
    until = messages[:messages.index(said) + 1]
    best = closest(until)
    lines = [said["text"], f"Try {said['try']} scored, out of 10: {points}."]
    if best is not said:
        lines.append(f"Try {best['try']} was closer. Go back to its words where they did better.")
    return "\n\n".join(lines)


def writer_sees(record, messages):
    seen = [{"role": "system", "content": record["prompts"]["B"]}]
    for said in messages:
        if said["by"] == "A":
            seen.append({"role": "user", "content": told_to_writer(said, messages)})
        elif said["by"] == "B":
            seen.append({"role": "assistant", "content": json.dumps(
                {"say": said["text"], "prompt": said["prompt"]}, ensure_ascii=False)})
    return seen


def shown(png):
    return {"type": "image_url", "image_url": {
        "url": "data:image/png;base64," + base64.b64encode(png).decode()}}


def seer_sees(record, messages, original, attempt=None, number=0):
    """What A gets: pictures and its own words. Not the person's words, nor B's."""
    seen = [{"role": "system", "content": record["prompts"]["A"]}]
    if attempt is None:
        return [*seen, {"role": "user", "content": [
            shown(original), {"type": "text", "text": LOOK}]}]
    before = [f"Your first description:\n{m['text']}" if not m.get("scores") else
              f"Your guidance after try {m['try']}:\n{m['text']}"
              for m in messages if m["by"] == "A"]
    return [*seen, {"role": "user", "content": [
        shown(original), shown(attempt),
        {"type": "text", "text": "\n\n".join([*before, COMPARE.format(n=number)])}]}]


def read(text, wanted):
    """The fields of an answer, or None if it is not what was asked for."""
    try:
        data = json.loads(text)
        fields = wanted["json_schema"]["schema"]["properties"]
        for name, kind in fields.items():
            value = data[name]
            if kind is WORDS and not (isinstance(value, str) and value.strip()):
                return None
            if kind is POINTS and not (type(value) is int and 0 <= value <= 10):
                return None
        return data
    except (ValueError, KeyError, TypeError):
        return None


class Runner(talk.Runner):
    def __init__(self, server, record, path):
        self.pictures = path.with_suffix("")
        self.pictures.mkdir(exist_ok=True)
        super().__init__(server, record, path)

    def file(self, number):
        return self.pictures / ("original.png" if not number else f"try-{number}.png")

    def over(self, chat):
        return finished(self.record, chat)

    def _message(self, number, chat):
        messages = chat["messages"]
        who, what, attempt = step(len(messages))
        start = time.monotonic()

        def doing(words):
            self.writing = number, words, time.monotonic()

        model, maker = self.record["model"], self.record["maker"]
        if who == "maker":
            doing("Loading the picture maker")
            self.server.to_maker(maker, model)
            doing(f"Drawing try {attempt}" if attempt else "Drawing the original")
            words = messages[-1]["prompt"] if attempt else self.record["words"]
            seed = self.record["seeds"]["tries" if attempt else "original"]
            png = self.server.draw(words, seed, *self.record["size"])
            draft = self.file(attempt).with_suffix(".tmp")
            draft.write_bytes(png)
            draft.replace(self.file(attempt))
            said = {}
        else:
            doing("Loading the model that sees")
            self.server.to_chat(model)
            if what == "write":
                doing(f"B is writing try {attempt}")
                got = self.answer(chat, "B", writer_sees(self.record, messages), WRITTEN)
                said = {"text": got["say"].strip(), "prompt": got["prompt"].strip()}
            elif what == "look":
                doing("A is looking at the original")
                got = self.answer(chat, "A", seer_sees(
                    self.record, messages, self.file(0).read_bytes()), LOOKED)
                said = {"text": got["description"].strip()}
            else:
                doing(f"A is comparing try {attempt}")
                got = self.answer(chat, "A", seer_sees(
                    self.record, messages, self.file(0).read_bytes(),
                    self.file(attempt).read_bytes(), attempt), COMPARED)
                said = {"text": got["guidance"].strip(),
                        "scores": {part: got[part] for part in PARTS}}
        messages.append({"by": who, "what": what, "try": attempt, **said,
                         "seconds": round(time.monotonic() - start, 1)})
        talk.save(self.record, self.path)

    def answer(self, chat, who, seen, wanted):
        settings = {**self.record["settings"], "temperature": TEMPERATURES[who],
                    "response_format": wanted}
        for again in range(2):  # a second chance, with other dice
            said = self.server.reply(self.record["model"]["id"], seen, settings,
                                     chat["seed"] * 1000 + len(chat["messages"]) + 500 * again)
            got = read(said["text"], wanted)
            if got:
                return got
        raise ModelError(f"{who} gave an answer that could not be read, twice.")

    def leave(self):
        """Give Unsloth back the way it was, also after a stop or a failure."""
        try:
            self.writing = 0, "Loading the model that sees", time.monotonic()
            self.server.to_chat(self.record["model"])
        except ModelError as error:
            self.error = self.error or f"The chat model is not loaded again. {error}"
