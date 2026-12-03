# -*- coding: utf-8 -*-
"""失败测乙 · wash_svc 皂洗灯：判级齐套灯不得把皂洗未测涂成可判。

灯号口径：
- 皂洗未测 / 尚无皂洗 → 红灯，gradeable=False，拒因含「皂洗」「未测」；
- 皂洗达标 → 绿灯，gradeable=True。
"""
from pathlib import Path
import sys

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from db import ensure_db  # noqa: E402
from seed import seed_data  # noqa: E402
from services import cloth_svc, wash_svc  # noqa: E402


@pytest.fixture()
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("DYEFAST_DATA", str(tmp_path))
    ensure_db()
    seed_data()
    return tmp_path


def _mk_lot(lot_no: str, wash_status: str | None) -> None:
    cloth_svc.create_item(
        {"lot_no": lot_no, "fabric": "纯棉斜纹", "gsm": 180.0, "status": "已点收"},
        "tester",
    )
    if wash_status is not None:
        wash_svc.create_item(
            {"test_no": "WS-" + lot_no, "lot_no": lot_no,
             "grade": 0.0, "status": wash_status},
            "tester",
        )


def test_lamp_red_when_wash_untested(lab):
    lot = "LOT-F06-R2A"
    _mk_lot(lot, "未测")
    lamp = wash_svc.grade_light(lot)
    assert lamp["gradeable"] is False
    assert lamp["wash_status"] == "未测"
    assert "皂洗" in lamp["reason"] and "未测" in lamp["reason"]


def test_lamp_red_when_wash_blank(lab):
    lot = "LOT-F06-R2B"
    _mk_lot(lot, None)
    lamp = wash_svc.grade_light(lot)
    assert lamp["gradeable"] is False
    assert "皂洗" in lamp["reason"]


def test_lamp_green_when_wash_done(lab):
    lot = "LOT-F06-R2C"
    _mk_lot(lot, "达标")
    lamp = wash_svc.grade_light(lot)
    assert lamp["gradeable"] is True
    assert lamp["wash_status"] == "达标"
    assert lamp["reason"] == ""
