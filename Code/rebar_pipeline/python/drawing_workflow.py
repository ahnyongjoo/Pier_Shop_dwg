# -*- coding: utf-8 -*-
"""'모델에서 도면화' 작업 순서(data/drawing_workflow.json)를 읽고 점검한다. 사용: python drawing_workflow.py
단계 번호·이름·구현 상태는 JSON 이 원본이다. 코드에 순서를 박지 않는다."""
import json
import sys
from pathlib import Path

F = Path(__file__).resolve().parent.parent / "data" / "drawing_workflow.json"


def load():
    return json.loads(F.read_text(encoding="utf-8"))


def status():
    w = load()
    steps = w["단계"]
    nums = [s["번호"] for s in steps]
    problems = []
    if nums != list(range(1, len(nums) + 1)):
        problems.append("단계 번호가 1부터 이어지지 않음")
    for s in steps:
        if s.get("구현") not in ("미구현", "일부", "완료"):
            problems.append("단계 %s 구현 상태 값 이상" % s["번호"])
    done = sum(1 for s in steps if s["구현"] == "완료")
    return dict(total=len(steps), done=done, steps=[(s["번호"], s["이름"], s["구현"]) for s in steps], problems=problems, goal=w.get("현재 목표"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    st = status()
    for n, name, s in st["steps"]:
        print("%d. %s — %s" % (n, name, s))
    print("완료 %d/%d, 현재 목표: %s" % (st["done"], st["total"], st["goal"]))
    for p in st["problems"]:
        print("문제:", p)
