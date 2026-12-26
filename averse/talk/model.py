"""Talks to the model that is loaded in Unsloth, on this machine only."""

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

# Unsloth starts at 8888; its docs also mention 8000.
PLACES = [f"http://127.0.0.1:{port}" for port in (*range(8888, 8896), 8000)]
KEY_FILE = Path.home() / ".config/averse/unsloth-key"
# No proxy from the environment may sit between us and this machine.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class ModelError(Exception):
    """Something the person can fix, in words they can read."""


class KeyNeeded(ModelError):
    pass


def read_key(file=KEY_FILE):
    key = os.environ.get("UNSLOTH_API_KEY", "").strip()
    if key:
        return key
    try:
        return file.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def save_key(key, file=KEY_FILE):
    """Keep the key where only this user can read it, outside the repository."""
    file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    draft = file.with_suffix(".tmp")
    draft.unlink(missing_ok=True)
    with open(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w",
              encoding="utf-8") as out:
        out.write(key)
    os.replace(draft, file)


def reason(error):
    """What the server said went wrong, in one short line."""
    try:
        said = json.loads(error.read())
        said = said.get("detail") or said["error"]
        said = said.get("message", said) if isinstance(said, dict) else said
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        said = error.reason
    return str(said)[:300]


class Unsloth:
    def __init__(self, places=PLACES, key=None):
        self.places = places
        self.key = read_key() if key is None else key

    def _call(self, base, path, body=None, timeout=30):
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(base + path, data, headers)
        with OPENER.open(request, timeout=timeout) as reply:
            return json.load(reply)

    def find(self):
        """The address where Unsloth answers. The key is not sent to look."""
        for base in self.places:
            try:
                with OPENER.open(base + "/api/health", timeout=3) as reply:
                    if json.load(reply).get("service") == "Unsloth UI Backend":
                        return base
            except (OSError, ValueError, AttributeError):
                continue
        raise ModelError("Unsloth is not running. Start it, then load a model.")

    def loaded(self):
        """The chat models that are in memory now. Never loads one itself."""
        base = self.find()
        try:
            try:
                rows = self._call(base, "/api/inference/loaded-models")["data"]
            except (urllib.error.HTTPError, KeyError, ValueError) as error:
                # Older versions of Unsloth only have the full list.
                if getattr(error, "code", 404) != 404:
                    raise
                rows = self._call(base, "/v1/models", timeout=60)["data"]
                rows = [row for row in rows if row.get("loaded")]
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise KeyNeeded("Unsloth did not accept the key." if self.key
                                else "Unsloth needs a key.") from None
            raise ModelError(f"Unsloth answered {error.code}: {reason(error)}") from None
        except (OSError, ValueError, KeyError) as error:
            raise ModelError(f"Unsloth did not answer as expected: {error}") from None
        return [self._row(row) for row in rows if not row.get("task")]

    def _row(self, row):
        return {"id": row["id"], "quant": row.get("quant"),
                "context": row.get("context_length")}

    def reply(self, model, messages, settings, seed):
        """One message. Returns its text, whether it was cut, and its length."""
        base = self.find()
        body = {**settings, "model": model, "messages": messages, "seed": seed,
                "stream": False}
        try:
            data = self._call(base, "/v1/chat/completions", body, timeout=900)
            choice = data["choices"][0]
            text = (choice["message"].get("content") or "").strip()
        except urllib.error.HTTPError as error:
            raise ModelError(f"Unsloth answered {error.code}: {reason(error)}") from None
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
            raise ModelError(f"The model stopped answering: {error}") from None
        return {"text": text, "cut": choice.get("finish_reason") == "length",
                "tokens": (data.get("usage") or {}).get("completion_tokens")}
