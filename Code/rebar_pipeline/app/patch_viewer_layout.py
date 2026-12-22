# -*- coding: utf-8 -*-
"""viewer.html: 두 엑셀 올리기 탭 제거 → 왼쪽 위에 내려받기·올리기 버튼(구조체 위), 결과는 팝업. 모델 열기 = 3dm·obj·ifc·rvt·json 가져오기."""
import re
import os
import shutil

p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "viewer.html")  # 저장소의 web/viewer.html
shutil.copy(p, p + ".bak_20261112j")
s = open(p, encoding="utf-8").read()

# 1) 탭 두 개 제거
s = s.replace('<button class="tab" data-t="dd">도면-도면 검토 엑셀 올리기</button><button class="tab" data-t="dm">도면-모델 검토 엑셀 올리기</button>', "")
s = s.replace('<div class="page" id="page_dd"></div><div class="page" id="page_dm"></div>', "")
s = s.replace("  document.getElementById('page_dd').classList.toggle('show',t==='dd');\n  document.getElementById('page_dm').classList.toggle('show',t==='dm');\n", "")
s = s.replace("  if(t==='dd')loadDecisions('draw-draw');if(t==='dm')loadDecisions('draw-model');\n", "")
s = re.sub(r"buildUploadPage\('page_dd'.*?\n", "", s)
s = re.sub(r"buildUploadPage\('page_dm'.*?\n", "", s)

# 2) 왼쪽 위 블록 재구성: [#tg 토글] [모델 열기 줄] [#exp 링크들] → [새 상단 블록] [#tg 토글]
a = s.index('<div class="panel" id="tree">') + len('<div class="panel" id="tree">')
b = s.index('<div style="margin-bottom:8px"><select id="pier"')
tg = re.search(r'<div id="tg".*?</div></div>', s[a:b], re.S).group(0)
top = '''<div id="top" style="margin-bottom:10px">
<div class="trow"><span class="tlab">도면-도면 검토 엑셀</span><a class="dl s" href="/api/export/draw-draw" download title="도면 안에서 서로 다른 값을 이미지·사용자 결정 칸과 함께 엑셀로 받기">⬇ 내려받기</a><button class="up" data-k="draw-draw" title="사용자 결정을 적은 엑셀을 올리기">⬆ 올리기</button></div>
<div class="trow"><span class="tlab">도면-모델 검토 엑셀</span><a class="dl s" href="/api/export/draw-model" download title="도면과 모델의 개수·길이 대조와 결정 필요 항목을 이미지와 함께 엑셀로 받기">⬇ 내려받기</a><button class="up" data-k="draw-model" title="사용자 결정을 적은 엑셀을 올리기">⬆ 올리기</button></div>
<div class="trow"><span class="tlab">간섭 list</span><a class="dl s" href="/api/export/interference" download title="철근끼리 겹친 곳을 마크 쌍별로 이미지와 함께 엑셀로 받기">⬇ 내려받기</a></div>
<div class="trow"><span class="tlab">모델</span><button id="openModel" class="up" title="라이노(.3dm)·.obj·.ifc 를 지금 모델 옆에 가져오기 (.rvt 는 IFC 로 내보내 올려야 함)">📂 모델 열기 (3dm·obj·ifc·rvt)</button><input type="file" id="file" accept=".json,.3dm,.obj,.ifc,.rvt" style="display:none"></div>
<input type="file" id="fx_draw-draw" accept=".xlsx" style="display:none"><input type="file" id="fx_draw-model" accept=".xlsx" style="display:none">
<div id="dlmsg" style="color:var(--mute);font-size:12px;min-height:14px"></div>
</div>
''' + tg
s = s[:a] + top + s[b:]
# 중복된 기존 #exp 가 남았으면 제거
s = re.sub(r'<div id="exp".*?</div></div>', "", s, flags=re.S)

# 3) CSS
css = """
.trow{display:flex;align-items:center;gap:6px;margin-bottom:6px}.tlab{width:118px;font-size:12px;color:var(--mute)}
a.dl.s{display:inline-block;padding:5px 9px;font-size:12px}button.up{padding:5px 9px;font-size:12px;background:#e3f2e6;border:1px solid var(--line);cursor:pointer}button.up:hover{background:var(--acc)}
#modal{position:fixed;inset:0;background:rgba(30,58,42,.35);display:none;align-items:center;justify-content:center;z-index:20}#modal.show{display:flex}
#mbox{background:#fff;border-radius:12px;max-width:900px;width:92%;max-height:86%;overflow:auto;padding:18px 24px;box-shadow:0 10px 40px rgba(0,0,0,.25)}
#mbox table{border-collapse:collapse;margin-top:8px}#mbox th,#mbox td{border:1px solid var(--line);padding:4px 9px;text-align:left;vertical-align:top}#mbox th{background:#dff1e3}
"""
s = s.replace("</style>", css + "</style>", 1)
s = s.replace("<div id=\"tabs\">", '<div id="modal"><div id="mbox"><div style="text-align:right"><button id="mclose">닫기 ✕</button></div><div id="mcontent"></div></div></div>\n<div id="tabs">', 1)

