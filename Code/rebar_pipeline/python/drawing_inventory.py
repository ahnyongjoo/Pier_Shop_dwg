# -*- coding: utf-8 -*-
"""도면(교각도 18~21)에 있는 철근 관련 요소를 전부 뽑아 모델 반영 상태와 대조한다(RULES G7: 도면 전체를 검토해서 모델을 만든다).
풍선(P1~P6 …), 표 제목, 주기(※ 배근 상세 문장), 상세도 제목을 도면에서 읽고, REGISTRY 에 상태가 없는 새 요소가 나오면 '미검토'로 FAIL 시킨다.
상태: 반영 / 부분 / 보류 / 미반영 / 해당없음. 사용: python drawing_inventory.py (표 출력 + 종료코드)"""
import os
import re
import sys
import collections

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drawing_reader as DR
import ezdxf

BASE = r"D:\★Pier 자료\pier_v1\Pier_T_rebar\심수석님 검토 파일\대호지교"

# (도면 요소 이름 또는 정규식, 상태, 모델에서의 처리/이유)
REGISTRY = [
    (r"^P1$", "반영", "주철근 S32 112개(RULES R6)"),
    (r"^P2$", "반영", "주철근 S29 112개, P1 보다 0.4 m 짧음(R6)"),
    (r"^P3$", "반영", "원형 띠철근 H19 @150, 닫힌 원(R1)"),
    (r"^P3-1$", "반영", "원형 띠철근, 닫힌 원(R1)"),
    (r"^P3-2$", "반영", "H16 @300 겹친 반원 세트, 이음 엇갈림(R7)"),
    (r"^P4$", "반영", "저부철근(R3)"),
    (r"^P5$", "반영", "중간 타이 # 자, 띠철근 위에서 아래로(R2)"),
    (r"^P6$", "반영", "피복유지철근 U자(R4)"),
    (r"철근망 최하단 저부철근 상세도", "반영", "P4·P6 형상(R3·R4), 아랫끝 = PB+250(R6)"),
    (r"기둥 및 말뚝 철근 변화치수 TABLE", "반영", "drawing_reader.read_variation_table"),
    (r"철근재료표", "반영", "drawing_reader.read_material_tables"),
    (r"이 형 철 근 상 세", "반영", "형식 I~VII 를 재료표 치수로 반영(RULES R1~R7)"),
    (r"기둥 및 말뚝위치 TABLE", "반영", "교각 좌표(daehoji_pier_from_dxf)"),
    (r"띠철근 배근 간격|N\d@", "반영", "구간별 @150/@300 (변화치수표 H1~H4·N1~N4)"),
    (r"원형 띠철근의 이음 부분이 엇갈리도록", "부분", "P3-2 이음 90° 엇갈림 반영. P3·P3-1 은 닫힌 원(R1)이라 이음 없음"),
    (r"이음부에 띠철근이 배근되지 않도록", "보류", "주철근 커플러 보류 방침이라 이음부 위치 없음"),
    (r"시공 이음부 첫번째 배근 위치|1/2지점에|첫 번째 띠철근이 위치하도록|단면 변화부", "부분", "첫 띠철근 = 윗끝에서 H6 아래(R5). 시공 이음부 1/2 간격 규칙은 이음부 위치가 없어 미적용"),
    (r"SPACER|SP1|SP2|PL-50X4", "미반영", "스페이서 판 SP1(R=269)·SP2(R=252), C.T.C 3,000 — 형상·위치 상세(S=NONE) 읽기 필요"),
    (r"철근오름방지공|오름방지철판|1\.800x1\.800", "미반영", "오름방지철판 1.8×1.8×6 + 저부철근 용접"),
    (r"용접 재료표|용  접|\(4mm\)", "미반영", "용접(4 mm)은 모델링하지 않음, 길이만 표에 있음"),
    (r"커플러|COUPLER", "보류", "사용자 방침: 커플러 보류"),
    (r"희생강관|기반암|점토|점 토|1/β|진흙선", "부분", "지층·강관 위치는 콘크리트 모델에 없음. 단부구역 정의(주기)는 구간 표로 반영"),
    (r"단면 [A-E]-[A-E]", "반영", "단면 A-A~E-E 는 모두 같은 # 자 배치(drawing_reader.read_section_lines)"),
    (r"기둥 및 말뚝상세도|띠철근$|주 철 근|2단철근|1단철근", "반영", "표제 / 철근 구분"),
    (r"^H1[69]$|^S\d\d$|^(I|II|III|IV|V|VI|VII|VIII)$|형 식|번 호|^[ab]$|SD[45]00|소   계|총   계", "반영", "재료표 머리글·직경·형식·소계(표에서 읽음)"),
    (r"저면 피복유지 철근|저부 ?철근|피복유지철근", "반영", "P4(저부철근)·P6(피복유지철근) 반영(R3·R4). 용접은 미반영"),
    (r"C\.T\.C", "미반영", "스페이서 간격 C.T.C 3,000 — 스페이서 미반영"),
    (r"^용 접$", "미반영", "용접(4 mm)은 모델링하지 않음"),
    (r"^지반고$|^구 분$|^철근$|\(TON\)|총중량|\(KG/M\)|단위중량|\(M\)|총길이|^길 이$|^[ABCDR]$|개 수|직 경|^\"$", "해당없음", "재료표 머리글"),
    (r"S=|NONE|^H\d?$|^N\d$|\(EL\.\)|^NO\.$|^P\d+$|공  종|구  분|규  격|길  이|\(교각당\)|\(전체분\)", "해당없음", "표 머리글·축척·교각 이름"),
    (r"설계 하중|설계 방법|한계상태|재     료|콘크리트|철      근|KL-510|fck|fy=", "반영", "설계 방법·fck·fy 는 도면에서 읽음(RULES L6·L7)"),
    (r"EA|D 19|D 29|D 32|D13|D16|D19|D22|D25|D29|D32|커플러 외경|체결후|덮|테이퍼|잭|연결구|NOTE|SLIP|안전여부|감독원|제출하여", "보류", "커플러 표(보류)"),
    (r"^\(기둥상단 단부구역\)|^\(말뚝하단 단부구역\)|9\.0m|3\.0m|말뚝가구|모멘트 고정점|이상의 길이|내려간|압축부재|또는 300|※|^- |^\d\. |이하$", "부분", "단부구역 주기 문장 — 구간 표(N1~N4)로 반영, 문장 자체는 코드에 없음"),
    (r"S\d\d @ 127", "미반영", "정면도 풍선 S32/S29 @127 — 단면 @140 · 표 112개(링당 56)와 다름, 확인 필요(도면 불일치)"),
]


