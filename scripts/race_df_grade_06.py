#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""race_df_grade_06 · 两路并发抢判同一坯布批。

对运行中的色牢度染厂台（默认 http://127.0.0.1:13405）：
1. 造一个皂洗已达标的专用批（隔离出「重复已判」这唯一拒因）；
2. 两名判级员（两线程）同窗并发 POST /api/grades 落已判；
3. 过关口径：恰好一路成、一路拒（拒因含「已判」），该批已判行数 == 1。

用法：python scripts/race_df_grade_06.py [base_url]
"""
from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request
import urllib.error

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:13405").rstrip("/")
STAMP = str(int(time.time()))
LOT = "LOT-RACE-06-" + STAMP


class Client:
    def __init__(self) -> None:
        self.cookie = ""

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        req = urllib.request.Request(
            BASE + path,
            method=method,
            data=json.dumps(body).encode("utf-8") if body is not None else None,
            headers={"Content-Type": "application/json", "Cookie": self.cookie},
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                set_cookie = resp.headers.get("Set-Cookie")
                if set_cookie:
                    self.cookie = set_cookie.split(";", 1)[0]
                return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            try:
                payload = json.loads(exc.read().decode("utf-8") or "{}")
            except json.JSONDecodeError:
                payload = {}
            return exc.code, payload


def main() -> int:
    c = Client()
    st, _ = c.call("POST", "/api/login", {"username": "dispatcher", "password": "dyefast"})
    assert st == 200, f"登录失败：{st}"

    # 专用批：坯布已点收 + 皂洗达标，唯一可触发的就是「同窗重复已判」。
    st, b = c.call("POST", "/api/cloths", {
        "lot_no": LOT, "fabric": "纯棉纱卡", "gsm": 200.0, "status": "已点收",
    })
    assert st == 200, f"建批失败：{st} {b}"
    st, b = c.call("POST", "/api/washes", {
        "test_no": "WS-RACE-06-" + STAMP, "lot_no": LOT, "grade": 4.0, "status": "达标",
    })
    assert st == 200, f"建皂洗失败：{st} {b}"

    results: list[tuple[str, int, dict]] = []
    barrier = threading.Barrier(2)
    lock = threading.Lock()

    def judge(tag: str) -> None:
        cc = Client()
        cc.cookie = c.cookie
        barrier.wait(timeout=10)
        out = cc.call("POST", "/api/grades", {
            "grade_no": f"DG-RACE-06-{tag}-{STAMP}", "lot_no": LOT,
            "de_cmc": 0.6, "rank": "A级", "status": "已判",
        })
        with lock:
            results.append((tag, out[0], out[1]))

    t1 = threading.Thread(target=judge, args=("甲",))
    t2 = threading.Thread(target=judge, args=("乙",))
    t1.start(); t2.start(); t1.join(30); t2.join(30)

    for tag, code, body in results:
        print(f"判级员{tag}: HTTP {code} {json.dumps(body, ensure_ascii=False)[:120]}")

    oks = [r for r in results if r[1] == 200]
    rejects = [r for r in results if r[1] == 400]
    assert len(oks) == 1, f"两路并发只许一路成，实得 {len(oks)} 路成"
    assert len(rejects) == 1 and "已判" in str(rejects[0][2].get("detail", "")), \
        f"另一路须被联读锁拒且拒因含已判，实得：{rejects}"

    st, b = c.call("GET", "/api/grades")
    judged = [i for i in b.get("items", []) if i.get("lot_no") == LOT and i.get("status") == "已判"]
    assert len(judged) == 1, f"{LOT} 已判行数须为 1，实得 {len(judged)}"
    print(f"过关：两路并发抢判 {LOT} 只成一单（{judged[0]['grade_no']}），已判行数=1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
