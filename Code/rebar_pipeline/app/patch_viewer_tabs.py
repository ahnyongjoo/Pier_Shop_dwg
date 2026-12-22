# -*- coding: utf-8 -*-
"""viewer.html: 연한 초록 테마 + 탭(모델 보기 / 도면-도면 엑셀 올리기 / 도면-모델 엑셀 올리기) + 간섭 list 내려받기 버튼."""
import re
import os
import shutil

p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "viewer.html")  # 저장소의 web/viewer.html
shutil.copy(p, p + ".bak_20261112g")
s = open(p, encoding="utf-8").read()

# 1) 색상: 연한 초록 한 가지 테마
a = s.index(":root{")
b = s.index("*{box-sizing")
s = s[:a] + ":root{--bg:#f1f8f2;--panel:#ffffff;--ink:#1e3a2a;--mute:#5f7d6b;--acc:#a8dcb5;--accink:#1e3a2a;--line:#cfe5d4}\n" + s[b:]
s = s.replace("color:#14181f", "color:var(--accink)")
s = s.replace("button{background:var(--line);", "button{background:#e3f2e6;border:1px solid var(--line);")
s = s.replace("html,body{margin:0;height:100%;", "html,body{margin:0;height:100%;display:flex;flex-direction:column;")
s = s.replace("#app{display:grid;grid-template-columns:300px 1fr 280px;height:100%}", "#app{display:grid;grid-template-columns:300px 1fr 280px;flex:1;min-height:0}")
css = """
#tabs{display:flex;gap:4px;padding:8px 10px 0;background:#dff1e3;border-bottom:1px solid var(--line)}
.tab{padding:8px 16px;border-radius:8px 8px 0 0;border:1px solid var(--line);border-bottom:none;background:#eaf6ed;color:var(--mute);cursor:pointer;font:inherit}
.tab.on{background:#ffffff;color:var(--ink);font-weight:700}
.page{flex:1;overflow:auto;padding:20px 28px;display:none;background:var(--bg)}.page.show{display:block}
.page h2{margin:.2em 0 .4em;color:#2f6b45}.page table{border-collapse:collapse;margin-top:12px;background:#fff}.page th,.page td{border:1px solid var(--line);padding:5px 10px;text-align:left;vertical-align:top}.page th{background:#dff1e3}
.badge{display:inline-block;padding:1px 8px;border-radius:10px;background:#d4efdb;color:#2f6b45;font-weight:700}.badge.no{background:#f1f1f1;color:#888;font-weight:400}
"""
s = s.replace("</style>", css + "</style>", 1)

# 2) 탭 막대
s = s.replace('<div id="app">', '<div id="tabs"><button class="tab on" data-t="view">모델 보기</button><button class="tab" data-t="dd">도면-도면 검토 엑셀 올리기</button><button class="tab" data-t="dm">도면-모델 검토 엑셀 올리기</button></div>\n<div id="app">', 1)
s = s.replace("<script src=\"https://cdnjs", '<div class="page" id="page_dd"></div><div class="page" id="page_dm"></div>\n<script src="https://cdnjs', 1)

# 3) 간섭 list 버튼
s = s.replace('<div id="dlmsg"', '<a class="dl" href="/api/export/interference" download title="철근끼리 겹친 곳(마크 쌍별 개수·최대 관통·위치)을 이미지와 함께 엑셀로 내려받기">⬇ 간섭 list 내려받기</a><div id="dlmsg"', 1)