def collect():
    items = collections.OrderedDict()
    for key in ("교각도(18)", "교각도(19)", "교각도(20)", "교각도(21)"):
        f = DR.find_dxf(BASE, key)
        doc, it = DR._mtexts(f)
        for _, _, t in it:
            if re.fullmatch(r"[-\d.,~@=()\s%]+", t):
                continue
            items.setdefault(t, set()).add(key)
        for e in doc.modelspace():
            if e.dxftype() == "INSERT" and e.attribs:
                a = {x.dxf.tag: x.dxf.text for x in e.attribs}
                if a.get("RB_NO"):
                    items.setdefault(a["RB_NO"], set()).add(key)
                    if a.get("RB_DIA") and "@ 127" in a["RB_DIA"]:
                        items.setdefault("%s @ 127" % a["RB_DIA"].split()[0], set()).add(key)
    return items


def main():
    items = collect()
    res = collections.OrderedDict()
    unknown = []
    for t, srcs in items.items():
        for pat, st, why in REGISTRY:
            if re.search(pat, t):
                res[t] = (st, why, sorted(srcs))
                break
        else:
            unknown.append(t)
    cnt = collections.Counter(v[0] for v in res.values())
    print("도면 요소 %d개: %s, 미검토 %d" % (len(items), dict(cnt), len(unknown)))
    for t in unknown:
        print("미검토:", t[:80])
    # 요약: 상태별로 대표 요소
    for st in ("미반영", "보류", "부분"):
        why = sorted(set((v[1]) for k, v in res.items() if v[0] == st))
        for w in why:
            print("[%s] %s" % (st, w))
    return res, unknown


if __name__ == "__main__":
    r, u = main()
    sys.exit(1 if u else 0)
