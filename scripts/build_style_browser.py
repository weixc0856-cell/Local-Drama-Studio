"""Local HTML image browser for the style benchmark — the actual deliverable.

Judgement must come from the images, not from a Markdown report. This builds a browsable,
filterable lab over every generated run: filter by L1 medium / L2 style / engine / score,
open a large preview, compare the same style side by side, favourite, mark failures, and
enter the 1-5 technical / artistic / commercial scores.

Runs locally and offline. Images stay on disk; nothing is uploaded. Marks live in the
browser's localStorage and can be exported to JSON, then written back into the manifests
with --apply-marks so scores become part of the traceable record.

  python scripts/build_style_browser.py --all
  python scripts/build_style_browser.py --all --serve
  python scripts/build_style_browser.py --apply-marks marks.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import yaml
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
import produce  # noqa: E402

THUMB_EDGE = 420
BROWSER_DIR = produce.OUTPUT_ROOT / "experiments" / "image_styles" / "browser"


def taxonomy_labels() -> tuple[dict, dict]:
    path = REPO_ROOT / "config" / "style_taxonomy" / "taxonomy.yaml"
    if not path.exists():
        return {}, {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    l1 = {k: v.get("zh", k) for k, v in (raw.get("l1_mediums") or {}).items()}
    l3 = {k: v.get("zh", k) for k, v in (raw.get("l3_subjects") or {}).items()}
    return l1, l3


def discover_runs() -> list[Path]:
    roots = [produce.OUTPUT_ROOT / "experiments" / "image_styles",
             produce.OUTPUT_ROOT / "experiments" / "style_range"]
    found = []
    for root in roots:
        if root.is_dir():
            found += sorted(p.parent for p in root.glob("*/manifest.json"))
    return found


def load_records(run_dir: Path) -> list[dict]:
    """Normalise both the new taxonomy manifest and the older style_range manifest."""
    raw = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    out = []
    for r in raw:
        if "case_id" in r:
            out.append(dict(r))
            continue
        # Legacy style_range record: theme/series/cell instead of L1-L5.
        if not r.get("path"):
            continue
        out.append({
            "case_id": f"{r['theme']}_{r['cell']}_s{r['seed_letter']}",
            "run": run_dir.name, "phase": "style_range",
            "l1": "glamour_range", "l2": r["theme"],
            "l2_zh": r.get("zh"), "l2_en": r.get("name"), "niche": False,
            "l3": r["cell"], "l4": "neutral", "l5": {},
            "engine": "z_image_turbo", "engine_name": "Z-Image Turbo",
            "params": {"size": r.get("size"), "seed": r.get("seed")},
            "prompt": r.get("prompt", ""), "path": r["path"], "rel_path": None,
            "seconds": r.get("seconds"), "error": r.get("error"),
            "scores": {"technical": None, "artistic": None, "commercial": None},
            "reviewer": None, "notes": "", "failed_case": False, "favorite": False,
            "source_ids": [],
        })
    return out


def make_thumb(src: Path, dst: Path) -> bool:
    if dst.exists():
        return True
    if not src.is_file():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(src).convert("RGB")
    im.thumbnail((THUMB_EDGE, THUMB_EDGE), Image.Resampling.LANCZOS)
    im.save(dst, "JPEG", quality=82, optimize=True)
    return True


def build(run_dirs: list[Path]) -> dict:
    l1_zh, l3_zh = taxonomy_labels()
    BROWSER_DIR.mkdir(parents=True, exist_ok=True)
    records, missing = [], 0
    for rd in run_dirs:
        for r in load_records(rd):
            src = Path(r["path"]) if r.get("path") else None
            if src is None or not src.is_file():
                missing += 1
                continue
            thumb = BROWSER_DIR / "thumbs" / r["run"] / f"{r['case_id']}.jpg"
            if not make_thumb(src, thumb):
                missing += 1
                continue
            r["thumb"] = Path(os.path.relpath(thumb, BROWSER_DIR)).as_posix()
            r["full"] = Path(os.path.relpath(src, BROWSER_DIR)).as_posix()
            r["l1_zh"] = l1_zh.get(r.get("l1"), r.get("l1"))
            r["l3_zh"] = l3_zh.get(r.get("l3"), r.get("l3"))
            r.pop("path", None)
            r.pop("rel_path", None)
            records.append(r)
    data = {"records": records, "missing": missing,
            "runs": sorted({r["run"] for r in records})}
    (BROWSER_DIR / "data.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (BROWSER_DIR / "index.html").write_text(HTML, encoding="utf-8")
    return data


def apply_marks(marks_path: Path) -> int:
    """Write exported browser marks back into each run's manifest (traceable scores)."""
    marks = json.loads(marks_path.read_text(encoding="utf-8"))
    by_run: dict[str, dict] = {}
    for cid, m in marks.items():
        by_run.setdefault(m.get("run", ""), {})[cid] = m
    changed = 0
    for rd in discover_runs():
        wanted = by_run.get(rd.name)
        if not wanted:
            continue
        recs = json.loads((rd / "manifest.json").read_text(encoding="utf-8"))
        touched = False
        for r in recs:
            m = wanted.get(r.get("case_id"))
            if not m:
                continue
            for key in ("scores", "notes", "failed_case", "favorite", "reviewer"):
                if key in m:
                    r[key] = m[key]
            touched = True
            changed += 1
        if touched:
            (rd / "manifest.json").write_text(
                json.dumps(recs, ensure_ascii=False, indent=2), encoding="utf-8")
    return changed


HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>视觉实验室 · Style Lab</title>
<style>
:root{
  --bg:#0e0f12; --panel:#16181d; --panel2:#1d2027; --line:#2a2e37;
  --ink:#e8eaef; --dim:#9aa1ad; --accent:#7aa2f7; --good:#9ece6a;
  --bad:#f7768e; --warn:#e0af68; --fav:#ffc777;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
  font:14px/1.5 "Segoe UI","Microsoft YaHei",system-ui,sans-serif}
header{position:sticky;top:0;z-index:20;background:var(--panel);
  border-bottom:1px solid var(--line);padding:10px 16px;display:flex;
  gap:12px;align-items:center;flex-wrap:wrap}
h1{font-size:15px;margin:0;font-weight:600;letter-spacing:.02em}
.stat{color:var(--dim);font-size:12px}
button,select,input{background:var(--panel2);color:var(--ink);
  border:1px solid var(--line);border-radius:6px;padding:6px 10px;font:inherit}
button{cursor:pointer}
button:hover{border-color:var(--accent)}
button.on{background:var(--accent);color:#0e0f12;border-color:var(--accent)}
.layout{display:flex;align-items:flex-start}
aside{width:250px;flex:0 0 250px;padding:14px;border-right:1px solid var(--line);
  position:sticky;top:53px;max-height:calc(100vh - 53px);overflow:auto}
aside h2{font-size:11px;text-transform:uppercase;letter-spacing:.08em;
  color:var(--dim);margin:16px 0 6px}
aside h2:first-child{margin-top:0}
.filters{display:flex;flex-direction:column;gap:4px;max-height:230px;overflow:auto}
.filters label{display:flex;gap:7px;align-items:center;cursor:pointer;
  padding:2px 4px;border-radius:4px;font-size:13px}
.filters label:hover{background:var(--panel2)}
.filters .n{margin-left:auto;color:var(--dim);font-size:11px}
main{flex:1;min-width:0;padding:14px}
.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(210px,1fr))}
.card{background:var(--panel);border:1px solid var(--line);border-radius:8px;
  overflow:hidden;cursor:pointer;position:relative}
.card:hover{border-color:var(--accent)}
.card.sel{border-color:var(--accent);box-shadow:0 0 0 2px var(--accent) inset}
.card.fail{border-color:var(--bad)}
.card img{width:100%;display:block;aspect-ratio:3/4;object-fit:cover;background:#000}
.meta{padding:7px 9px;font-size:12px}
.meta .zh{font-weight:600}
.meta .sub{color:var(--dim);font-size:11px;margin-top:2px;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.badges{position:absolute;top:6px;left:6px;display:flex;gap:4px}
.badge{background:rgba(14,15,18,.82);border-radius:4px;padding:2px 6px;font-size:10px}
.badge.niche{color:var(--warn)}
.badge.fav{color:var(--fav)}
.badge.fail{color:var(--bad)}
.score{position:absolute;top:6px;right:6px;background:rgba(14,15,18,.82);
  border-radius:4px;padding:2px 6px;font-size:10px;color:var(--good)}
.empty{color:var(--dim);padding:40px;text-align:center}
#lb{position:fixed;inset:0;z-index:50;background:rgba(8,9,11,.97);display:none}
#lb.open{display:flex}
#lb .stage{flex:1;min-width:0;display:flex;align-items:center;
  justify-content:center;padding:16px;gap:12px;overflow:auto}
#lb .stage img{max-height:calc(100vh - 32px);max-width:100%;object-fit:contain}
#lb .side{width:340px;flex:0 0 340px;background:var(--panel);
  border-left:1px solid var(--line);padding:16px;overflow:auto}
