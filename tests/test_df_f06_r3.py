# -*- coding: utf-8 -*-
"""争用失败测 · dye_gate 联读锁：同一坯布批两名判级员同时落已判不得双成。

过关口径：
- 同窗已判档禁止并写两份：并发两路只成一单，另一路拒因含「已判」；
- 串行重复落已判同样被联读锁拒回。
"""
from pathlib import Path
import sys
import threading

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from db import connect, ensure_db  # noqa: E402
from seed import seed_data  # noqa: E402
from services import cloth_svc, grade_svc, wash_svc  # noqa: E402
from services import dye_gate  # noqa: E402


@pytest.fixture()
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("DYEFAST_DATA", str(tmp_path))
    ensure_db()
    seed_data()
    return tmp_path


def _mk_ready_lot(lot_no: str) -> None:
    """皂洗已达标的批：隔离出「重复已判」这唯一拒因。"""
    cloth_svc.create_item(
        {"lot_no": lot_no, "fabric": "纯棉纱卡", "gsm": 200.0, "status": "已点收"},
        "tester",
    )
    wash_svc.create_item(
        {"test_no": "WS-" + lot_no, "lot_no": lot_no, "grade": 4.0, "status": "达标"},
        "tester",
    )


def _judged_rows(lot_no: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT grade_no, actor FROM delta_grade WHERE lot_no=? AND status='已判'",
            (lot_no,),
        ).fetchall()
    return [dict(r) for r in rows]


def test_sequential_second_judged_rejected(lab):
    lot = "LOT-F06-R3A"
    _mk_ready_lot(lot)
    grade_svc.create_item(
        {"grade_no": "DG-F06-R3A-1", "lot_no": lot, "de_cmc": 0.6,
         "rank": "A级", "status": "已判"},
        "grader-a",
    )
    with pytest.raises(ValueError, match="已判"):
        grade_svc.create_item(
            {"grade_no": "DG-F06-R3A-2", "lot_no": lot, "de_cmc": 0.7,
             "rank": "B级", "status": "已判"},
            "grader-b",
        )
    rows = _judged_rows(lot)
    assert len(rows) == 1 and rows[0]["grade_no"] == "DG-F06-R3A-1"


def test_concurrent_judged_single_winner(lab):
    """两路并发抢判同一批：只许一路成，已判行不得叠出第二行。"""
    lot = "LOT-F06-R3B"
    _mk_ready_lot(lot)
    barrier = threading.Barrier(2)
    results: list[tuple[str, object]] = []
    lock = threading.Lock()

    def judge(tag: str) -> None:
        barrier.wait(timeout=10)
        try:
            item = grade_svc.create_item(
                {"grade_no": f"DG-F06-R3B-{tag}", "lot_no": lot, "de_cmc": 0.6,
                 "rank": "A级", "status": "已判"},
                f"grader-{tag}",
            )
            outcome: tuple[str, object] = ("ok", item["grade_no"])
        except ValueError as exc:
            outcome = ("reject", str(exc))
        with lock:
            results.append(outcome)

    t1 = threading.Thread(target=judge, args=("甲",))
    t2 = threading.Thread(target=judge, args=("乙",))
    t1.start(); t2.start(); t1.join(30); t2.join(30)
    assert not t1.is_alive() and not t2.is_alive()

    oks = [r for r in results if r[0] == "ok"]
    rejects = [r for r in results if r[0] == "reject"]
    assert len(oks) == 1, f"两路并发只许一路成，实得：{results}"
    assert len(rejects) == 1 and "已判" in str(rejects[0][1])
    assert len(_judged_rows(lot)) == 1


def test_dye_gate_lock_rejects_duplicate_window(lab):
    """联读锁本体：同窗已有已判档时，锁内直接拒。"""
    lot = "LOT-F06-R3C"
    _mk_ready_lot(lot)
    grade_svc.create_item(
        {"grade_no": "DG-F06-R3C-1", "lot_no": lot, "de_cmc": 0.6,
         "rank": "A级", "status": "已判"},
        "grader-a",
    )
    with pytest.raises(ValueError, match="已判"):
        with dye_gate.grade_judge_lock(lot):
            pass
