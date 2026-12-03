# -*- coding: utf-8 -*-
"""失败测甲 · grade_svc 已判写口：皂洗未测/空白禁止落已判。

过关口径：
- 已判行数不增；
- 拒因落在判级条（ValueError 文案含皂洗未测）；
- 皂洗保持未测。
"""
from pathlib import Path
import sys

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from db import connect, ensure_db  # noqa: E402
from seed import seed_data  # noqa: E402
from services import cloth_svc, grade_svc, wash_svc  # noqa: E402


def _judged_count(lot_no: str) -> int:
    with connect() as conn:
        return int(conn.execute(
            "SELECT COUNT(*) AS c FROM delta_grade WHERE lot_no=? AND status='已判'",
            (lot_no,),
        ).fetchone()["c"])


def _wash_status(lot_no: str) -> str | None:
    with connect() as conn:
        r = conn.execute(
            "SELECT status FROM wash_fast WHERE lot_no=? ORDER BY id DESC LIMIT 1",
            (lot_no,),
        ).fetchone()
    return str(r["status"]) if r else None


def _mk_lot(lot_no: str, wash_status: str | None) -> None:
    cloth_svc.create_item(
        {"lot_no": lot_no, "fabric": "麻棉平纹", "gsm": 150.0, "status": "已点收"},
        "tester",
    )
    if wash_status is not None:
        wash_svc.create_item(
            {
                "test_no": "WS-" + lot_no,
                "lot_no": lot_no,
                "grade": 0.0,
                "status": wash_status,
            },
            "tester",
        )


@pytest.fixture()
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("DYEFAST_DATA", str(tmp_path))
    ensure_db()
    seed_data()
    return tmp_path


def test_create_judged_blocked_when_wash_untested(lab):
    """皂洗栏为未测：已判写口必须拒，已判行数不增，皂洗保持未测。"""
    lot = "LOT-F06-R1A"
    _mk_lot(lot, "未测")
    before = _judged_count(lot)
    with pytest.raises(ValueError, match="皂洗.*未测"):
        grade_svc.create_item(
            {"grade_no": "DG-F06-R1A", "lot_no": lot, "de_cmc": 0.8,
             "rank": "A级", "status": "已判"},
            "grader-a",
        )
    assert _judged_count(lot) == before == 0
    assert _wash_status(lot) == "未测"


def test_create_judged_blocked_when_wash_blank(lab):
    """皂洗栏整行为空（尚无皂洗）：同样禁止落已判。"""
    lot = "LOT-F06-R1B"
    _mk_lot(lot, None)
    with pytest.raises(ValueError, match="皂洗"):
        grade_svc.create_item(
            {"grade_no": "DG-F06-R1B", "lot_no": lot, "de_cmc": 0.9,
             "rank": "B级", "status": "已判"},
            "grader-a",
        )
    assert _judged_count(lot) == 0
    assert _wash_status(lot) is None


def test_update_to_judged_blocked_when_wash_untested(lab):
    """待判件改已判同样走写口闸：皂洗未测必须拒，原条仍待判。"""
    lot = "LOT-F06-R1C"
    _mk_lot(lot, "未测")
    item = grade_svc.create_item(
        {"grade_no": "DG-F06-R1C", "lot_no": lot, "de_cmc": 1.1,
         "rank": "待定", "status": "待判"},
        "grader-a",
    )
    with pytest.raises(ValueError, match="皂洗.*未测"):
        grade_svc.update_status(item["id"], "已判", "grader-b")
    assert grade_svc.get_item(item["id"])["status"] == "待判"
    assert _judged_count(lot) == 0
    assert _wash_status(lot) == "未测"


def test_create_judged_allowed_when_wash_done(lab):
    """对照组：皂洗已达标时本切口不拦已判。"""
    lot = "LOT-F06-R1D"
    _mk_lot(lot, "达标")
    item = grade_svc.create_item(
        {"grade_no": "DG-F06-R1D", "lot_no": lot, "de_cmc": 0.5,
         "rank": "A级", "status": "已判"},
        "grader-a",
    )
    assert item["status"] == "已判"
    assert _judged_count(lot) == 1