#lb .side h3{margin:0 0 4px;font-size:16px}
#lb .side .en{color:var(--dim);font-size:12px;margin-bottom:12px}
.kv{display:grid;grid-template-columns:76px 1fr;gap:4px 8px;font-size:12px;margin-bottom:12px}
.kv .k{color:var(--dim)}
pre.prompt{white-space:pre-wrap;word-break:break-word;background:var(--panel2);
  border:1px solid var(--line);border-radius:6px;padding:9px;font-size:11px;
  max-height:210px;overflow:auto;margin:0 0 12px}
.rate{display:flex;gap:6px;align-items:center;margin-bottom:6px;font-size:12px}
.rate span{width:76px;color:var(--dim)}
.rate button{padding:3px 8px}
textarea{width:100%;min-height:60px;background:var(--panel2);color:var(--ink);
  border:1px solid var(--line);border-radius:6px;padding:8px;font:inherit;font-size:12px}
.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
.nav{position:absolute;bottom:14px;left:50%;transform:translateX(-50%);
  display:flex;gap:8px;background:var(--panel);border:1px solid var(--line);
  border-radius:8px;padding:6px}
.hint{color:var(--dim);font-size:11px;margin-top:8px}
@media(max-width:820px){
  aside{display:none}
  #lb{flex-direction:column}
  #lb .side{width:100%;flex:0 0 auto;max-height:45vh;border-left:0;
    border-top:1px solid var(--line)}
  #lb .stage img{max-height:50vh}
}
</style>
</head>
<body>
<header>
  <h1>视觉实验室</h1>
  <span class="stat" id="stat"></span>
  <input id="q" placeholder="搜索风格 / 提示词 / 用例" style="min-width:200px">
  <select id="sort">
    <option value="style">按风格</option>
    <option value="l1">按媒介</option>
    <option value="score">按评分</option>
    <option value="seconds">按耗时</option>
    <option value="run">按批次</option>
  </select>
  <button id="cmp">对比模式</button>
  <button id="onlyFav">只看收藏</button>
  <button id="onlyFail">只看失败</button>
  <button id="onlyUn">只看未评</button>
  <button id="exp">导出标记</button>
  <button id="imp">导入标记</button>
  <input type="file" id="impFile" accept=".json" hidden>
</header>
<div class="layout">
  <aside>
    <h2>一级媒介 L1</h2><div class="filters" id="fL1"></div>
    <h2>二级风格 L2</h2><div class="filters" id="fL2"></div>
    <h2>模型</h2><div class="filters" id="fEng"></div>
    <h2>批次</h2><div class="filters" id="fRun"></div>
    <h2>评分</h2><div class="filters" id="fScore"></div>
    <div class="hint">评分只由人工录入。模型初判会标 reviewer=claude-visual-review。</div>
  </aside>
  <main><div class="grid" id="grid"></div><div class="empty" id="empty" hidden>没有符合条件的图片</div></main>
</div>
<div id="lb">
  <div class="stage" id="stage"></div>
  <div class="side" id="side"></div>
  <div class="nav">
    <button id="prev">← 上一张</button>
    <button id="close">关闭 (Esc)</button>
    <button id="next">下一张 →</button>
  </div>
</div>
<script>
const KEY='stylelab.marks.v1';
let DATA=[], VIEW=[], MARKS={}, SEL=[], CMP=false, IDX=0;
const F={l1:new Set(),l2:new Set(),engine:new Set(),run:new Set(),score:new Set()};
let onlyFav=false, onlyFail=false, onlyUn=false, q='';

function loadMarks(){ try{ MARKS=JSON.parse(localStorage.getItem(KEY)||'{}'); }catch(e){ MARKS={}; } }
function saveMarks(){ try{ localStorage.setItem(KEY,JSON.stringify(MARKS)); }catch(e){} }
function mark(r){
  const m=MARKS[r.case_id]||{};
  return {scores:{...(r.scores||{}),...(m.scores||{})},
    notes:m.notes!==undefined?m.notes:(r.notes||''),
    favorite:m.favorite!==undefined?m.favorite:!!r.favorite,
    failed_case:m.failed_case!==undefined?m.failed_case:!!r.failed_case,
    reviewer:m.reviewer!==undefined?m.reviewer:(r.reviewer||null), run:r.run};
}
function setMark(r,patch){ MARKS[r.case_id]={...mark(r),...patch}; saveMarks(); }
function avg(s){ const v=Object.values(s||{}).filter(x=>typeof x==='number');
  return v.length? v.reduce((a,b)=>a+b,0)/v.length : null; }
