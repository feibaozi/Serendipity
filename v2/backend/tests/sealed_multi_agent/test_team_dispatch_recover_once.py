import sqlite3
from contextlib import closing

import pytest

from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary, team_workspace as ws
from test_team_dispatch import assignment, inputs, sample_reply


@pytest.mark.parametrize("role, fails_again", [("method", False), ("data", True)])
def test_local_recovery_uses_original_packet_once(role, fails_again):
    with closing(sqlite3.connect(":memory:")) as db:
        source = inputs()
        source["first_reply"]["assignments"] = [assignment(role)]
        initial = dispatch.start(db, "p", **source)
        packet = dispatch.dispatch(db, "p", role)
        binding = packet["binding"]
        def claim(head, key=binding):
            return dispatch.recover_once(db, "p", role, expected_head=head, binding=key)

        with pytest.raises(ValueError, match="not eligible"):
            claim(dispatch.status(db, "p")["head"])
        failed = dispatch.collect(db, "p", role, binding=binding, error="No transport configured")
        db.commit()
        original = dispatch._history(db, "p")
        notebook = ws.view(db, initial["notebook"])
        with pytest.raises(ValueError, match="head changed"):
            claim(initial["head"])
        with pytest.raises(ValueError, match="unbound"):
            claim(failed["head"], "wrong")
        assert dispatch._history(db, "p") == original
        assert claim(failed["head"]) == packet
        db.rollback()
        assert dispatch.status(db, "p") == failed
        assert claim(failed["head"]) == packet
        db.commit()
        claimed = dispatch.status(db, "p")
        assert claimed["tasks"][role]["state"] == "dispatched"
        assert dispatch._history(db, "p")[:-1] == original
        assert ws.view(db, claimed["notebook"]) == notebook
        with pytest.raises(ValueError, match="not eligible"):
            claim(claimed["head"])
        receipt = dict(error="Still unavailable") if fails_again else dict(reply=sample_reply(role))
        final = dispatch.collect(db, "p", role, binding=binding, **receipt)
        assert final["tasks"][role]["state"] == ("failed" if fails_again else "returned")
        with pytest.raises(ValueError, match="not eligible"):
            claim(final["head"])


def test_saved_summary_blocks_recovery_even_with_current_head():
    with closing(sqlite3.connect(":memory:")) as db:
        source = inputs()
        source["first_reply"]["assignments"] = [assignment("method")]
        dispatch.start(db, "p", **source)
        binding = dispatch.dispatch(db, "p", "method")["binding"]
        failed = dispatch.collect(db, "p", "method", binding=binding, error="No transport")
        packet = summary.preview(db, "p")
        summary.submit(db, "p", binding=packet["binding"], reply=dict(items=[
            dict(role="method", outcome="unresolved", reason="No receipt", basis="No transport")],
            next_step="wait_material", reason="Need a receipt"))
        before = db.total_changes
        with pytest.raises(ValueError, match="already summarized"):
            dispatch.recover_once(db, "p", "method", expected_head=failed["head"], binding=binding)
        assert db.total_changes == before and dispatch.status(db, "p") == failed
