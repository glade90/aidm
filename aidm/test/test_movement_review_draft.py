"""The draft helper produces proposals only, never an approved review."""
from copy import deepcopy
import json
import pytest
from aidm.movement_review_draft import draft_movement_review, main
from aidm.movement_live import prepare_reference_battle
from aidm.catalogue import NotPlayable
from aidm.test.test_b1_live import setup
from aidm.b1_fixtures import read_candidates

def test_proposed_complete_room_and_loadouts_without_approval():
    _,original=setup()
    saved=deepcopy(original)
    draft=draft_movement_review(original,missile=True)
    assert original==saved
    review=draft["movement_review"]
    assert review["scene_review_ref"] is None and review["party_review_ref"] is None
    assert all(a["mock_encumbrance_ref"] is None for a in review["actors"].values())
    assert review["missile"]["ordinary_character_shot_review_ref"] is None
    ids={a["actor_id"] for a in next(c for c in read_candidates() if c.source_id=="S25").roster()}
    assert set(review["positions"])==ids | set(review["actors"])
    assert len({tuple(p["xyz"]) for p in review["positions"].values()})==len(review["positions"])
    assert all(draft[k]==original[k] for k in original)
    with pytest.raises(NotPlayable): prepare_reference_battle(None,draft,())
    with pytest.raises(NotPlayable): draft_movement_review(draft)
    with pytest.raises(NotPlayable): draft_movement_review(original,source_id="invalid")
    assert draft_movement_review(original)["movement_review"]["missile"] is None

def test_draft_cli_never_overwrites_original_or_existing_output(tmp_path):
    _,original=setup()
    src=tmp_path/"review.json"
    src.write_text(json.dumps(original),encoding="utf-8")
    dst=tmp_path/"candidate.json"
    assert main(["--review",str(src),"--output",str(dst),"--missile"])==0
    original_bytes=src.read_bytes()
    candidate_bytes=dst.read_bytes()
    assert main(["--review",str(src),"--output",str(dst)])==1
    assert main(["--review",str(src),"--output",str(src)])==1
    assert src.read_bytes()==original_bytes and dst.read_bytes()==candidate_bytes
