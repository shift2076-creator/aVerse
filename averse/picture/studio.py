"""Swaps the model that sees and the model that draws, inside Unsloth.

They don't fit on the graphics cards together, so one leaves before the other
comes. Nothing here can start a download.
"""

import base64
import struct
import time
import urllib.error
from urllib.parse import quote

from averse.talk.model import ModelError, Unsloth, reason

PNG = b"\x89PNG\r\n\x1a\n"
NEEDED = {b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"}  # the picture itself


def only_pixels(png):
    """The same picture without the words Unsloth saves inside it."""
    if not png.startswith(PNG):
        raise ModelError("The picture maker sent something that is not a PNG.")
    kept, at = [PNG], len(PNG)
    while at + 12 <= len(png):
        end = at + 12 + struct.unpack(">I", png[at:at + 4])[0]
        if png[at + 4:at + 8] in NEEDED:
            kept.append(png[at:end])
        if png[at + 4:at + 8] == b"IEND" and end <= len(png):
            return b"".join(kept)
        at = end
    raise ModelError("The picture arrived incomplete.")


class Studio(Unsloth):
    def _row(self, row):
        sees = (row.get("capabilities") or {}).get("vision")
        return {**super()._row(row), "sees": bool(sees)}

    def ask(self, path, body=None, timeout=60):
        """Any other question for Unsloth, with failures in readable words."""
        base = self.find()
        try:
            data = self._call(base, path, body, timeout)
        except urllib.error.HTTPError as error:
            raise ModelError(f"Unsloth answered {error.code}: {reason(error)}") from None
        except (OSError, ValueError) as error:
            raise ModelError(f"Unsloth stopped answering: {error}") from None
        # A slow load has already said 200 by the time it fails.
        late = data.get("_deferred_error") if isinstance(data, dict) else None
        if late:
            raise ModelError(f"Unsloth answered {late.get('status_code')}: "
                             f"{str(late.get('detail'))[:300]}")
        return data

    def makers(self):
        """The picture models that are already downloaded, as Unsloth lists them."""
        rows = self.ask("/v1/models")["data"]
        found = [{"id": row["id"], "quant": row.get("quant")}
                 for row in rows if row.get("task") == "text-to-image"]
        # Unsloth's own builds first: it is sure to have the other parts of those.
        return sorted(found, key=lambda m: not m["id"].startswith("unsloth/"))

    def file_of(self, maker):
        """The GGUF file behind a picture model. None if it is another kind."""
        if not maker["quant"]:
            return None
        found = self.ask(f"/api/models/gguf-variants?repo_id={quote(maker['id'], safe='')}"
                         "&prefer_local_cache=true&offline=true")["variants"]
        return next((v["filename"] for v in found
                     if v["quant"].lower() == maker["quant"].lower()), None)

    def drawing(self):
        """The picture model in memory now, or None."""
        now = self.ask("/api/inference/images/status")
        return now.get("repo_id") if now.get("loaded") else None

    def seeing(self, chat):
        return any((row["id"], row["quant"]) == (chat["id"], chat["quant"])
                   for row in self.loaded())

    def to_maker(self, maker, chat, wait=900, every=1.0):
        """Make room, then load the picture model."""
        if self.seeing(chat):
            self.ask("/api/inference/unload", {"model_path": chat["id"]}, wait)
        if self.drawing() == maker["id"]:
            return
        # Speed off draws the same picture again from the same seed and words,
        # and skips preparation that only pays off over many pictures.
        self.ask("/api/inference/images/load", {
            "model_path": maker["id"], "gguf_filename": self.file_of(maker),
            "local_files_only": True, "speed_mode": "off"}, wait)
        until = time.monotonic() + wait
        while time.monotonic() < until:
            now = self.ask("/api/inference/images/load-progress")
            if now.get("phase") == "error":
                raise ModelError(
                    f"The picture maker did not load: {now.get('error')} If a part is "
                    "missing, make one picture with it on Unsloth's Images page first.")
            if now.get("phase") in ("ready", None) and self.drawing() == maker["id"]:
                return
            time.sleep(every)
        raise ModelError("The picture maker took too long to load.")

    def to_chat(self, chat, wait=900):
        """Put the model that sees back, with the room it had before."""
        if self.drawing():
            self.ask("/api/inference/images/unload", {}, wait)
        if self.seeing(chat):
            return
        self.ask("/api/inference/load", {
            "model_path": chat["id"], "gguf_variant": chat["quant"],
            "max_seq_length": chat["context"] or 0, "use_saved_settings": True}, wait)
        if not self.seeing(chat):
            raise ModelError(f"Unsloth did not load {chat['id']} again.")

    def draw(self, prompt, seed, width, height):
        data = self.ask("/v1/images/generations", {
            "prompt": prompt, "seed": seed, "n": 1, "width": width, "height": height,
            "response_format": "b64_json"}, 900)
        try:
            return only_pixels(base64.b64decode(data["data"][0]["b64_json"]))
        except (KeyError, IndexError, TypeError, ValueError):
            raise ModelError("The picture maker sent no picture.") from None
