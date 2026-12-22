# -*- coding: utf-8 -*-
"""viewer.html: '도면 올리기' 탭(프로젝트 선택·새 프로젝트·dxf 여러 개 올리기·역할 표시·분석 시작·진행 로그)."""
import os
import shutil

p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "viewer.html")  # 저장소의 web/viewer.html
shutil.copy(p, p + ".bak_20261112h")
s = open(p, encoding="utf-8").read()

s = s.replace('<div id="tabs"><button class="tab on" data-t="view">모델 보기</button>', '<div id="tabs"><button class="tab" data-t="up">도면 올리기</button><button class="tab on" data-t="view">모델 보기</button>', 1)
s = s.replace('<div class="page" id="page_dd"></div>', '<div class="page" id="page_up"></div><div class="page" id="page_dd"></div>', 1)

# showTab 확장
s = s.replace("  document.getElementById('page_dd').classList.toggle('show',t==='dd');", "  document.getElementById('page_up').classList.toggle('show',t==='up');\n  document.getElementById('page_dd').classList.toggle('show',t==='dd');", 1)
s = s.replace("  if(t==='dd')loadDecisions('draw-draw');", "  if(t==='up')loadUpload();\n  if(t==='dd')loadDecisions('draw-draw');", 1)

js = r"""
// ---- 도면 올리기 탭
function upPage(){
  const el=document.getElementById('page_up');
  el.innerHTML='<h2>도면 올리기</h2><p style="max-width:780px">CAD(EG-BIM)에서 <b>AutoCAD 2007 ASCII dxf</b>로 저장한 도면을 올려 주세요. 교각도(재료표·정면도·단면도), 교량받침배치도(받침 좌표표)를 함께 올리면 철근 모델을 만들고 실제 좌표에 배치합니다. 철근 번호 풍선의 속성(번호·직경)이 남아 있어야 하므로 라이노 변환본은 쓸 수 없습니다.</p>'+
  '<p>프로젝트 <select id="prj" style="padding:5px"></select> &nbsp; 새 프로젝트 <input id="newprj" placeholder="이름" style="padding:5px;width:140px"> <button id="mkprj" style="background:var(--acc);font-weight:700">만들기</button></p>'+
  '<p><input type="file" id="dxfs" accept=".dxf" multiple> <button id="updxf" style="background:var(--acc);font-weight:700">올리기</button> <span id="upmsg" style="color:var(--mute)"></span></p>'+
  '<div id="filelist"></div>'+
  '<p style="margin-top:14px">도면 세트 표준(형식 번호 해석표) <select id="std" style="padding:5px"></select> <button id="runbtn" style="background:var(--acc);font-weight:700">분석 시작</button> <span id="runmsg" style="color:var(--mute)"></span></p>'+
  '<pre id="runlog" style="background:#fff;border:1px solid var(--line);border-radius:8px;padding:10px;max-height:320px;overflow:auto;font-size:12px;white-space:pre-wrap"></pre>';
  document.getElementById('mkprj').onclick=()=>{const n=document.getElementById('newprj').value.trim();if(!n)return;
    fetch('/api/projects',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:n})}).then(r=>r.json()).then(()=>{document.getElementById('newprj').value='';loadUpload()})};
  document.getElementById('prj').onchange=e=>fetch('/api/select',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:e.target.value})}).then(()=>{loadUpload();reloadModel()});
  document.getElementById('updxf').onclick=()=>{
    const fs=document.getElementById('dxfs').files,m=document.getElementById('upmsg');if(!fs.length){m.textContent='dxf 파일을 선택하세요';return}
    const fd=new FormData();for(const f of fs)fd.append('files',f);m.textContent='올리는 중…';
    fetch('/api/upload',{method:'POST',body:fd}).then(r=>{if(!r.ok)throw new Error(r.status);return r.json()}).then(()=>{m.textContent='올렸습니다';loadUpload()}).catch(e=>m.textContent='올리기 실패('+e.message+')')};
  document.getElementById('runbtn').onclick=()=>{
    const m=document.getElementById('runmsg');m.textContent='분석을 시작합니다…';
    fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({standard:document.getElementById('std').value})}).then(r=>{if(!r.ok)throw new Error(r.status);pollRun()}).catch(e=>m.textContent='시작 실패('+e.message+(e.message==='409'?' — 이미 분석 중':'')+')')};
}
const ROLE={pier:'교각도(철근·재료표)',bearing:'교량받침배치도(받침 좌표)',elevation_basis:'ELEVATION 산출근거도',other:'기타(사용 안 함)'};
function loadUpload(){
  fetch('/api/projects').then(r=>r.json()).then(d=>{const sel=document.getElementById('prj');sel.innerHTML=d.list.map(n=>'<option'+(n===d.current?' selected':'')+'>'+n+'</option>').join('')});
  fetch('/api/files').then(r=>r.json()).then(d=>{
    const box=document.getElementById('filelist');
    box.innerHTML=d.files.length?('<table><tr><th>올린 도면</th><th>판별한 역할</th><th>크기</th></tr>'+d.files.map(f=>'<tr><td>'+f.name+'</td><td><span class="badge'+(f.role==='other'?' no':'')+'">'+(ROLE[f.role]||f.role)+'</span></td><td>'+Math.round(f.size/1024/1024*10)/10+' MB</td></tr>').join('')+'</table>'):'<p style="color:var(--mute)">아직 올린 도면이 없습니다.</p>';
    const st=document.getElementById('std');if(!st.options.length)st.innerHTML=d.standards.map(x=>'<option>'+x+'</option>').join('');
    document.getElementById('runmsg').textContent=d.has_model?'이 프로젝트에는 이미 모델이 있습니다(다시 분석하면 새로 만듭니다)':'';
  });
}
let pollT=null;
function pollRun(){
  clearInterval(pollT);
  const tick=()=>fetch('/api/run/status').then(r=>r.json()).then(s=>{
    document.getElementById('runlog').textContent=s.log.join('\n');
    const lg=document.getElementById('runlog');lg.scrollTop=lg.scrollHeight;
    document.getElementById('runmsg').textContent=s.state==='running'?('분석 중… '+s.seconds+'초'):(s.state==='done'?'완료 — 모델 보기 탭에서 확인하세요':(s.state==='error'?'오류(로그 확인)':''));
    if(s.state!=='running'){clearInterval(pollT);if(s.state==='done'){reloadModel();showTab('view')}}
  });
  pollT=setInterval(tick,2000);tick();
}
function reloadModel(){fetch('/model.json?'+Date.now()).then(r=>{if(!r.ok)throw 0;return r.json()}).then(build).catch(()=>{groups.forEach(g=>{scene.remove(g.mesh);if(g.line)scene.remove(g.line)});groups.clear();pickables=[];document.getElementById('treeBody').textContent='이 프로젝트에는 모델이 없습니다 — [도면 올리기] 탭에서 도면을 올려 분석하세요.'})}
upPage();
"""
idx = s.rindex("resize();\nfetch(")
s = s[:idx] + js + "\n" + s[idx:]
open(p, "w", encoding="utf-8").write(s)
print("patched upload tab")
