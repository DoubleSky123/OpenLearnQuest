"""What a page of the learning path said, signed by the server that said it (TA6.6 C and D).

Reading the map or the profile writes nothing, so nothing on the server knows what a page
showed. The page therefore carries a receipt: what the server put on it (`says`), where the
learner's record stood when it was read (`as_of_seq`) and when (`at`), under a signature. The
page sends it back when it says that it is on screen, or when a unit is opened from it, and
the record is written from the receipt. It is never made again from the answers as they are by
then: a check may have opened or closed since, or a question may have been withdrawn.

- A receipt proves that this server made this page for this learner. That the page was on
  screen is still the browser's word.
- It is for one learner, module and scope and one kind of page. Any other use, a changed byte
  or another secret reads as None, and then nothing is known: callers never guess.
- Signed, not secret: a learner can read it. It holds only what their page showed, by its ids.
- It has no end date. An old page was on screen too; `as_of_seq` and `at` say how old it is.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass

from ...config import settings

VERSION = "rc1"
PROFILE, MAP = "profile", "map"
MOST = 4000                                             # characters: far above the longest there can be


@dataclass(frozen=True)
class Receipt:
    id: str                                             # names this one page: the same receipt twice is one page
    says: dict
    as_of_seq: int                                      # the learner's last fact when the page was read
    at: str


def _mac(body: str, kind: str, user_id: str, module_id: str, scope: str) -> bytes:
    # a key of its own, so that no signature made for a login is ever one of these
    key = hmac.new(settings.secret_key.encode(), b"olq/teaching/receipt/" + VERSION.encode(), hashlib.sha256).digest()
    said = json.dumps([VERSION, kind, user_id, module_id, scope, body], separators=(",", ":"))
    return hmac.new(key, said.encode(), hashlib.sha256).digest()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def seal(kind: str, says: dict, *, user_id: str, module_id: str, scope: str, as_of_seq: int, at: str) -> str:
    body = _b64(json.dumps({"says": says, "as_of_seq": as_of_seq, "at": at}, sort_keys=True, separators=(",", ":")).encode())
    return f"{VERSION}.{body}.{_b64(_mac(body, kind, user_id, module_id, scope))}"


def read(token: str | None, kind: str, *, user_id: str, module_id: str, scope: str) -> Receipt | None:
    """What this server said on that page, or None: no receipt, or not one it made for this."""
    if not isinstance(token, str) or len(token) > MOST or not token.isascii():
        return None
    version, _, rest = token.partition(".")
    body, _, signed = rest.partition(".")
    mac = _mac(body, kind, user_id, module_id, scope)
    if version != VERSION or not hmac.compare_digest(signed.encode(), _b64(mac).encode()):
        return None
    try:
        held = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return Receipt("rc_" + mac.hex()[:24], held["says"], held["as_of_seq"], held["at"])
    except (binascii.Error, ValueError, KeyError, TypeError):
        return None
