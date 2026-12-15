"use strict";
// Sort the filtered view. Original cue indices remain stable for editing and playback.
const turkishOrder = new Intl.Collator("tr", {numeric:true,sensitivity:"base"});
function sortView(matches) {
  const field=$("sort").value, sign=$("direction").value==="asc"?1:-1;
  function value([c,i]) {
    const a=currentTake(c), st=a?.stats;
    switch(field) {
      case "speaker": return c.speaker;
      case "start": return c.start;
      case "length": return c.end-c.start;
      case "model": return a?.model_score;
      case "human": return a?.rating;
      case "jury": return juryFor(c,a)?.rank_score;
      case "technical": return a?.technical;
      case "takes": return c.candidates.length;
      case "overlap": return st?.overlap_ms;
      case "in": case "out": {
        const side=field==="in"?"start":"end";
        const delta=st?.["source_"+side+"_delta_ms"]??st?.[side+"_delta_ms"];
        return delta==null?null:Math.abs(delta);
      }
      default:return i;
    }
  }
  const entries=matches.map(row=>({row,value:value(row)}));
  return entries.sort(({row:[,i],value:a},{row:[,j],value:b})=>{
    if(a==null||b==null)return Number(a==null)-Number(b==null)||i-j;
    return sign*(typeof a==="string"?turkishOrder.compare(a,b):a-b)||i-j;
  }).map(item=>item.row);
}

function bindSort() {
  function update(){page=0;lines()}
  $("sort").onchange=()=>{
    $("direction").value=["in","out","overlap","takes","length"].includes($("sort").value)?"desc":"asc";
    update();
  };
  $("direction").onchange=update;
  $("resetSort").onclick=()=>{$("sort").value="original";$("direction").value="asc";update()};
}

// Merge newly indexed recordings into a local draft without replacing feedback or selection.
function mergeArchive(project,archive) {
  if(project.project_id!==archive.project_id)return 0;
  project.source_language ||= archive.source_language;
  const indexed=new Map(archive.cues.map(c=>[c.cue_id,c]));
  let added=0;
  for(const c of project.cues){
    const original=indexed.get(c.cue_id);
    if(!original)continue;
    c.source??=original.source;
    c.candidates??=[];
    const ids=new Set(c.candidates.map(a=>a.take_id));
    for(const a of original.candidates){
      if(!ids.has(a.take_id)&&c.candidates.length<200){
        c.candidates.push(a);added++;
      }
    }
  }
  return added;
}

function compareTakes(parent,c,index,edit) {
  const active=currentTake(c);
  if(!c.source&&!c.candidates.length&&!c.take)return;
  const block=elem("section","compare");
  block.setAttribute("aria-label","Replik "+(index+1)+" sesleri");
  const choices=elem("div","clips");
  const files=[];
  function add(key,title,candidate=null,cls=""){
    const entry={key,title,candidate};
    const btn=button(choices,"▶ "+title,()=>play(entry),cls);
    btn.title="Dinle · "+title;
    btn.setAttribute("aria-pressed","false");
    entry.btn=btn;files.push(entry);
  }
  if(c.source)add(c.source,p.source_language==="en"?"EN · Orijinal":"Orijinal",null,"sourceButton");
  else caption(choices,"Orijinal ses eklenmemiş");
  if(c.take&&!c.candidates.some(a=>a.audio===c.take))add(c.take,"Kendi kaydım");
  for(const [n,a] of c.candidates.entries()){
    const matched=a.recipe?.imported==="candidate"&&c.candidates.some(x=>
      x.recipe?.imported==="processed"&&x.recipe.prior&&x.recipe.prior===a.recipe.prior);
    const label=(a===active?"✓ ":"")+"Aday "+(n+1)+" · "+a.provider+
      (a.model_score==null?"":" · "+a.model_score)+(matched?" · Aynı ayar":"")+(a.rejected?" · Red":"");
    add(a.audio,label,a,a===active?"chosen":"");
  }
  block.append(choices);
  let displayed=files.find(item=>item.candidate&&item.candidate===active)||files.find(item=>item.candidate)||files[0];
  const player=listen(block,displayed.key,"Dinle");
  const link=player.parentElement.querySelector("a");
  const info=elem("div","takeInfo");
  const details=caption(info,"");
  const open=button(info,"Adayı incele",()=>edit(displayed.candidate));
  block.append(info);parent.append(block);
  function select(entry){
    displayed=entry;
    for(const f of files)f.btn.setAttribute("aria-pressed",String(f===entry));
    const a=entry.candidate;
    const label=a?[
      a===active?"Mikste seçili":"Önizleme",
      a.recipe?.imported==="processed"?"İşlenmiş ses":"",
      a.recipe?.prior||"Tur "+a.round,
      a.rating==null?"":"Puanım "+a.rating,
      a.text!==c.text?a.text:"",
      a.note
    ].filter(Boolean).join(" · "):entry.title;
    details.textContent=label;open.hidden=!a;
    player.setAttribute("aria-label",entry.title+" · Replik "+(index+1));
    link.href=player.src;link.download=c.cue_id+"-"+(a?.take_id|| (entry.key===c.source?"original":"recording"))+".wav";
  }
  async function play(entry){
    if(displayed===entry&&!player.paused){player.pause();return}
    if(displayed!==entry){player.pause();player.src="/api/takes/"+entry.key;select(entry)}
    try{await player.play()}catch(e){if(e.name!=="AbortError")notify("Ses açılamadı. Yerel arşivi kontrol et.")}
  }
  player.onended=()=>{
    const a=displayed.candidate;
    if(a&&!a.heard){a.heard=true;persist()}
  };
  select(displayed);
}
