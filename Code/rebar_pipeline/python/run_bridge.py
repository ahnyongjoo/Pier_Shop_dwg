# -*- coding: utf-8 -*-
"""도면(dwg) 폴더 -> 철근 모델 + 도면-모델 점검 + 좌표 배치까지 한 번에 (클로드 없이). 2026-11-11 곡천교 작업 과정을 단계로 코드화.
교량·교각 값은 코드에 없다. 도면 역할은 글자로 판별(받침 좌표표 = '교량받침 좌표', 교각도 = 재료표 철근 마크).
사용: python run_bridge.py <프로젝트 폴더> [--stages 1,2,3...] [--rhino] [--sheets <교각 시트 dxf 폴더>(마크 속성이 든 EG-BIM 저장본)]
  프로젝트 폴더 구조: 00 원도면_dwg / 01 변환_dxf / 02 모델 / 점검  (없으면 만든다)
단계: 1 변환(dwg->dxf)  2 글자 복원  3 도면 역할 판별  4 교각 시트 분리  5 시트별 철근 중심선(run_pier_sheet)
      6 파이프(Rhino, --rhino)  7 점검(굽힘·길이·간섭)  8 받침 좌표 읽기·배치  9 합치기  10 보고(json)
이미 결과가 있으면 건너뛴다(--force 로 다시)."""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

H = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
import settings as ST  # noqa: E402
RHINO = ST.pipeline().get("rhino_exe", r"C:\Program Files\Rhino 8\System\Rhino.exe")
sys.stdout.reconfigure(encoding="utf-8")


