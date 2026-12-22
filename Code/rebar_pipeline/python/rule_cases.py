# -*- coding: utf-8 -*-
"""규칙별 '경우의 수' 등록부(RULES G19, 사용자 지시 2026-11-04: 5개 교각을 고치며 만든 규칙을 전부 코드화하고 경우의 수를 다 만들어 둔다).
어떤 교각 도면이 들어와도: ① 어느 경우에 해당하는지 도면에서 판정하고 ② 코드가 지원하는 경우면 규칙대로 만들고
③ 지원하지 않는 경우(새 마크·새 형식·새 직경·다른 링 수 등)면 모델을 만들지 않고 멈춰서 이슈(엑셀)로 올려 사용자에게 묻는다.
각 규칙: id, 이름, 도면에서 경우를 판정하는 함수(detect), 경우 목록(cases: 경우ID -> (설명, 지원 상태, 코드 위치)).
지원 상태: "일반화" = 도면에서 읽어 어떤 교각이든 / "대호지 전용" = 좌표·개수가 코드에 박혀 있어 새 도면은 일반화 필요 / "미지원" = 코드 없음.
사용: python rule_cases.py        (12개 교각 판정표 + 지원 여부 점검, 미지원이 있으면 종료코드 2)
      python rule_cases.py --md   (DOC 에 RULE_CASES.md 를 만든다)"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

SUPPORTED_MARKS = {  # 마크 -> (형식, 직경) : 코드가 아는 철근 (기둥·말뚝 교각도 18~21)
    "P1": ("I", "S32"), "P2": ("I", "S29"), "P3": ("II", "H19"), "P3-1": ("VI", "H19"),
    "P3-2": ("VII", "H16"), "P4": ("III", "H19"), "P5": ("I", "H19"), "P6": ("V", "S32"),
}
DESIGN_METHODS = ("한계상태설계법", "강도설계법")  # L6 이음장 정책이 있는 방법
KNOWN_SHAPES = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII")

# 규칙 -> 경우 목록 (ID: (설명, 지원 상태, 코드 위치))
RULES = {
    "G4": ("dwg → dxf 변환", {
        "G4-a": ("새 dwg / 바뀐 dwg", "일반화", "dwg_to_dxf_all.py"),
        "G4-b": ("이미 변환된 dxf", "일반화", "dwg_to_dxf_all.py (manifest)"),
        "G4-c": ("폴더를 못 찾음 → D:\\ 에서 파일명으로 찾기", "일반화", "dwg_to_dxf_all.py"),
    }),
    "G7": ("도면 요소 전수 검토", {
        "G7-a": ("등록된 요소(반영/부분/보류/미반영)", "일반화", "drawing_inventory.py REGISTRY"),
        "G7-b": ("새 요소(미검토) → 멈춤", "일반화", "model_pipeline 단계 1"),
    }),
    "G13": ("재료표 총중량 검산", {
        "G13-a": ("코핑 표 총 계", "일반화", "verify_tables.py"),
        "G13-b": ("기둥·말뚝 표 2블록 총 계 합", "일반화", "verify_tables.py"),
        "G13-c": ("〃 표기 해석", "일반화", "drawing_reader.read_coping_table/read_material_tables"),
    }),
    "L6": ("이음장(설계 방법별)", {
        "L6-a": ("한계상태설계법 → 이음 50% (엑셀 조건)", "일반화", "Code/tools/anchor_len.py"),
        "L6-b": ("강도설계법 → B급 이음 1.3·l_d", "일반화", "Code/tools/anchor_len.py"),
        "L6-c": ("도면에 j 값이 있음 → 도면 우선", "일반화", "daehoji_column_pile_rebar.p32_lap_j"),
        "L6-d": ("그 밖의 설계 방법", "미지원", "-"),
    }),
    "L7": ("콘크리트 fck 구간(구조도)", {
        "L7-a": ("끊어치기 3.0 + H6 구간 / H7 / 수중불분리 2.5 구조", "일반화", "drawing_reader.read_concrete_zones"),
        "L7-b": ("다른 구간 구성", "미지원", "-"),
    }),
    "R1": ("띠철근 P3·P3-1 닫힌 원(커플러 무시)", {
        "R1-a": ("P3 형식 II, P3-1 형식 VI", "일반화", "daehoji_column_pile_rebar.py"),
        "R1-b": ("P3-1 이 반원 2개 이음으로 표기", "미지원", "AS-04 보류(원 1개로 봄)"),
    }),
    "R2": ("타이 P5 # 격자·위→아래 바깥 갈고리", {
        "R2-a": ("# 격자 오프셋·선 길이를 단면에서 읽음", "일반화", "drawing_reader.read_section_lines"),
        "R2-b": ("갈고리 90°(다리 200) / 135°(다리 265)", "일반화", "daehoji_column_pile_rebar.py R2"),
        "R2-c": ("다른 격자 구성(방사형 등)", "미지원", "-"),
    }),
    "R3": ("저부철근 P4 (형식 III, 다리 위)", {
        "R3-a": ("기둥당 4개(0·45·90·135°)", "일반화", "daehoji_column_pile_rebar.py"),
        "R3-b": ("바닥 높이: 상세도에 치수 없음 → P1 아랫끝+200", "일반화", "AS-06 (가정, 결정 대기)"),
    }),
    "R4": ("피복유지철근 P6 U자", {
        "R4-a": ("기둥당 8개 45° 간격", "일반화", "daehoji_column_pile_rebar.py"),
        "R4-b": ("개수·간격이 다른 도면", "미지원", "-"),
    }),
    "R5": ("띠철근 위치·구간(변화치수표)", {
        "R5-a": ("구간 4개(H1~H4 모두 > 0)", "일반화", "daehoji_column_pile_rebar.ZONES"),
        "R5-b": ("구간 일부가 0(H3·H4 = 0, 구간 2~3개)", "일반화", "ZONES 에서 0 구간 건너뜀(P3·P4·P5·P7·P12 로 확인)"),
        "R5-c": ("구간합 ≠ H5+H7−H6", "일반화", "check_rules / audit 에서 FAIL → 이슈"),
    }),
    "R6": ("철근망 위치·길이(DD-08)", {
        "R6-a": ("아랫끝 PB+250, 윗끝 CL+1500, 길이 = 표 L + 3,000", "일반화", "read_bottom_cover/read_top_offset"),
        "R6-b": ("P2 가 P1 보다 윗끝 짧음(도면 정면도 우측 상세)", "일반화", "read_axial_ends"),
        "R6-c": ("P1·P2 길이가 같거나 P1 이 짧음", "미지원", "-"),
        "R6-d": ("말뚝 길이·지반고가 교각마다 다름", "일반화", "daehoji_pier_from_dxf.py (교각별 PB·CL·지반)"),
    }),
    "R7": ("P3-2 반원 2개 + 겹침 J + 다리 B", {
        "R7-a": ("J = 이음장표(fck 40 → 370 / 24 → 500)", "일반화", "p32_lap_j"),
        "R7-b": ("도면에 j 값이 있음", "일반화", "L6-c"),
    }),
    "C-cov": ("피복 우선(G18 단서)", {
        "Ccov-a": ("중심 피복 < 120 → 120 에 맞춤, 재료표 길이 오류로 기록", "일반화", "coping_general.build_stirrups COVER (코핑 스터럽)"),
        "Ccov-b": ("도면 선이 120 보다 깊음 → 그대로", "일반화", "coping_general.build_stirrups (min/max 클램프)"),
        "Ccov-c": ("기둥·말뚝 철근 피복 점검", "미지원", "도면에 피복 값 없음(DD-07)"),
    }),
    "C1": ("코핑 철근 C1~C26 생성", {
        "C1-a": ("코핑구조도(뷰 위치가 달라도 됨): 제목 + 윤곽으로 뷰를 찾음", "일반화", "coping_reader.read_views"),
        "C1-b": ("P10~P12 코핑: 같은 구조도·재료표(교각도 17)", "일반화", "coping_shear.table_from_coping_17"),
        "C1-c": ("스터럽 그룹 개수 = 표 n / 박스 열 수, 정면도 수직선 순서대로 마크에 배정, 풍선으로 교차 확인", "일반화", "coping_general.build_stirrups"),
        "C1-d": ("다른 코핑(폭·단 수·마크 수가 다름)", "미지원", "-"),
    }),
    "G20": ("코핑 철근 형상 I~VIII 공통(rebar_shapes.py) + 예전 작업 폴더 규칙", {
        "G20-a": ("형식 I·II·III·IV·V·VI·VII·VIII 길이 공식(표 L 과 52행 일치)", "일반화", "rebar_shapes.sharp_length (python rebar_shapes.py 로 검증)"),
        "G20-b": ("형식별 국부 중심선 모양(I~VII)", "일반화", "rebar_shapes.local_polyline (VII 경사 끝점은 표 각도 반올림으로 도면 점과 ≤30 mm 차 → 배치는 도면 점)"),
        "G20-c": ("V 박스 = 바닥 ⊔(다리 = 박스 전체 높이) + 뚜껑 ⊓(다리 C=510), 겹침 C, 별도 연결철근 없음", "일반화", "rebar_shapes 'V'; 생성기 C12~C18"),
        "G20-d": ("굽힘 최소 내면반지름 KDS 14 20 50 (D10~25 3db, D29~35 4db, D38~ 5db, 스터럽 D16 이하 2db)", "일반화", "rebar_shapes.bend_radius"),
        "G20-e": ("135° 갈고리: 각도 = 표 호 길이 B / 반지름 R, 꼬리 = C (호가 직선 끝보다 약 60 볼록)", "일반화", "coping_shear.build_loops_hooks"),
        "G20-f": ("피복은 철근 중심 기준 120(표면 기준 아님): 스터럽 위·아래·바깥 옆이 120 미만이면 120 에 맞춤", "일반화", "coping_general.build_stirrups COVER"),
        "G20-g": ("타이 다리 방향 = 콘크리트 안쪽(가까운 바깥면의 반대, 하면 관통이면 위로)", "일반화", "coping_shear.build_ties (span_at)"),
        "G20-h": ("갈고리(VIII) 방향 = 수평, 가까운 폭 바깥쪽", "일반화", "coping_shear.build_loops_hooks"),
        "G20-i": ("배치 위치(정면도 선·점, 단면 점)를 도면에서 읽어 형상에 적용: 주철근·스터럽·고리·갈고리·타이 전부", "일반화", "coping_build.py (= coping_general + coping_shear, 기존 대호지 전용 결과와 26마크 일치)"),
        "G21-a": ("뷰 찾기: 제목 글자 + 콘크리트 윤곽 덩어리, 기준점 = 윤곽 bbox 최솟값(도면 위치가 달라도 됨)", "일반화", "coping_reader.read_views"),
        "G21-b": ("풍선(RB_NO) → 지시선(CS-DIML) 끝점 → 철근 선, 표 길이(a·b·c·d)와 같은 선분 사슬로 철근 하나를 정함", "일반화", "coping_reader.balloon_hits/find_chains"),
        "G21-c": ("조립도 ①②CYCLE 의 주철근 C1~C11(형식 I·II·IV·VII)", "일반화", "coping_general.build_main_bars (기존 결과와 ≤1.85 mm, 다른 위치 도면 dxf 에서도 11마크 전부 읽힘)"),
        "G21-d": ("단면 점 → 폭 방향 위치(1주기·2주기)", "일반화", "coping_general.section_w"),
        "G21-e": ("같은 길이 사슬 후보가 둘 이상이거나 없음 → 멈춤(추정 금지)", "일반화", "coping_general.build_main_bars (미해결 목록)"),
    }),
    "G22": ("도면에 의존하는 값을 도면에서 읽기(파일 이름·번호·박힌 값 제거)", {
        "G22-a": ("도면 파일 구분 = 내용(말뚝좌표·재료표 제목·단면 A-A·두부보 등), 파일 이름·번호 무관", "일반화", "drawing_reader.classify_dxf/discover/find_dxf"),
        "G22-b": ("기둥 지름·코핑 로컬 기둥 중심(s, w)·코핑 높이 = 코핑구조도 평면도 호·코핑 윤곽", "일반화", "coping_reader.plan_columns, daehoji_pier_from_dxf.py"),
        "G22-c": ("타이 간격 = 정면도 주기 N5@..=H5", "일반화", "drawing_reader.read_tie_spacing"),
        "G22-d": ("P6 놓이는 반지름 = 바깥 링 중심 반지름 R_P1(도면 단면 점)", "일반화", "daehoji_column_pile_rebar.R_P6"),
        "G22-e": ("2주식이 아닌 교각(기둥 1개·3개 이상)", "미지원", "daehoji_pier_from_dxf.py 에서 멈춤"),
        "G22-f": ("P4 저부철근 바닥 높이 = P1 아랫끝 + 200 (상세도에 치수 없음, 가정 AS-06)", "일반화", "AS-06 결정 대기"),
    }),
    "G23": ("CAD 표기 이름 설정 파일화(data/cad_standard.json)", {
        "G23-a": ("레이어(CS-CONC-MAJR·CS-RBAR-MAJR·CS-DIML)·풍선 속성(RB_NO)·점 블록(CSBSEC1)·뷰 제목·단면 이름을 설정 파일에서 읽음", "일반화", "coping_reader.STD (cad_standard.json)"),
        "G23-b": ("다른 CAD 표준의 도면: 설정 파일의 이름만 바꾸면 같은 규칙 적용(이름이 달라 못 찾으면 멈춤)", "일반화", "data/cad_standard.json"),
        "G23-c": ("풍선·지시선 구조가 다른 표기(지시선이 선이 아닌 폴리선·인출선 객체 등)", "미지원", "coping_reader.balloon_hits (CS-DIML 선만)"),
    }),
    "G24": ("TEXT 방식 도면(운곡교형) 읽기 — 글자 재료표·글자+원 풍선", {
        "G24-a": ("TEXT 로 그려진 철근 재료표(번 호 머리글 기준 열·왼쪽/오른쪽 표·'\"' 같음 표시)를 복원", "일반화", "text_table_reader.read_tables"),
        "G24-b": ("글자+원 풍선(마크 글자가 든 원 + 밑줄 + 이어진 지시선)에서 철근 도형(LINE·POLY·CIRCLE·ARC)까지 추적", "일반화", "coping_reader.balloon_hits_text"),
        "G24-c": ("표 길이 검산: 형식 번호의 뜻은 도면 세트마다 다름 — 검산이 전부 맞는 형식만 '확인', 틀리면 '정의 다름'으로 멈춤 표기", "일반화", "footing_check.type_verdict"),
        "G24-f": ("형식별 길이 공식을 표에서 역산(같은 형식 모든 행이 맞는 계수 조합; 행 2개 이상 단일해만 확정, 1개는 약함, 둘 이상은 모호 → 멈춤)", "일반화", "shape_from_table.solve"),
        "G24-d": ("기초(푸팅) 철근 형상·배치 생성(주철근 C·B·P·S 계열)", "미지원", "형식 정의(이형 철근 상세)·뷰 읽기 필요, 아직 없음"),
        "G24-e": ("재료표 범위 표기(2.956~1.376 등 변하는 길이 철근)", "미지원", "변화 규칙 읽기 없음 — 멈춤"),
    }),
    "G25": ("쪼개진 DXF 복원·기초 모델 작성", {
        "G25-a": ("선 조각 DXF(원·호가 짧은 선, 글자 MTEXT)를 원·호·글자로 복원한 새 파일 작성", "일반화", "dxf_restore.restore"),
        "G25-b": ("확정 형식(직선 A / A+2B 다리)의 기초 철근을 .3dm(원통+중심선)으로 작성", "일반화", "footing_model.build"),
        "G25-c": ("굽힘 반올림·기둥 철근(C·P 계열)·약함/모호 형식·범위 표기 기초 철근 모델", "미지원", "형식 정의·방향 규칙 필요"),
    }),
    "G26": ("이형 철근 상세 스케치에서 형식 정의 읽기", {
        "G26-a": ("스케치 구간 + 치수선 글자 매칭으로 형식 공식(I·II·III·VIII·XI·XII·XIII·XVI)을 도면에서 구하고 표 길이로 검산", "일반화", "shape_legend.legend"),
        "G26-b": ("호·고리·각도 글자가 든 형식(IV·V·VI·VII·IX·X·XIV·XV·XVII) 정의", "미지원", "호 반지름 r·각도 x1 x2 매칭 필요 — 정의 불완전으로 멈춤"),
    }),
    "G27": ("코핑 주철근 a+b+c(양끝 꺾임) 생성", {
        "G27-a": ("정면도 높이·단면 점 줄(번갈아 놓인 마크 분리)·표 a/b/c·각도 X1 X2 로 양끝 꺾임 철근 생성, 정면도에 안 그려진 쪽 끝은 표에서 유도", "일반화", "coping_c.build"),
        "G27-b": ("호·각도 글자 형식(IV·VII·X)·스터럽·고리·타이 코핑 철근", "미지원", "형식 정의 불완전 / 생성기 없음"),
    }),
    "G28": ("코핑 상부 직선·다리(II·III) 생성 — 반쪽 정면도 축 너머 이어짐", {
        "G28-a": ("정면도 반쪽 선(가운데 축에서 시작, 길이 < 표 A)의 나머지를 축 너머로 이어 만들고 다리·폭을 도면에서 읽음", "일반화", "coping_top.build"),
        "G28-b": ("풍선이 정면도 선을 안 가리키는 마크(평면도 선 41개·경사 높이: C15)", "미지원", "평면도 선 열·윗면 경사 높이 규칙 필요"),
    }),
    "G29": ("코핑 가로 철근(정면도 원 점) 반쪽 거울 연장", {
        "G29-a": ("정면도 원 점 (s,z)을 가운데 축 기준 거울 복사로 연장, 폭 방향은 표 A 가운데 대칭, 아래 다리 B", "일반화", "coping_cross.build"),
        "G29-b": ("피복 우선으로 올려야 하는 아래층 철근의 올림 양(+383) 도출, 점 1개 비대칭", "미지원", "도면에서 규칙 도출 못 함 — 이슈"),
    }),
    "G30": ("코핑 스터럽(2A+2B+2C) 반쪽 거울 연장", {
        "G30-a": ("정면도 수직선 거울 연장·단면 박스 열·표 n/열 배정으로 스터럽 박스 생성", "일반화", "coping_stirrup.build"),
        "G30-b": ("스터럽 높이 h·피복 처리의 정답 모델(z 범위 29/66 차이) 일치", "미지원", "이슈 — 규칙 비교 필요"),
    }),
    "G31": ("띠철근·고리 겹침 J — 도면 우선, 없으면 엑셀(한계상태) 계산값", {
        "G31-a": ("도면 J 칸이 비면 설계 방법·fck·fy 를 도면에서 읽어 anchor_len 로 계산", "일반화", "j_rule.run"),
        "G31-b": ("계산 J 를 모델 링·루프 형상에 반영(B10 링 완료, 코핑 루프·P3 호 연장은 이식 필요)", "미지원", "rhino_ring_lap.py 외 루프·P3 일반화"),
    }),
    "G32": ("교각마다 도면이 달라 철근이 같을 수 없다 — 템플릿 잔존값 점검", {
        "G32-a": ("도면에서 읽지 않고 템플릿 그대로 남은 값을 묶음·필드 단위로 목록화(자동 실행)", "일반화", "template_residue_check.check"),
        "G32-b": ("앱 생성기·검사기의 박힌 마크 이름을 재료표 기반으로 일반화(코핑 루프·가로 철근·스터럽)", "미지원", "engine/rhino/coping_rebar.py·checks/g4_coping_rebar.py"),
    }),
    "G34": ("형상 승계 — 도면에서 못 읽는 마크는 완도방향 P1 형상(표가 같을 때만)", {
        "G34-a": ("기준 재료표 행과 형식·직경·개수·치수·길이가 모두 같은 마크의 형상을 기준 모델에서 승계", "일반화", "shape_inherit_check.compare"),
        "G34-b": ("표가 다른 마크(광주 C1·C2·C3·C9)는 승계 불가 — 도면 값으로 생성", "일반화", "shape_inherit_check.compare (승계 불가 표시)"),
    }),
    "G35": ("최종 모델 증거·날짜 기록", {
        "G35-a": ("파일 이름 완료일 + 모델 문서 속성 + 증거 문서(SHA-256·게이트·코드 해시·기간)", "일반화", "evidence_manifest.main, rhino_stamp_doc.py"),
    }),
    "G36": ("교량별 개별 오류 검토 파일 생성", {
        "G36-a": ("앱 교각의 대조표 xlsx·검토기록·도면내부 오류 md 를 모델·도면·게이트 결과에서 생성", "일반화", "review_files_app_pier.build"),
        "G36-b": ("대호지교 검토 문서를 issues.py 데이터와 전수 대조로 생성", "일반화", "review_files_daehoji.main"),
    }),
    "G37": ("기둥 띠철근 커플러 생성(2026-12-08 ‘무시’ 폐기)", {
        "G37-a": ("링 이음 틈 + 커플러 몸체(흰색, 외경 = 철근 지름 × 1.5), 이음 위치는 링마다 번갈아", "일반화", "pile_column_rebar.add_cpl (현장타설말뚝 기둥)"),
        "G37-b": ("기둥 띠철근 생성기(column_ties.py)에도 링 커플러 생성 — 규격·개수는 커플러 규격 표", "미지원", "column_ties.py: 수정 대기(옛 방침 ‘닫힌 원’)"),
    }),
    "G38": ("코핑 스터럽 ⊔+ㄷ 한 쌍·루프 J 겹침 ㄷ자", {
        "G38-a": ("스터럽 = 바닥 ⊔ + 뚜껑 ㄷ(겹침 c = 표 C), 한 쌍 = 1본", "일반화", "engine/rhino/coping_rebar.py stirrups.form=pair"),
        "G38-b": ("루프 = 가운데 J 겹침 ㄷ자 2조각(J 엑셀 계산)", "일반화", "engine/rhino/coping_rebar.py loops.form=lap"),
        "G38-c": ("스터럽 겹침 c 를 재료표 C 에서 읽어 반영(현재 템플릿 c_sched)", "미지원", "교각마다 C 가 다르면 params 갱신 필요"),
    }),
    "G39": ("굽힘 반지름 = 공통사항 표(직경별) 하나를 모든 코드가 읽음", {
        "G39-a": ("앱 생성기·rebar_pipeline 이 data/bend_radius_kds.json 에서 직경별 최소 중심선 R 을 읽음", "일반화", "engine/rhino/*_rebar.py, coping_general.bend_radius"),
        "G39-b": ("모델 굽힘 반지름·각진 모서리 전수 점검", "일반화", "bend_radius_audit.audit"),
    }),
    "G40": ("피복 — 도면에서 읽고 주철근에 맞춤", {
        "G40-a": ("도면 단면·평면도 옆 피복 치수 읽기 + 주철근 중심 피복 판정 + 걸림 거리", "일반화", "cover_check.run"),
        "G40-b": ("피복 미달 주철근을 자동 보정(4개교 샘플의 후처리 도구를 앱 생성기에 통합)", "미지원", "main_bar_cover_fix.py 일반화 필요"),
    }),
    "G41": ("방침 전부 코드화·여러 교량 적용 — 역할은 재료표+형식 해석표에서 도출", {
        "G41-a": ("마크 번호 없이 역할(main·stirrup·loop·ring·hook)과 걸림 주철근을 도출", "일반화", "rebar_roles.roles, data/shape_roles.json"),
        "G41-b": ("다른 도면 세트의 형식 해석표 추가", "미지원", "새 도면 세트마다 shape_legend 로 확인 후 파일 추가"),
    }),
    "G42": ("처음부터 끝까지 한 번에 순서대로 실행", {
        "G42-a": ("생성→게이트→피복·굽힘 점검→증거·날짜→보고자료 복사→요약을 한 명령으로", "일반화", "tools/run_all.py"),
        "G42-b": ("기초 철근 층 높이를 주철근 피복 100 기준으로 재계산, 게이트 기대값 동기", "일반화", "new_pier_from_drawings 4j"),
    }),
    "G43": ("B9 갈고리철근은 정면도 방향 주철근을 밖에서 감는다", {
        "G43-a": ("위 180° 호 중심 = B1 중심, 아래 90° 호 중심 = B2/B4 중심, 다리는 R 만큼 바깥", "일반화", "footing_rebar.py B9, g3 검사"),
        "G43-b": ("옥성·산외·Ramp-A 기초에서 걸림 위치(위·아래 어느 주철근)", "미지원", "도면 단면에서 B9 와 같은 역할 철근이 있는 교량마다 확인"),
    }),
    "G18": ("도면 오류 처리", {
        "G18-a": ("재료표가 틀림 → 도면대로, 기록, 재질문 안 함", "일반화", "issues.DRAWING_ERRORS"),
        "G18-b": ("피복 위반 → 피복 우선, 재료표 길이 오류로 기록", "일반화", "issues.TABLE_ERRORS"),
    }),
    "L1-L8": ("층·이름·속성·색(샘플 표준)", {
        "L-a": ("층 체계 L1~L5, 속성 10종, 직경별 색", "일반화", "data/layer_standard.json, rhino/11·12·13"),
    }),
}


def detect(pier_tab, pier_var, method, zones):
    """한 교각의 재료표·변화치수표로 해당하는 경우와 미지원 사유를 판정. 반환: (경우ID 목록, 미지원 목록)."""
    hit, bad = [], []
    # 마크·형식·직경
    for m, v in pier_tab.items():
        if m not in SUPPORTED_MARKS:
            bad.append("새 마크 %s (형식 %s, %s)" % (m, v["shape"], v["dia"]))
        elif (v["shape"], v["dia"]) != SUPPORTED_MARKS[m]:
            bad.append("마크 %s 형식·직경 변경 %s %s (코드 %s)" % (m, v["shape"], v["dia"], SUPPORTED_MARKS[m]))
        if v["shape"] not in KNOWN_SHAPES:
            bad.append("알 수 없는 형식 %s" % v["shape"])
    for m in SUPPORTED_MARKS:
        if m not in pier_tab:
            bad.append("재료표에 마크 %s 없음(철근 종류가 다름)" % m)
    hit += ["R1-a", "R2-b", "R3-a", "R4-a", "R6-a", "R6-d", "R7-a"]
    # 구간
    nz = sum(1 for k in ("H1", "H2", "H3", "H4") if pier_var.get(k, 0) > 0)
    hit.append("R5-a" if nz == 4 else "R5-b")
    if nz < 2:
        bad.append("띠철근 구간이 %d개뿐" % nz)
    s = sum(pier_var.get(k, 0) for k in ("H1", "H2", "H3", "H4"))
    if abs(s - (pier_var["H5"] + pier_var["H7"] - pier_var["H6"])) > 0.002:
        bad.append("구간합 %.3f ≠ H5+H7−H6 %.3f" % (s, pier_var["H5"] + pier_var["H7"] - pier_var["H6"]))
    # P1/P2 길이
    if "P1" in pier_tab and "P2" in pier_tab:
        d = pier_tab["P1"]["L"] - pier_tab["P2"]["L"]
        if abs(d - 400) < 1:
            hit.append("R6-b")
        else:
            bad.append("P1−P2 길이 차 %.0f (코드는 400 만 지원)" % d)
    # 설계 방법
    if method == "한계상태설계법":
        hit.append("L6-a")
    elif method == "강도설계법":
        hit.append("L6-b")
    else:
        bad.append("설계 방법 '%s' (이음장 정책 없음)" % method)
    # fck 구간
    if all(k in zones for k in ("top_joint", "fck_h6", "fck_h7", "plug", "fck_plug")):
        hit.append("L7-a")
    else:
        bad.append("구조도 fck 구간 구성이 다름")
    return hit, bad


def status_of(case_id):
    for rid, (_, cases) in RULES.items():
        if case_id in cases:
            return cases[case_id][1]
    return "?"


def main():
    import verify_tables as V
    import drawing_reader as D
    fl = [D.find_dxf(V.BASE, k) for k in ("교각도(19)", "교각도(20)", "교각도(21)")]
    tabs = D.read_material_tables(fl)
    var = D.read_variation_table(fl[0])
    method = D.read_design_method(D.find_dxf(V.BASE, "교각도(18)"))
    zones = D.read_concrete_zones(D.find_dxf(V.BASE, "교각도(01)"))
    rc = 0
    print("설계 방법: %s" % method)
    for p in sorted(tabs, key=lambda s: int(s[1:])):
        hit, bad = detect(tabs[p], var[p], method, zones)
        print("%-4s 경우 %s" % (p, ",".join(hit)))
        for b in bad:
            print("     미지원:", b)
            rc = 2
    gen = sum(1 for r in RULES.values() for c in r[1].values() if c[1] == "일반화")
    spec = sum(1 for r in RULES.values() for c in r[1].values() if c[1] == "대호지 전용")
    uns = sum(1 for r in RULES.values() for c in r[1].values() if c[1] == "미지원")
    print("경우 %d개: 일반화 %d / 대호지 전용 %d / 미지원 %d" % (gen + spec + uns, gen, spec, uns))
    if "--md" in sys.argv:
        write_md()
    return rc


def write_md():
    path = os.path.join(HERE, "..", "RULE_CASES.md")
    L = ["# 규칙별 경우의 수 (자동 생성: python/rule_cases.py --md)", "",
         "어떤 교각 도면이 들어와도 ① 해당 경우를 도면에서 판정 → ② 지원하는 경우면 규칙대로 → ③ 지원하지 않으면 멈추고 이슈로 올려 사용자에게 묻는다(RULES G19).", "",
         "지원 상태: **일반화** = 도면에서 읽어 어떤 교각이든 만듦 / **대호지 전용** = 도면 좌표·개수가 코드에 박혀 새 도면은 일반화 작업 필요 / **미지원** = 코드 없음(만나면 멈춤).", ""]
    for rid, (name, cases) in RULES.items():
        L.append("## %s — %s" % (rid, name))
        L.append("| 경우 | 설명 | 지원 | 코드 위치 |")
        L.append("|---|---|---|---|")
        for cid, (d, st, loc) in cases.items():
            L.append("| %s | %s | %s | %s |" % (cid, d, st, loc))
        L.append("")
    open(path, "w", encoding="utf-8").write("\n".join(L))
    print("->", os.path.abspath(path))


if __name__ == "__main__":
    sys.exit(main())