# 4) 탭·올리기 JS
js = r"""
// ---- 탭 + 엑셀 올리기(받기)
function showTab(t){
  document.querySelectorAll('.tab').forEach(b=>b.classList.toggle('on',b.dataset.t===t));
  document.getElementById('app').style.display=(t==='view')?'grid':'none';
  document.getElementById('page_dd').classList.toggle('show',t==='dd');
  document.getElementById('page_dm').classList.toggle('show',t==='dm');
  if(t==='view')resize();
  if(t==='dd')loadDecisions('draw-draw');if(t==='dm')loadDecisions('draw-model');
}
document.querySelectorAll('.tab').forEach(b=>b.onclick=()=>showTab(b.dataset.t));
function renderDecisions(kind,res){
  const box=document.getElementById('res_'+kind);
  if(!res||!res.total){box.innerHTML='<p style="color:var(--mute)">아직 올린 엑셀이 없습니다.</p>';return}
  let h='<p><b>'+(res.file||'')+'</b> <span style="color:var(--mute)">('+res.time+')</span> — 결정 <span class="badge">'+res.decided+'</span> / 전체 '+res.total+'건</p>';
  res.sheets.forEach(sh=>{h+='<h3 style="color:#2f6b45;margin:14px 0 4px">'+sh.name+'</h3><table><tr><th>번호</th><th>항목</th><th>사용자 결정</th></tr>'+
    sh.rows.map(r=>'<tr><td>'+r.id+'</td><td>'+r.item+'</td><td>'+(r.decision?('<span class="badge">'+r.decision.replace(/\n/g,'<br>')+'</span>'):'<span class="badge no">미결정</span>')+'</td></tr>').join('')+'</table>'});
  h+='<p style="color:var(--mute);margin-top:14px">받은 결정은 프로젝트의 05 결정필요/결정 폴더에 저장되었습니다. 모델 반영은 결정 내용을 규칙(데이터)으로 옮긴 뒤 다시 실행하면 적용됩니다.</p>';
  box.innerHTML=h;
}
function loadDecisions(kind){fetch('/api/decisions/'+kind).then(r=>r.json()).then(d=>renderDecisions(kind,d)).catch(()=>{})}
function buildUploadPage(id,kind,title,desc,dlhref){
  const el=document.getElementById(id);
  el.innerHTML='<h2>'+title+'</h2><p style="max-width:760px">'+desc+'</p><p><a class="dl" style="display:inline-block" href="'+dlhref+'" download>⬇ 이 검토 엑셀 내려받기</a></p><p><input type="file" id="f_'+kind+'" accept=".xlsx"> <button id="u_'+kind+'" style="background:var(--acc);font-weight:700">올리기</button> <span id="m_'+kind+'" style="color:var(--mute)"></span></p><div id="res_'+kind+'"></div>';
  document.getElementById('u_'+kind).onclick=()=>{
    const f=document.getElementById('f_'+kind).files[0],m=document.getElementById('m_'+kind);
    if(!f){m.textContent='엑셀 파일(.xlsx)을 먼저 선택하세요';return}
    const fd=new FormData();fd.append('file',f);m.textContent='올리는 중…';
    fetch('/api/import/'+kind,{method:'POST',body:fd}).then(r=>{if(!r.ok)throw new Error(r.status);return r.json()}).then(d=>{m.textContent='올렸습니다';renderDecisions(kind,d)}).catch(e=>{m.textContent='올리기 실패('+e.message+') — 서버(app_server.py)가 켜져 있는지, 엑셀에 \'사용자 결정\' 열이 있는지 확인하세요'});
  };
}
buildUploadPage('page_dd','draw-draw','도면-도면 검토 엑셀 올리기','내려받은 「도면-도면 확인 요청」 엑셀의 <b>사용자 결정</b> 칸에 OK 또는 수정 지시를 적은 뒤 여기에 올려 주세요. 올린 결정은 저장되고 아래 표로 확인됩니다.','/api/export/draw-draw');
buildUploadPage('page_dm','draw-model','도면-모델 검토 엑셀 올리기','내려받은 「도면-모델 점검」 엑셀의 <b>결정 필요(도면↔모델 상이)</b> 시트 <b>사용자 결정</b> 칸을 채운 뒤 여기에 올려 주세요. 올린 결정은 저장되고 아래 표로 확인됩니다.','/api/export/draw-model');
"""
# 마지막 resize();fetch(...) 앞에 삽입
idx = s.rindex("resize();\nfetch(")
s = s[:idx] + js + "\n" + s[idx:]
open(p, "w", encoding="utf-8").write(s)
print("patched viewer")