def sh(*a, env=None):
    r = subprocess.run([PY, os.path.join(H, a[0])] + [str(x) for x in a[1:]], capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8", **(env or {})))
    print("  ", a[0], "->", r.returncode, (r.stdout + r.stderr).strip().splitlines()[-1][:160] if (r.stdout + r.stderr).strip() else "", flush=True)
    return r


def texts_of(path):
    import ezdxf
    d = ezdxf.readfile(path)
    return [(e.dxf.text if e.dxftype() == "TEXT" else e.text) for e in d.modelspace() if e.dxftype() in ("TEXT", "MTEXT")]


def classify_old(path):
    t = " ".join(texts_of(path))
    if "교량받침 좌표" in t and re.search(r"\(전\)", t):
        return "bearing"
    if re.search(r"교량받침 ELEVATION 산출근거", t):
        return "elevation_basis"
    if re.search(r"재\s*료\s*표|MATERIAL", t) or len(re.findall(r"C\d{1,2}", t)) > 20:
        return "pier"
    return "other"


def classify(path):
    """도면 역할을 도면 안 내용(표제란 속성·뷰 제목·마크 풍선·재료표 열)으로 판별한다(drawing_set.py, 파일 이름은 보지 않음).
    pier = 구조 뷰와 재료표가 한 도면에 같이 있음(곡천교 형식), pier_structure = 구조·배근 도면(재료표 없음), pier_table = 재료표 도면,
    coords = 말뚝 좌표표, bearing / elevation_basis. 새 규칙이 정하지 못한 도면(detail)은 예전 규칙 결과를 그대로 쓴다(기존 도면 세트 결과 유지)."""
    try:
        import drawing_set as DS
        r = DS.role_of(DS.read_one(path))
    except Exception:
        return classify_old(path)
    old = classify_old(path)
    if r in ("bearing", "elevation_basis"):
        return r
    if r == "sheet":
        return "pier"
    if r == "structure":
        return "pier_structure"
    if r == "table":
        return "pier_table"
    if r == "coords":
        return "coords"
    return old


def main(proj, stages, force, rhino, sheet_dir=None):
    D0, D1, D2, DQ = [os.path.join(proj, x) for x in ("00 원도면_dwg", "01 변환_dxf", "02 모델", "점검")]
    for d in (D1, D2, DQ, os.path.join(D1, "복원세트"), os.path.join(D1, "교각별")):
        os.makedirs(d, exist_ok=True)
    # 덮어쓰기 전 날짜별 이력(사용자 2026-11-18): 모델·시트를 다시 만들기 전에 지금 것을 프로젝트 폴더 안 '이력/날짜_시각_작업전'에 남긴다. 같은 폴더 안에서만 작업한다.
    if force and any(s_ in stages for s_ in (4, 5, 7, 8, 10)) and (os.path.isdir(D2) and os.listdir(D2)):
        try:
            hd_ = os.path.join(proj, "이력", time.strftime("%Y%m%d_%H%M%S") + "_작업전")
            os.makedirs(hd_, exist_ok=True)
            shutil.copytree(D2, os.path.join(hd_, "02 모델"), ignore=shutil.ignore_patterns("viewer", "이미지캐시"))
            if os.path.isdir(os.path.join(D1, "교각별")):
                shutil.copytree(os.path.join(D1, "교각별"), os.path.join(hd_, "01 교각별"))
            if os.path.isdir(DQ):                                    # 점검 결과도 날짜별로 쌓아 비교(check_history.py, 사용자 2026-11-18)
                shutil.copytree(DQ, os.path.join(hd_, "점검"))
            print("   이력 저장:", hd_)
        except Exception as ex_:
            print("   이력 저장 실패(계속):", ex_)
    roles = {}
    rp = os.path.join(D1, "도면역할.json")
    if 1 in stages:
        print("[1] dwg -> dxf")
        sh("dwg_to_dxf_all.py", D0, *(["--force"] if force else []))
    if 2 in stages:
        print("[2] 글자 복원")
        for f in glob.glob(os.path.join(D0, "*.dxf")):
            out = os.path.join(D1, "복원세트", os.path.basename(f)[:-4] + "_복원.dxf")
            if force or not os.path.exists(out):
                sh("dxf_restore.py", f, out)
    if 3 in stages:
        print("[3] 도면 역할 판별(글자 기준)")
        for f in glob.glob(os.path.join(D1, "복원세트", "*_복원.dxf")):
            roles[f] = classify(f)
            print("  ", os.path.basename(f), "=", roles[f])
        json.dump(roles, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        try:                                                      # 도면 내용(표제란 묶음·마크)으로 구조도 ↔ 재료표 짝짓기 + 도면-도면 검토 1단계
            import drawing_set as DS
            infos_, pairs_ = DS.analyze(os.path.join(D1, "복원세트"))
            rv_ = DS.review(infos_, pairs_)
            us_ = DS.usage(infos_)
            json.dump(dict(infos=infos_, review=rv_, usage=us_), open(os.path.join(D1, "도면세트.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            print("   [도면 파악 현황]")
            for u_ in us_:
                nm_ = (u_["sheet_no"] + " " + u_["group"]).strip() or u_["file"][:30]
                print("   - %s: %s%s" % (nm_[:34], "읽음 — " + " / ".join(u_["read"]) if u_["read"] else "", ("  ⚠ " + " / ".join(u_["unread"])) if u_["unread"] else ""))
            for q_ in rv_["pairs"]:
                print("   짝: %s ↔ %s | 묶음 %s | 마크 구조도 %d·재료표 %d | 구조도에만 %s · 재료표에만 %s" % (q_["structure"][:30], q_["table"][:30], q_["group"], q_["structure_marks"], q_["table_marks"], q_["only_in_structure"][:6], q_["only_in_table"][:6]))
        except Exception as ex_:
            print("   도면 짝짓기 실패:", ex_)
    roles = json.load(open(rp, encoding="utf-8")) if os.path.exists(rp) else roles
    split_set = any(r in ("pier_structure", "pier_table") for r in roles.values())
    pier_dxf = [] if split_set else [f for f, r in roles.items() if r == "pier"]
    bearing = [f for f, r in roles.items() if r == "bearing"]
    if bearing and any(r_ == "coords" for r_ in roles.values()):
        print("   말뚝좌표 표가 있는 일반도가 있어 교각 위치는 말뚝좌표로 정함 — 교량받침 배치도(받침 좌표)는 이번에는 쓰지 않음")
        bearing = []
        for f_ in glob.glob(os.path.join(D2, "*", "받침좌표.json")):                  # 이전 실행에서 남은 받침 좌표 파일이 말뚝좌표와 섞이지 않게 지운다
            try:
                os.remove(f_)
            except OSError:
                pass
    sheets = sorted(glob.glob(os.path.join(sheet_dir or os.path.join(D1, "교각별"), "*_표*.dxf")))
    if 4 in stages and split_set:
        # 구조도·재료표가 따로 있는 세트: 같은 부재·교각 묶음(표제란 내용)으로 짝지은 도면을 한 시트로 합쳐 기존 읽기 단계에 넘긴다 — 막히는 곳이 있으면 그 이유가 로그에 그대로 남는다
        print("[4] 구조도·재료표 합치기(같은 부재·교각 묶음)")
        import re as _re
        import drawing_merge as DM_
        import drawing_set as DS_
        rest_ = os.path.join(D1, "복원세트")
        for old_t_ in glob.glob(os.path.join(rest_, "__표만_*.dxf")):          # 지난번 실행이 남긴 재료표 전용 사본은 지운다(도면으로 다시 세어져 이중으로 합쳐짐, 2026-11-18)
            os.remove(old_t_)
        infos_, pairs_ = DS_.analyze(rest_)
        os.makedirs(os.path.join(D1, "교각별"), exist_ok=True)
        for old_ in glob.glob(os.path.join(D1, "교각별", "*_표*.dxf")):
            os.remove(old_)
        # 같은 묶음(같은 부재·교각)에 짝이 둘 이상이면(구조도가 여러 장이고 재료표가 따로 있는 도면 세트, 예: 운곡교) 그 묶음의 모든 도면을 한 시트로 합친다 —
        # 한 시트에 구조도 전체와 재료표가 함께 있어야 정면도·재료표를 모두 읽는다(2026-11-17)
        bundles_ = {}
        for sf_, tf_, g_ in pairs_:
            b_ = bundles_.setdefault(g_, [])
            for f_ in (sf_, tf_):
                if f_ not in b_:
                    b_.append(f_)
        # 재료표 전용 도면(pier_table)은 구조 윤곽·철근선까지 통째로 합치면 구조도 읽기가 그 사본을 집어 높이가 틀어진다(예: 운곡교 교각도(3)에 정면도 사본이 있음) →
        # 표·범례·풍선만 남긴 사본으로 합친다(표 층 TABL, 모양 범례 CSBSHPE, 풍선 CSBNUM, 글자).
        def _table_only(f_):
            import ezdxf as _ez
            path_ = os.path.join(rest_, f_)
            if roles.get(path_) != "pier_table" and roles.get(os.path.abspath(path_)) != "pier_table":
                return f_
            d_ = _ez.readfile(path_)
            m_ = d_.modelspace()
            # 표만 있는 도면(구조 윤곽·철근 선이 거의 없음, 예: 대호지교 교각도(13))은 그대로 쓴다 — 지시선·글자까지 잘라내면 단면 위치 읽기가 깨진다(2026-11-18).
            # 구조도 사본이 섞인 재료표 도면(예: 운곡교 교각도(3))만 표·범례·풍선만 남긴다.
            if sum(1 for e_ in m_ if e_.dxftype() == "LINE" and e_.dxf.layer in ("CS-CONC-MAJR", "CS-RBAR-MAJR")) < 20:
                return f_
            drop = [e_ for e_ in m_ if not (("TABL" in e_.dxf.layer.upper()) or (e_.dxftype() == "INSERT" and e_.dxf.name.startswith(("CSBSHPE", "CSBNUM", "CXBLKA"))))]
            for e_ in drop:
                m_.delete_entity(e_)
            out_ = os.path.join(rest_, "__표만_" + f_)
            d_.saveas(out_)
            return "__표만_" + f_
        files_all_ = {f_: _table_only(f_) for g_, fl_ in bundles_.items() for f_ in fl_}
        bundles_ = {g_: [files_all_[f_] for f_ in fl_] for g_, fl_ in bundles_.items()}
        for k_, (g_, files_) in enumerate(bundles_.items(), 1):
            nm_ = _re.sub(r"[\/:*?\"<>|\s]", "", g_) or ("묶음%d" % k_)
            dst_ = os.path.join(D1, "교각별", "%s_표%d.dxf" % (nm_, k_))
            if len(files_) <= 2:
                n_ = DM_.merge(os.path.join(rest_, files_[0]), os.path.join(rest_, files_[-1]), dst_)
            else:
                tmp_ = dst_ + ".tmp.dxf"
                n_ = DM_.merge(os.path.join(rest_, files_[0]), os.path.join(rest_, files_[1]), dst_)
                for f_ in files_[2:]:
                    shutil.copy(dst_, tmp_)
                    n_ = DM_.merge(tmp_, os.path.join(rest_, f_), dst_)
                if os.path.exists(tmp_):
                    os.remove(tmp_)
            print("   %s ← %s (%d개 객체)" % (os.path.basename(dst_), " + ".join(f_[:20] for f_ in files_), n_))
        sheets = sorted(glob.glob(os.path.join(D1, "교각별", "*_표*.dxf")))
    if 4 in stages and pier_dxf:
        print("[4] 교각 시트 분리(표 위치·밀도 틈)  ※ 마크 풍선 속성이 필요하면 EG-BIM 저장본(교각별)을 이 폴더에 둔다")
        sh("sheet_split.py", pier_dxf[0], os.path.join(D1, "교각별"))
        sheets = sorted(glob.glob(os.path.join(D1, "교각별", "*_표*.dxf")))
        if not sheets:                                           # 표가 하나뿐인 도면(교각 1개 시트)은 분리하지 않고 그대로 1번 시트로 쓴다
            stem = os.path.splitext(os.path.basename(pier_dxf[0]))[0].replace("_복원", "")
            dst = os.path.join(D1, "교각별", stem + "_표1.dxf")
            shutil.copy(pier_dxf[0], dst)
            sheets = [dst]
            print("   교각 시트 1개 — 분리 없이 사용:", os.path.basename(dst))
    def expand_piers(sheet_path):
        """시트 이름 안의 교각 묶음('P1~P3,P5~P8' · 'P10~P12' · 'P4, P9')을 교각 이름 목록으로 푼다. 이름 밖이면 빈 목록."""
        nm_ = os.path.basename(sheet_path)
        grp_ = re.search(r"\(([^()]*P\d+[^()]*)\)", nm_)
        if not grp_:
            return []
        txt_ = grp_.group(1)
        nums_ = set()
        for a_, b_ in re.findall(r"P(\d+)\s*~\s*P?(\d+)", txt_):
            nums_ |= set(range(int(a_), int(b_) + 1))
        rest_ = re.sub(r"P(\d+)\s*~\s*P?(\d+)", " ", txt_)
        nums_ |= {int(x_) for x_ in re.findall(r"P(\d+)", rest_)}
        return ["P%d" % n_ for n_ in sorted(nums_)]

    def pier_jobs():
        """[(출력 폴더, 시트, 교각 이름 또는 None)] — 분리 세트는 시트 안의 교각마다 하나씩(첫 교각은 교각_표N, 나머지는 교각_표N_P#)."""
        jobs_ = []
        for k_, s_ in enumerate(sheets, 1):
            names_ = expand_piers(s_) if split_set else []
            if not names_:
                jobs_.append((os.path.join(D2, "교각_표%d" % k_), s_, None))
                continue
            for j_, n_ in enumerate(names_):
                jobs_.append((os.path.join(D2, "교각_표%d" % k_ if j_ == 0 else "교각_표%d_%s" % (k_, n_)), s_, n_))
        return jobs_

    def sheet_roles(k, s):
        """형식 번호는 시트마다 뜻이 다르다 → CANON=1 로 재료표 형식을 범례 블록 모양 기준의 표준 형식(곡천교 번호 체계)으로 바꿔 읽고(shape_canon),
        역할 해석표는 프로젝트 표준(없으면 기본)을 그대로 쓴다. 기준 범례와 같은 시트(곡천교)는 번호를 바꾸지 않는다."""
        return ST.data_file(ST.project(proj).get("shape_roles") or ST.pipeline().get("default_shape_roles"))
    if 5 in stages:
        print("[5] 시트별 철근 중심선(교각마다 하나씩)")
        status_ = {}
        for out, s, nm_ in pier_jobs():
            k = int(re.search(r"표(\d+)", os.path.basename(out)).group(1))
            if force or not os.path.exists(os.path.join(out, "전체중심선.3dm")):
                e5 = {"SHAPE_ROLES": sheet_roles(k, s), "CANON": "1"}
                if split_set:                                     # 형상은 일반도(구조 뷰 + 변화치수 표)에서, 교각은 시트 묶음 안의 교각마다
                    e5["DRAWING_DIR"] = os.path.join(D1, "복원세트")
                    gen_ = [f_ for f_, r_ in roles.items() if r_ == "coords"]
                    mm_ = re.search(r"P\d+", os.path.basename(s))
                    mp_ = nm_ or (mm_.group(0) if mm_ else None)
                    if gen_:
                        sd_ = gen_[0]
                        if mp_ and len(gen_) > 1:                        # 일반도가 교각 묶음마다 따로 있으면, 이 교각의 말뚝좌표·변화치수 표가 든 일반도를 쓴다
                            import pile_coords_read as _PCR
                            for f_ in gen_:
                                try:
                                    if mp_ in _PCR.read(f_):
                                        sd_ = f_
                                        break
                                except Exception:
                                    pass
                        e5["STRUCT_DXF"] = sd_
                    else:
                        # 말뚝좌표 일반도가 따로 없는 도면 세트(예: 운곡교): 먼저 일반도(구조체) 역할 도면 — '정면도' 뷰 제목이 있는 구조 도면 — 하나에서 구조체 형상을 읽고,
                        # 배근·재료표는 합친 시트에서 읽는다(사용자 2026-11-17: 일반도로 구조체를 먼저 보고, 그다음 재료표·구조도로 철근을 배근). 합치면 다른 도면 사본이 섞여 높이가 어긋난다.
                        import ezdxf as _ez2
                        best_ = None
                        for f_, r_ in roles.items():
                            if r_ not in ("pier", "pier_structure"):
                                continue
                            try:
                                m2_ = _ez2.readfile(f_).modelspace()
                                if any(e2_.dxftype() == "TEXT" and e2_.dxf.layer.startswith("CZ-TEX1") and e2_.dxf.text.strip() == "정면도" for e2_ in m2_):
                                    n2_ = sum(1 for e2_ in m2_ if e2_.dxftype() == "LINE" and e2_.dxf.layer == "CS-CONC-MAJR")
                                    if best_ is None or n2_ > best_[0]:
                                        best_ = (n2_, f_)
                            except Exception:
                                pass
                        if best_:
                            e5["STRUCT_DXF"] = best_[1]
                            # 정면도가 있는 일반도에 기초 평면도 같은 뷰가 없으면, 같은 묶음의 다른 구조 도면을 가로로만 옮겨 붙인 구조 전용 사본(재료표 도면은 뺌)으로 읽는다
                            try:
                                import drawing_merge as _DM2
                                others_ = [f_ for f_, r_ in roles.items() if r_ in ("pier", "pier_structure") and f_ != best_[1]]
                                if others_:
                                    sdst_ = os.path.join(D1, "교각별", "__구조전용_표%d.dxf" % k)
                                    shutil.copy(best_[1], sdst_)
                                    for f_ in others_:
                                        _DM2.merge(sdst_, f_, sdst_)
                                    e5["STRUCT_DXF"] = sdst_
                                    # 배근을 읽는 시트도 같은 좌표계여야 한다(구조 읽기 좌표와 철근 읽기 좌표가 어긋나 기초가 멀리 생김, 사용자 2026-11-17):
                                    # 구조 전용 사본 + 재료표 전용 사본들을 합쳐 읽기용 시트로 쓴다
                                    tabs_ = sorted(glob.glob(os.path.join(D1, "복원세트", "__표만_*.dxf")))
                                    if tabs_:
                                        s2_ = os.path.join(D1, "교각별", "__배근시트_표%d.dxf" % k)
                                        shutil.copy(sdst_, s2_)
                                        for f_ in tabs_:
                                            _DM2.merge(s2_, f_, s2_)
                                        s = s2_
                            except Exception as ex2_:
                                print("   구조 전용 사본 만들기 실패:", ex2_)
                    if mp_:
                        e5["PIER_NAME"] = mp_
                if bearing:
                    e5["BEARING_SRC"] = bearing[0]
                r5 = sh("run_pier_sheet.py", s, out, "P%d" % k if not nm_ else nm_, env=e5)
                status_[nm_ or os.path.basename(out)] = "만듦" if r5.returncode == 0 else "만들지 못함"
        if status_:
            try:
                json.dump(status_, open(os.path.join(D2, "교각_생성_상태.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                print("   교각별 결과:", status_)
            except Exception:
                pass
    if 6 in stages and rhino:
        print("[6] 파이프(Rhino) — Rhino 를 모두 끄고 한 교각씩")
        subprocess.run("taskkill /F /IM Rhino.exe", shell=True, capture_output=True)
        sp = os.path.join(proj, "점검", "_rhino")
        os.makedirs(sp, exist_ok=True)
        script = os.path.join(sp, "rebar_pipes.py")
        open(script, "w", encoding="utf-8").write(open(os.path.join(H, "..", "rhino", "rebar_pipes.py"), encoding="utf-8").read())
        for k in range(1, len(sheets) + 1):
            src = os.path.join(D2, "교각_표%d" % k, "전체중심선.3dm")
            dst = os.path.join(D2, "교각_표%d" % k, "전체파이프.3dm")
            if os.path.exists(dst) and not force or not os.path.exists(src):
                continue
            cfg = os.path.join(sp, "cfg%d.json" % k)
            json.dump({"in": os.path.normpath(src), "out": os.path.normpath(dst)}, open(cfg, "w", encoding="utf-8"), ensure_ascii=False)  # 슬래시 경로는 Rhino -_Open 이 못 열어 멈춤(2026-11-11)
            log = dst + ".pipes_log.txt"
            if os.path.exists(log):
                os.remove(log)
            subprocess.Popen('"%s" /nosplash /runscript="-_RunPythonScript ""%s"""' % (RHINO, script), env=dict(os.environ, REBAR_PIPES_CFG=cfg))
            for _ in range(240):
                time.sleep(5)
                if os.path.exists(log) and "ok pipes=" in open(log, encoding="utf-8", errors="ignore").read():
                    break
            time.sleep(5)
            subprocess.run("taskkill /F /IM Rhino.exe", shell=True, capture_output=True)
            print("   표%d" % k, open(log, encoding="utf-8", errors="ignore").read().strip().splitlines()[-1][:120] if os.path.exists(log) else "로그 없음")
    if 7 in stages:
        print("[7] 점검: 굽힘 반지름 · 표 길이 대조 · 간섭")
        for out7, s, nm7 in pier_jobs():
            k = int(re.search(r"표(\d+)", os.path.basename(out7)).group(1))
            m3 = os.path.join(out7, "전체중심선.3dm")
            if not os.path.exists(m3):
                continue
            q = os.path.join(DQ, "표%d" % k if not nm7 or out7.endswith("교각_표%d" % k) else "표%d_%s" % (k, nm7))
            os.makedirs(q, exist_ok=True)
            env = dict(SHAPE_ROLES=sheet_roles(k, s), CANON="1")
            sh("bend_radius_audit.py", m3, "--json", os.path.join(q, "굽힘반지름.json"), env=env)
            sh("length_audit.py", m3, s, "--json", os.path.join(q, "길이대조.json"), env=env)
            sh("interference_check.py", m3, "--json", os.path.join(q, "간섭.json"), env=env)
    placed = []
    pile_placed_ = bool(glob.glob(os.path.join(D2, "*", "말뚝좌표.json")))
    if 8 in stages and bearing and pile_placed_:
        print("[8] 말뚝좌표 표로 이미 배치할 수 있어 받침 좌표 배치는 건너뜀")
    if 8 in stages and bearing and not pile_placed_:
        print("[8] 받침 좌표 읽기(교각 시트 EL 로 짝) -> 좌표 배치(현장 원점은 첫 교각 기준)")
        e0n0 = []
        for k, s in enumerate(sheets, 1):
            od = os.path.join(D2, "교각_표%d" % k)
            m3 = os.path.join(od, "전체파이프.3dm")
            m3 = m3 if os.path.exists(m3) else os.path.join(od, "전체중심선.3dm")
            if not os.path.exists(m3):
                continue
            bj = os.path.join(od, "받침좌표.json")
            sh("bearing_coords_read.py", bearing[0], s, bj)
            dst = os.path.join(od, "좌표배치.3dm")
            extra = ["--e0", e0n0[0], "--n0", e0n0[1]] if e0n0 else []
            sh("place_pier_world.py", bj, m3, dst, *extra)
            if not e0n0:
                m = __import__("rhino3dm").File3dm.Read(dst)
                e0n0 = [m.Strings["현장원점_E0_m(Y좌표)"], m.Strings["현장원점_N0_m(X좌표)"]]
            j = json.load(open(bj, encoding="utf-8"))
            placed.append(("%s%s" % ("방향%d_" % (j["block_index"] + 1), j["pier"]), dst, od))
    if 9 in stages and placed:
        print("[9] 합치기")
        sh("combine_piers.py", os.path.join(D2, "전체_좌표배치.3dm"), *["%s=%s" % (p[0], p[1]) for p in placed])
        print("[9b] OBJ(라이노 없이 튜브 메쉬) — 웹 뷰어·라이노 가져오기용")
        import rebar_tubes as RT
        e0, n0 = float(e0n0[0]), float(e0n0[1])
        blocks = [RT.pier_block(p[2], p[0], sides=int(os.environ.get("OBJ_SIDES", "8")), e0=e0, n0=n0) for p in placed]
        print("  ", RT.write_obj(blocks, os.path.join(D2, "obj"), "전체_좌표배치"))
        os.makedirs(os.path.join(D2, "viewer"), exist_ok=True)
        RT.ARC_N = 12
        blocks = [RT.pier_block(p[2], p[0], sides=6, e0=e0, n0=n0) for p in placed]
        print("   웹 뷰어 데이터", RT.write_viewer_json(blocks, os.path.join(D2, "viewer", "model.json")))
    if 10 in stages:                                           # 최종본 모델 자동 저장: 02 모델/최종본/날짜_시각_전체.3dm (덮어쓰지 않고 날짜별, 사용자 2026-11-18)
        try:
            sh("make_final_model.py", D2)
        except Exception as ex_:
            print("   최종본 저장 실패(계속):", ex_)
    if 10 in stages:
        print("[10] 보고")
        rep = {}
        for q in sorted(glob.glob(os.path.join(DQ, "표*"))):
            for f in glob.glob(os.path.join(q, "*.json")):
                try:
                    rep.setdefault(os.path.basename(q), {})[os.path.basename(f)] = json.load(open(f, encoding="utf-8"))
                except Exception:
                    pass
        json.dump(rep, open(os.path.join(DQ, "보고.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("   점검/보고.json")


if __name__ == "__main__":
    a = sys.argv[1:]
    st = set(int(x) for x in a[a.index("--stages") + 1].split(",")) if "--stages" in a else set(range(1, 11))
    main(a[0], st, "--force" in a, "--rhino" in a, a[a.index("--sheets") + 1] if "--sheets" in a else None)
