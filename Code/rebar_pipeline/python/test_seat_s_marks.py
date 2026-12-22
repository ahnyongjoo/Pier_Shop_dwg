# -*- coding: utf-8 -*-
"""seat_s_marks 단독 시험: python test_seat_s_marks.py <프로젝트 복사본 폴더>  (구조읽기.json·시트는 읽기만 함, 쓰지 않음)
받침대 수 × 격자 위치 수 = 재료표 S 마크(ㄷ형) 본수인지, 길이 = 재료표 L 인지 확인한다."""
import glob, json, os, sys
import table_generic as TG
import seat_s_marks as SM

sys.stdout.reconfigure(encoding="utf-8")
root = sys.argv[1]
sheet = sorted(glob.glob(os.path.join(root, "01 변환_dxf", "교각별", "__배근시트_표1.dxf")))[0]
S = json.load(open(glob.glob(os.path.join(root, "02 모델", "교각_표1", "구조읽기.json*"))[0], encoding="utf-8"))
S["structure"].pop("bearing_pedestals", None)
peds, notes, issues = SM.read(S, sheet)
print("받침대", len(peds), "메모", notes, "점검", issues)
rows = {r["mark"]: r for r in TG.read_rows(sheet)}
ok = True
for mk, r in rows.items():
    if mk[0] != "S" or r["type"] != "III":
        continue
    A = r["dims"][0]
    e1_axis = A > max(p["C6"] for p in peds) + 200                  # coping_rebar 와 같은 규칙: 긴 쪽이면 e1 방향 철근(위치 = short_bars)
    n = sum(len(p["short_bars"] if e1_axis else p["long_bars"]) for p in peds)
    print(mk, "방향", "e1(긴 변)" if e1_axis else "e2(짧은 변)", "만들 수", n, "재료표", r["n"], "길이 L", r["L_mm"], "= A+2·다리", A + 2 * r["dims"][1])
    ok &= (n == r["n"])
print("S1·S2 본수 일치" if ok else "본수 불일치")
sys.exit(0 if ok else 1)
