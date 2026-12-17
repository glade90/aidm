"""Read-only presentation assets; no combat, DB or network authority."""
from base64 import b64encode
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

_ROOT = Path(__file__).resolve().parents[1] / "assets" / "images" / "counters"
_PREFIX = "assets/images/counters/"
_KEY = re.compile(r"[a-z0-9][a-z0-9-]{0,79}\Z")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")


def source_key(actor):
    """Return a stable source identity, not a name guessed from narration."""
    ref = actor.source_ref
    if actor.origin.value == "CREATURE":
        parts = ref.split(":")
        if len(parts)==4 and parts[0]=="Rules.Monster" and _DATE.fullmatch(parts[3]):
            return "creature", parts[2].lower().replace("_","-")
    elif ref.startswith("owner.character."):
        return "character", ref.removeprefix("owner.character.").casefold()
    elif ref.startswith("characters.Character:"):
        parts=ref.split(":")
        if len(parts)==3 and _DATE.fullmatch(parts[2]):
            return "character", parts[1].casefold().replace(" ","-")
    return None


@lru_cache(maxsize=1)
def load_counters():
    """Only manifest-listed, verified, bounded WebP files from the release."""
    assets={}
    try:
        manifest=_ROOT/"manifest.json"
        if manifest.stat().st_size>65536 or manifest.is_symlink():
            return assets
        data=json.loads(manifest.read_text(encoding="utf-8"))
        if data["format"]!="webp" or (data["width"],data["height"])!=(256,256):
            return assets
        rows=data["assets"]
        if not isinstance(rows,list) or len(rows)>256:
            return assets
        for row in rows:
            path=row["path"]
            if not isinstance(path,str) or not path.startswith(_PREFIX) or not path.endswith(".webp"):
                continue
            key=path[len(_PREFIX):-5]
            if not _KEY.fullmatch(key) or key in assets:
                continue
            p=_ROOT/(key+".webp")
            try:
                if p.is_symlink() or not 12<=p.stat().st_size<=65536:
                    continue
                raw=p.read_bytes()
            except OSError:
                continue
            if (len(raw)!=row["size"] or sha256(raw).hexdigest()!=row["sha256"]
                    or raw[:4]!=b"RIFF" or raw[8:12]!=b"WEBP"):
                continue
            assets[key]="data:image/webp;base64,"+b64encode(raw).decode("ascii")
    except (OSError,ValueError,KeyError,TypeError):
        return {}
    return assets


def counter_metadata(members):
    """Freeze numbers from the whole original roster, including dead actors.

    Identical source identities share an image; numbers belong to instances.
    Named characters are not numbered. Unmapped creatures still get numbers.
    """
    groups=defaultdict(list)
    metadata={}
    for actor in members:
        identity=source_key(actor)
        key=identity[1] if identity and _KEY.fullmatch(identity[1]) else None
        metadata[actor.encounter_actor_id]={"counter":key if key in load_counters() else None,
                                          "number":None}
        if actor.origin.value=="CREATURE":
            groups[identity or ("creature-source",actor.source_ref)].append(actor)
    for actors in groups.values():
        if len(actors)>1:
            suffixes=[re.search(r" ([1-9]\d{0,3})\Z",a.display_name) for a in actors]
            numbers=[int(m[1]) for m in suffixes if m]
            if len(numbers)!=len(actors) or len(set(numbers))!=len(actors):
                numbers=list(range(1,len(actors)+1))
            for a,number in zip(actors,numbers,strict=True):
                metadata[a.encounter_actor_id]["number"]=number
    return metadata
