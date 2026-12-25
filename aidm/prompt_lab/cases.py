"""Turn a recorded HTML trace into replayable cases: one case per recorded model request (AIDM-DES-035.8.1)."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path

from aidm.trace_performance import _LABEL, _SECTION, _json, read_rows

PROMPT_NAMES = {
    "DM-01": "Understand the player's words", "CB-01": "Player-side plan", "CB-02 allied": "Allied NPC plan",
    "CB-02 hostile": "Hostile side's group plan", "CB-02S": "Movement step for one combatant",
    "CB-05": "Narration", "CB-06": "Batch modifier assessment"}


@dataclass(frozen=True)
class Case:
    id: str
    task: str
    prompt: str                     # task, with CB-02 split by which side it plans for
    comment: int
    attempt: int
    body: dict                      # the exact recorded request body
    recorded: dict = field(default_factory=dict)

    @property
    def packet(self):
        """The recorded input as an object, or None when it is not one JSON object (tool-loop calls)."""
        return _packet(self.body)

    @property
    def schema(self):
        return ((self.body.get("text") or {}).get("format") or {}).get("schema")


def _packet(body):
    value = _json(body.get("input")) if isinstance(body.get("input"), str) else None
    return value if isinstance(value, dict) and value else None


def answer_text(response):
    """The visible answer of a Responses API reply."""
    return "\n".join(part.get("text", "") for item in response.get("output") or () if isinstance(item, dict)
                     and item.get("type") == "message" for part in item.get("content") or ()
                     if isinstance(part, dict) and part.get("type") == "output_text").strip()


def usage_of(response):
    usage = response.get("usage") or {}
    read, out = usage.get("input_tokens_details") or {}, usage.get("output_tokens_details") or {}
    return {"input_tokens": usage.get("input_tokens") or 0, "cached_tokens": read.get("cached_tokens") or 0,
            "cache_write_tokens": read.get("cache_write_tokens") or 0, "output_tokens": usage.get("output_tokens") or 0,
            "reasoning_tokens": out.get("reasoning_tokens") or 0}


def cases_from_page(page, prefix=""):
    """Every replayable model request in one page. A page may hold one comment or, in older traces, several."""
    found = []
    sections = [(int(m.group(1)), m.group(0)) for m in _SECTION.finditer(page)] or [(0, page)]
    for comment, text in sections:
        for row in read_rows(text):
            label = _LABEL.match(row["label"]) if row["kind"] == "llm" else None
            request = _json(row["sections"].get("llm.debug.request")) if label else {}
            body = _json(request.get("request_body"))
            if not label or not isinstance(body, dict) or not body.get("model") or not body.get("input"):
                continue                                 # nothing exact to send again
            envelope = _json(row["sections"].get("llm.debug.response"))
            reply = _json(envelope.get("raw_response_body")) or envelope.get("decoded_response") or {}
            reply = reply if isinstance(reply, dict) else {}
            task, packet = label.group(1), _packet(body) or {}
            prompt = task if task != "CB-02" else ("CB-02 hostile" if packet.get("collective_tactics") else "CB-02 allied")
            check = _json(row["sections"].get("Domain validation"))
            found.append(Case(f"{prefix}c{comment}.{row['n']}", task, prompt, comment, int(label.group(2)), body, {
                "duration_s": (row["elapsed_ms"] or 0) / 1000, "status": reply.get("status"),
                "effort": (reply.get("reasoning") or {}).get("effort"), "answer": answer_text(reply),
                "app_validation": check.get("validation"), **usage_of(reply)}))
    return found


def load_folder(folder):
    """All cases of one trace session folder (or of one HTML file)."""
    folder = Path(folder)
    files = [folder] if folder.is_file() else sorted(p for p in folder.glob("*.html") if p.name != "index.html")
    return [c for p in files for c in cases_from_page(p.read_text(encoding="utf-8", errors="replace"))]


def list_sessions(root):
    """Trace sessions under the application's trace folder, newest first, with how many comment pages each still has."""
    root, found = Path(root), []
    if not root.is_dir():
        return found
    for folder in sorted((p for p in root.iterdir() if p.is_dir() and not p.is_symlink()), reverse=True):
        pages = sum(1 for p in folder.glob("*.html") if p.name != "index.html")
        if pages:
            found.append({"name": folder.name, "pages": pages})
    return found
