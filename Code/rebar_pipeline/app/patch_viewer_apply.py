# -*- coding: utf-8 -*-
"""viewer.html: 엑셀 올리기 탭에 '반영 방식' 열과 '결정 반영하여 다시 만들기' 버튼."""
import os
import shutil

p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "viewer.html")  # 저장소의 web/viewer.html
shutil.copy(p, p + ".bak_20261112i")
s = open(p, encoding="utf-8").read()

# 표에 '반영 방식' 열
s = s.replace("<table><tr><th>번호</th><th>항목</th><th>사용자 결정</th></tr>", "<table><tr><th>번호</th><th>항목</th><th>사용자 결정</th><th>반영 방식</th></tr>", 1)
s = s.replace("'<span class=\"badge no\">미결정</span>')+'</td></tr>').join('')+'</table>'});",
              "'<span class=\"badge no\">미결정</span>')+'</td><td>'+how(r.decision)+'</td></tr>').join('')+'</table>'});", 1)
s = s.replace("function renderDecisions(kind,res){", """function how(d){d=(d||'').trim();if(!d)return '-';if(/^ok/i.test(d))return '확인(현재 유지)';if(d.includes('만들지 않음')||d.includes('제외'))return '자동 반영: 모델에서 뺌';return '<span style="color:#a15c00">수정 지시 대기(규칙으로 옮겨야 적용)</span>'}
function renderDecisions(kind,res){""", 1)
# 안내 문구 + 버튼
s = s.replace("받은 결정은 프로젝트의 05 결정필요/결정 폴더에 저장되었습니다. 모델 반영은 결정 내용을 규칙(데이터)으로 옮긴 뒤 다시 실행하면 적용됩니다.</p>';",
              "받은 결정은 프로젝트의 05 결정필요/결정 폴더에 저장되었습니다. <b>OK</b> 는 확인만, <b>만들지 않음/제외</b> 는 자동 반영, 그 밖의 글은 수정 지시로 저장됩니다.</p><p><button id=\"ap_'+kind+'\" style=\"background:var(--acc);font-weight:700\">결정 반영하여 다시 만들기</button> <span id=\"apm_'+kind+'\" style=\"color:var(--mute)\"></span></p>';", 1)
s = s.replace("  box.innerHTML=h;\n}", "  box.innerHTML=h;\n  const ab=document.getElementById('ap_'+kind);if(ab)ab.onclick=()=>applyAndRun(kind);\n}", 1)
js = r"""
function applyAndRun(kind){
  const m=document.getElementById('apm_'+kind);m.textContent='결정을 규칙으로 바꾸는 중…';
  fetch('/api/decisions/apply',{method:'POST'}).then(r=>r.json()).then(d=>{
    const c=d.counts||{};m.textContent='규칙 저장 — 제외 마크 '+(d.overrides.exclude_marks.length?d.overrides.exclude_marks.join(', '):'없음')+' · 확인 '+(c['확인(현재 유지)']||0)+' · 수정 지시 대기 '+(c['수정 지시 대기']||0)+' — 모델을 다시 만듭니다';
    return fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({standard:(document.getElementById('std')||{}).value||'shape_roles_곡천교형.json'})});
  }).then(r=>{if(!r.ok)throw new Error(r.status);showTab('up');pollRun()}).catch(e=>m.textContent='실패('+e.message+(e.message==='409'?' — 이미 분석 중':'')+')');
}
"""
idx = s.rindex("resize();\nfetch(")
s = s[:idx] + js + "\n" + s[idx:]
open(p, "w", encoding="utf-8").write(s)
print("patched apply")