# 4) JS: 엑셀 올리기(팝업), 모델 가져오기
js = r"""
// ---- 엑셀 올리기: 버튼 → 파일 선택 → 업로드 → 팝업에 결과
document.getElementById('mclose').onclick=()=>document.getElementById('modal').classList.remove('show');
document.getElementById('modal').addEventListener('click',e=>{if(e.target.id==='modal')e.target.classList.remove('show')});
document.querySelectorAll('button.up[data-k]').forEach(b=>{
  const kind=b.dataset.k,inp=document.getElementById('fx_'+kind);
  b.onclick=()=>inp.click();
  inp.onchange=()=>{
    const f=inp.files[0];if(!f)return;const m=document.getElementById('dlmsg');m.textContent='엑셀을 올리는 중…';
    const fd=new FormData();fd.append('file',f);
    fetch('/api/import/'+kind,{method:'POST',body:fd}).then(r=>{if(!r.ok)throw new Error(r.status);return r.json()}).then(d=>{
      m.textContent='';document.getElementById('mcontent').innerHTML='<h2 style="margin:.2em 0;color:#2f6b45">'+(kind==='draw-draw'?'도면-도면':'도면-모델')+' 검토 엑셀 — 받은 결정</h2><div id="res_'+kind+'"></div>';
      renderDecisions(kind,d);document.getElementById('modal').classList.add('show');inp.value='';
    }).catch(e=>{m.textContent='올리기 실패('+e.message+') — 엑셀에 \'사용자 결정\' 열이 있는지 확인하세요'});
  };
});
// ---- 모델 열기: json(앱 모델) 또는 3dm·obj·ifc·rvt(서버가 변환) → 지금 모델 옆에 추가
function addImported(d){
  if(!DATA)DATA={roots:[],rebars:[],concrete:[]};
  const bx=new THREE.Box3();
  (d.meshes||[]).forEach(mm=>{
    const geo=new THREE.BufferGeometry();geo.setAttribute('position',new THREE.Float32BufferAttribute(mm.v,3));geo.setIndex(mm.f);geo.computeVertexNormals();
    const col=new THREE.Color(mm.color||'#97a8b8');
    const mesh=new THREE.Mesh(geo,new THREE.MeshStandardMaterial({color:col,transparent:true,opacity:.55,side:THREE.DoubleSide,depthWrite:false,roughness:.7}));
    scene.add(mesh);const ed=new THREE.LineSegments(new THREE.EdgesGeometry(geo,30),new THREE.LineBasicMaterial({color:col.clone().multiplyScalar(.6)}));scene.add(ed);
    groups.set(mm.r+'/'+mm.m+'/'+mm.name,{mesh,line:ed,dia:null});bx.expandByObject(mesh)});
  (d.lines||[]).forEach(l=>{
    const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(l.p,3));
    const ls=new THREE.LineSegments(g,new THREE.LineBasicMaterial({color:new THREE.Color(l.color||'#4a7')}));scene.add(ls);
    groups.set(l.r+'/'+l.m+'/'+l.name,{mesh:ls,dia:null});bx.expandByObject(ls)});
  DATA.roots=[...new Set([...(DATA.roots||[]),...d.roots])];
  buildTree();fillPier();syncTree();
  if(!bx.isEmpty()){const c=bx.getCenter(new THREE.Vector3()),z=bx.getSize(new THREE.Vector3()).length();controls.target.copy(c);camera.position.copy(c).add(new THREE.Vector3(z*.6,z*.4,z*.9));camera.far=Math.max(camera.far,z*10);camera.updateProjectionMatrix()}
}
document.getElementById('openModel').onclick=()=>document.getElementById('file').click();
document.getElementById('file').onchange=e=>{
  const f=e.target.files[0];if(!f)return;const m=document.getElementById('dlmsg'),ext=f.name.toLowerCase().split('.').pop();
  if(ext==='json'){const rd=new FileReader();rd.onload=()=>{build(JSON.parse(rd.result));m.textContent=''};rd.readAsText(f);e.target.value='';return}
  m.textContent='가져오는 중… ('+f.name+', 큰 파일은 오래 걸립니다)';
  const fd=new FormData();fd.append('file',f);
  fetch('/api/import-model',{method:'POST',body:fd}).then(r=>r.json().then(j=>({ok:r.ok,j}))).then(({ok,j})=>{
    if(!ok){m.textContent=j.error||'가져오기 실패';return}
    addImported(j);m.textContent='가져옴: '+j.file+' — '+(j.note||'');
  }).catch(err=>m.textContent='가져오기 실패('+err+')');
  e.target.value='';
};
"""
idx = s.rindex("resize();\nfetch(")
s = s[:idx] + js + "\n" + s[idx:]
# 기존 file onchange(모델 열기 json 전용) 제거
s = re.sub(r"document\.getElementById\('file'\)\.onchange=e=>\{const f=e\.target\.files\[0\];if\(!f\)return;const rd=new FileReader\(\);rd\.onload=\(\)=>build\(JSON\.parse\(rd\.result\)\);rd\.readAsText\(f\)\};\n?", "", s)
# 기존 dl 클릭 핸들러가 남아 있으면 dlmsg 사용 → 유지
open(p, "w", encoding="utf-8").write(s)
print("patched layout")