function esc(s){ return String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }

function facet(field,label){
  const counts=new Map();
  DATA.forEach(r=>{ const k=r[field]; if(k==null)return;
    const cur=counts.get(k)||{n:0,label:label(r,k)}; cur.n++; counts.set(k,cur); });
  return [...counts.entries()].sort((a,b)=>b[1].n-a[1].n);
}
function renderFacet(el,field,label){
  el.innerHTML='';
  facet(field,label).forEach(([k,info])=>{
    const l=document.createElement('label');
    const cb=document.createElement('input'); cb.type='checkbox'; cb.checked=F[field].has(k);
    cb.onchange=()=>{ cb.checked?F[field].add(k):F[field].delete(k); apply(); };
    l.append(cb,document.createTextNode(info.label));
    const n=document.createElement('span'); n.className='n'; n.textContent=info.n; l.append(n);
    el.append(l);
  });
}
function renderScoreFacet(){
  const el=document.getElementById('fScore'); el.innerHTML='';
  [['5','5 分'],['4','4 分及以上'],['3','3 分及以上'],['2','2 分及以上'],['1','1 分及以上'],['none','未评分']]
    .forEach(([k,txt])=>{
      const l=document.createElement('label');
      const cb=document.createElement('input'); cb.type='checkbox'; cb.checked=F.score.has(k);
      cb.onchange=()=>{ cb.checked?F.score.add(k):F.score.delete(k); apply(); };
      l.append(cb,document.createTextNode(txt)); el.append(l);
    });
}
function passes(r){
  const m=mark(r), a=avg(m.scores);
  for(const f of ['l1','l2','engine','run']) if(F[f].size&&!F[f].has(r[f])) return false;
  if(F.score.size){
    const ok=[...F.score].some(k=> k==='none'? a===null : a!==null&&a>=Number(k));
    if(!ok) return false;
  }
  if(onlyFav&&!m.favorite) return false;
  if(onlyFail&&!m.failed_case) return false;
  if(onlyUn&&a!==null) return false;
  if(q){ const hay=[r.l2,r.l2_zh,r.l2_en,r.l1,r.l3,r.l4,r.prompt,r.case_id].join(' ').toLowerCase();
    if(!hay.includes(q)) return false; }
  return true;
}
function apply(){
  VIEW=DATA.filter(passes);
  const s=document.getElementById('sort').value;
  const cmp={style:r=>(r.l1||'')+'|'+(r.l2||''), l1:r=>(r.l1||'')+'|'+(r.l2||''),
    run:r=>(r.run||'')+'|'+(r.l2||''),
    score:r=>String(-(avg(mark(r).scores)??-1)).padStart(4,'0')+'|'+(r.l2||''),
    seconds:r=>String(-(r.seconds||0)).padStart(8,'0')+'|'+(r.l2||'')};
  VIEW.sort((a,b)=>cmp[s](a)<cmp[s](b)?-1:1);
  render();
}
function render(){
  const g=document.getElementById('grid'); g.innerHTML='';
  document.getElementById('empty').hidden=VIEW.length>0;
  const scored=DATA.filter(r=>avg(mark(r).scores)!==null).length;
  document.getElementById('stat').textContent=
    `${VIEW.length} / ${DATA.length} 张 · ${new Set(DATA.map(r=>r.l2)).size} 风格 · 已评 ${scored} · 对比选中 ${SEL.length}`;
  VIEW.forEach((r,i)=>{
    const m=mark(r), a=avg(m.scores);
    const c=document.createElement('div');
    c.className='card'+(SEL.includes(r.case_id)?' sel':'')+(m.failed_case?' fail':'');
    const badges=[];
    if(r.niche) badges.push('<span class="badge niche">小众</span>');
    if(m.favorite) badges.push('<span class="badge fav">★</span>');
    if(m.failed_case) badges.push('<span class="badge fail">失败</span>');
    c.innerHTML=`<div class="badges">${badges.join('')}</div>`+
      (a!==null?`<div class="score">${a.toFixed(1)}</div>`:'')+
      `<img loading="lazy" src="${esc(r.thumb)}" alt="${esc(r.l2_en||r.l2)}">`+
      `<div class="meta"><div class="zh">${esc(r.l2_zh||r.l2)}</div>`+
      `<div class="sub">${esc(r.l1_zh||r.l1)} · ${esc(r.engine)} · ${esc(r.l3_zh||r.l3)}</div></div>`;
    c.onclick=()=>{ if(CMP){ toggleSel(r); } else { open(i); } };
    g.append(c);
  });
}
function toggleSel(r){
  const i=SEL.indexOf(r.case_id);
  if(i>=0) SEL.splice(i,1); else { if(SEL.length>=4) SEL.shift(); SEL.push(r.case_id); }
  render();
  if(CMP&&SEL.length>=2) openCompare();
}
function open(i){ IDX=i; const r=VIEW[i]; if(!r)return;
  document.getElementById('stage').innerHTML=`<img src="${esc(r.full)}" alt="">`;
  side(r); document.getElementById('lb').classList.add('open'); }
