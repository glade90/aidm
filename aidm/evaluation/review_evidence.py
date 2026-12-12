"""Explicit private evidence for synthetic DES-036.2 independent review only.

No request payload, instructions, headers, reasoning or private adventure data.
Output text/refusals are untrusted, separate from ordinary logs.
"""
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from collections import Counter

from aidm.provider_audit import provider_receipt


class SyntheticReviewEvidence:
    def __init__(self,directory):
        root=Path(directory).resolve()
        source=Path(__file__).resolve().parents[2]
        if root==source or source in root.parents:
            raise ValueError("Review evidence must remain outside source checkout")
        root.mkdir(mode=0o700,exist_ok=False)
        if os.name=="nt":
            # Empty newly-created directory: remove inherited grants before any data.
            user=subprocess.check_output(["whoami","/user","/fo","csv","/nh"],
                                         text=True,timeout=10).strip()
            sid=next(csv.reader([user]))[-1]
            if re.fullmatch(r"S-1-[0-9-]+",sid) is None:
                raise ValueError("Cannot establish private Windows reviewer identity")
            subprocess.run(["icacls",str(root),"/inheritance:r","/grant:r",
                            "*"+sid+":(OI)(CI)F","*S-1-5-18:(OI)(CI)F",
                            "*S-1-5-32-544:(OI)(CI)F"],check=True,timeout=20,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        elif root.stat().st_mode & 0o077:
            raise ValueError("Review evidence directory is not private")
        self.path=root/"synthetic-review.jsonl"
        with self.path.open("x",encoding="utf-8"):
            pass
        self._counts=Counter()
        self.total=0

    def capture(self,*,case_id,trial,correlation,ordinal,response):
        meta=provider_receipt(response)[0]
        texts=[]
        for item in response.get("output",()):
            if isinstance(item,dict) and item.get("type")=="message":
                for chunk in item.get("content",()):
                    if isinstance(chunk,dict):
                        kind=chunk.get("type")
                        value=chunk.get("text" if kind=="output_text" else "refusal")
                        if kind in ("output_text","refusal") and isinstance(value,str):
                            texts.append({"type":kind,"text":value})
        row={"case_id":case_id,"trial":trial,"correlation_id":correlation,
             "ordinal":ordinal,"provider_request_id":meta["provider_request_id"],
             "provider_response_id":meta["provider_response_id"],
             "provider_status":meta["provider_status"],"synthetic_output":texts}
        with self.path.open("a",encoding="utf-8") as f:
            f.write(json.dumps(row,ensure_ascii=True,allow_nan=False)+"\n")
            f.flush()
            os.fsync(f.fileno())
        self._counts[correlation]+=1
        self.total+=1

    def count(self,correlation):
        return self._counts[correlation]

    def sha256(self):
        return hashlib.sha256(self.path.read_bytes()).hexdigest()
