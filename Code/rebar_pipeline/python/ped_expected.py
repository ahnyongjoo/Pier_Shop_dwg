# -*- coding: utf-8 -*-
"""S1·S2(받침 보강철근)의 기준을 '대좌 상면'으로 두었을 때(params coping_rebar.s1s2.reference == 'pedestal_top') G4 검사가 읽을 기대값을 만든다.
expected.G4.ped_halves = {girder: [{poly: 대좌 반쪽 평면 윤곽, top: 상면 z}]}, expected.G4.s_per_girder 의 dz 를 s1s2 값으로 갱신 — 마크 번호·교량별 숫자를 검사 코드에 쓰지 않는다."""


def apply(params, expected):
    ss = params["coping_rebar"].get("s1s2")
    if not ss or ss.get("reference") != "pedestal_top":
        return expected
    bs, steps = params["bearing_seats"], params["coping"]["top_steps"]
    h1 = {(b["girder_line"], b["row"]): b["h1"] for b in bs["bearings"]}
    halves = {}
    for g in range(1, len(steps) + 1):
        sh = (g - bs["reference_girder"]) * bs["pitch_x"]
        halves[str(g)] = [{"poly": [[p[0] + sh, p[1]] for p in bs["pedestal_girder5"][k]], "top": steps[g - 1]["z"] + h1[(g, row)]}
                          for k, row in (("front_half", "front"), ("rear_half", "rear"))]
    G = expected["G4"]
    G["ped_halves"] = halves
    for m in list(G.get("s_per_girder", {})):
        n_per, _dz = G["s_per_girder"][m]
        G["s_per_girder"][m] = [n_per, ss[m.lower()]["z_below_top"]]
    return expected