function openCompare(){
  const rs=SEL.map(id=>DATA.find(r=>r.case_id===id)).filter(Boolean);
  document.getElementById('stage').innerHTML=rs.map(r=>
    `<div style="flex:1;min-width:0;text-align:center">
       <img src="${esc(r.full)}" style="max-height:calc(100vh - 90px)">
       <div class="hint">${esc(r.l2_zh||r.l2)} · ${esc(r.engine)} · seed ${esc(r.params&&r.params.seed)}</div>
     </div>`).join('');
  side(rs[0]); document.getElementById('lb').classList.add('open');
}
function side(r){
  const m=mark(r), p=r.params||{};
  const rate=(dim,label)=>`<div class="rate"><span>${label}</span>`+
    [1,2,3,4,5].map(n=>`<button data-dim="${dim}" data-n="${n}" class="${m.scores[dim]===n?'on':''}">${n}</button>`).join('')+
    `</div>`;
  document.getElementById('side').innerHTML=
    `<h3>${esc(r.l2_zh||r.l2)}</h3><div class="en">${esc(r.l2_en||'')} · ${esc(r.case_id)}</div>
     <div class="kv">
       <div class="k">媒介</div><div>${esc(r.l1_zh||r.l1)}</div>
       <div class="k">题材</div><div>${esc(r.l3_zh||r.l3)}</div>
       <div class="k">用途</div><div>${esc(r.l4)}</div>
       <div class="k">模型</div><div>${esc(r.engine_name||r.engine)}</div>
       <div class="k">参数</div><div>${esc((p.size||[]).join('×'))} · ${esc(p.default_steps)}步 · CFG ${esc(p.cfg)} · ${esc(p.sampler)}/${esc(p.scheduler)}</div>
       <div class="k">seed</div><div>${esc(p.seed)}</div>
       <div class="k">耗时</div><div>${esc(r.seconds)}s</div>
       <div class="k">批次</div><div>${esc(r.run)} / ${esc(r.phase)}</div>
       <div class="k">来源</div><div>${esc((r.source_ids||[]).join(', '))}</div>
       <div class="k">评审</div><div>${esc(m.reviewer||'未评')}</div>
     </div>
     <pre class="prompt">${esc(r.prompt)}</pre>
     ${rate('technical','技术质量')}${rate('artistic','艺术质量')}${rate('commercial','商业质量')}
     <textarea id="notes" placeholder="短评 / 失败原因">${esc(m.notes)}</textarea>
     <div class="row">
       <button id="bFav" class="${m.favorite?'on':''}">★ 收藏</button>
       <button id="bFail" class="${m.failed_case?'on':''}">标记失败</button>
       <button id="bSame">同风格全部</button>
     </div>
     <div class="hint">← → 切换 · Esc 关闭 · 分数与标记存在本机浏览器，可导出回写 manifest</div>`;
  document.querySelectorAll('#side .rate button').forEach(b=>{
    b.onclick=()=>{ const d=b.dataset.dim,n=Number(b.dataset.n);
      const s={...mark(r).scores}; s[d]=s[d]===n?null:n;
      setMark(r,{scores:s,reviewer:'human'}); side(r); render(); };
  });
  document.getElementById('notes').onchange=e=>setMark(r,{notes:e.target.value});
  document.getElementById('bFav').onclick=()=>{ setMark(r,{favorite:!mark(r).favorite}); side(r); render(); };
  document.getElementById('bFail').onclick=()=>{ setMark(r,{failed_case:!mark(r).failed_case}); side(r); render(); };
  document.getElementById('bSame').onclick=()=>{
    F.l2.clear(); F.l2.add(r.l2); close();
    renderFacet(document.getElementById('fL2'),'l2',(x,k)=>x.l2_zh||k); apply();
  };
}
function close(){ document.getElementById('lb').classList.remove('open'); }
document.getElementById('close').onclick=close;
document.getElementById('prev').onclick=()=>open((IDX-1+VIEW.length)%VIEW.length);
document.getElementById('next').onclick=()=>open((IDX+1)%VIEW.length);
document.addEventListener('keydown',e=>{
  if(!document.getElementById('lb').classList.contains('open'))return;
  if(e.key==='Escape')close();
  if(e.key==='ArrowLeft')document.getElementById('prev').click();
  if(e.key==='ArrowRight')document.getElementById('next').click();
});
document.getElementById('q').oninput=e=>{ q=e.target.value.trim().toLowerCase(); apply(); };
document.getElementById('sort').onchange=apply;
const tog=(id,get,set)=>{ document.getElementById(id).onclick=()=>{ set(!get());
  document.getElementById(id).classList.toggle('on',get()); apply(); }; };
tog('onlyFav',()=>onlyFav,v=>onlyFav=v);
tog('onlyFail',()=>onlyFail,v=>onlyFail=v);
tog('onlyUn',()=>onlyUn,v=>onlyUn=v);
document.getElementById('cmp').onclick=()=>{ CMP=!CMP; SEL=[];
  document.getElementById('cmp').classList.toggle('on',CMP); close(); render(); };
document.getElementById('exp').onclick=()=>{
  const blob=new Blob([JSON.stringify(MARKS,null,2)],{type:'application/json'});
  const a=document.createElement('a'); a.href=URL.createObjectURL(blob);
  a.download='style_marks.json'; a.click(); URL.revokeObjectURL(a.href);
};
document.getElementById('imp').onclick=()=>document.getElementById('impFile').click();
document.getElementById('impFile').onchange=e=>{
  const f=e.target.files[0]; if(!f)return; const fr=new FileReader();
  fr.onload=()=>{ try{ MARKS={...MARKS,...JSON.parse(fr.result)}; saveMarks(); apply(); }
    catch(err){ alert('标记文件解析失败'); } };
  fr.readAsText(f);
};
loadMarks();
fetch('data.json').then(r=>r.json()).then(d=>{
  DATA=d.records;
  renderFacet(document.getElementById('fL1'),'l1',(r,k)=>r.l1_zh||k);
  renderFacet(document.getElementById('fL2'),'l2',(r,k)=>r.l2_zh||k);
  renderFacet(document.getElementById('fEng'),'engine',(r,k)=>k);
  renderFacet(document.getElementById('fRun'),'run',(r,k)=>k);
  renderScoreFacet(); apply();
}).catch(()=>{ document.getElementById('empty').hidden=false;
  document.getElementById('empty').textContent='读取 data.json 失败：请用本地 HTTP 服务打开，不要直接双击 file://'; });
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", help="comma list of run names; default = --all")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--serve", action="store_true", help="start a local HTTP server")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--apply-marks", help="write an exported marks JSON back into manifests")
    args = ap.parse_args()

    if args.apply_marks:
        n = apply_marks(Path(args.apply_marks))
        print(f"applied marks to {n} records", flush=True)
        return

    dirs = discover_runs()
    if args.runs:
        want = {s.strip() for s in args.runs.split(",")}
        dirs = [d for d in dirs if d.name in want]
    if not dirs:
        print("no runs with a manifest.json found", flush=True)
        raise SystemExit(1)
    data = build(dirs)
    print(f"browser: {BROWSER_DIR / 'index.html'}", flush=True)
    print(f"{len(data['records'])} images from {len(data['runs'])} runs "
          f"({data['missing']} missing on disk)", flush=True)

    if args.serve:
        import functools
        import http.server
        import socketserver
        root = BROWSER_DIR.parent.parent  # experiments/ so ../ paths resolve
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
        socketserver.TCPServer.allow_reuse_address = True
        with socketserver.TCPServer(("127.0.0.1", args.port), handler) as httpd:
            rel = BROWSER_DIR.relative_to(root).as_posix()
            print(f"serving http://127.0.0.1:{args.port}/{rel}/index.html  (Ctrl+C to stop)",
                  flush=True)
            httpd.serve_forever()


if __name__ == "__main__":
    main()