"use strict";
const $ = id => document.getElementById(id);
const track=$("track"), alt=$("alternative");
const textOrder=new Intl.Collator("tr",{numeric:true,sensitivity:"base"});
const lower=s=>s.toLocaleLowerCase("tr");
const key=(scene,turn="",candidate=null)=>JSON.stringify([scene,turn,candidate]);
const reviews=new Map(),pending=new Map(),cards=new Map(),sceneButtons=new Map();
let library,scene,turn,variant,mode="scene",view=[],lang="tr",segment=null,playing=null;
let timer,writing=false,frame=0,loaded="",pendingSeek=null;
const stamps={new:"Bekliyor",review:"Düzeltme",approved:"Onaylı"};
function clock(t){
  const ms=Math.round(t*1000);
  return String(Math.floor(ms/60000)).padStart(2,"0")+":"+String(Math.floor(ms/1000)%60).padStart(2,"0")+"."+String(Math.floor(ms%1000/10)).padStart(2,"0");
}
function node(parent,tag,text,cls=""){
  const e=document.createElement(tag);e.className=cls;e.textContent=text;parent.append(e);return e;
}
function action(parent,name,fn,cls=""){
  const b=node(parent,"button",name,cls);b.onclick=fn;return b;
}
function warn(text){$("warning").textContent=text}
function field(s=scene,t=null,a=null){
  return reviews.get(key(s.key,t?.id,a?.audio))||{scene:s.key,turn:t?.id||"",candidate:a?.audio||null,status:"new",rating:null,note:"",at:null};
}
function current(){
  return field(scene,mode==="scene"?null:turn,mode==="take"?variant:null);
}
function has(s,t,flag){
  const check=r=>flag==="notes"?!!r.note.trim():r.status===flag;
  return check(field(s,t))||t.alternatives.some(a=>check(field(s,t,a)));
}
function summary(s){
  const r=field(s),issues=s.turns.filter(t=>has(s,t,"review")).length;
  return [clock(s.duration).slice(0,-3),s.turns.length+" replik",stamps[r.status],issues?issues+" işaretli":"",r.rating!=null?r.rating+"/100":""].filter(Boolean).join(" · ");
}
function updateFlag(t){
  const card=cards.get(t.id);
  if(!card)return;
  const r=field(scene,t),b=card.querySelector(".statusText");
  const flagged=has(scene,t,"review");
  b.textContent=[flagged?"Düzeltme":stamps[r.status],r.rating!=null?"Puanım "+r.rating:"",has(scene,t,"notes")?"Not var":""].filter(Boolean).join(" · ");
  b.className="statusText "+(flagged?"flag":r.status);
}
function progress(){
  const done=scene.turns.filter(t=>field(scene,t).status==="approved").length;
  $("progress").textContent=done+" / "+scene.turns.length+" replik onaylı";
}
function change(patch){
  const r={...current(),...patch};
  const id=key(r.scene,r.turn,r.candidate);
  reviews.set(id,r);pending.set(id,r);
  $("saved").textContent="Kaydediliyor…";
  clearTimeout(timer);timer=setTimeout(flush,260);
  const btn=sceneButtons.get(scene.key);
  if(btn)btn.querySelector("small").textContent=summary(scene);
  if(turn)updateFlag(turn);
  progress();
}
async function flush(){
  if(writing)return;
  writing=true;
  try{
    while(pending.size){
      const [id,r]=pending.entries().next().value;
      const res=await fetch("/api/scenes/review",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(r),keepalive:true});
      if(!res.ok)throw Error("Kayıt başarısız");
      if(pending.get(id)===r)pending.delete(id);
    }
    $("saved").textContent="Yerelde kayıtlı";$("retry").hidden=true;
  }catch{
    $("saved").textContent="Kaydedilemedi · Notlarını indir";$("retry").hidden=false;
  }finally{writing=false}
}
window.addEventListener("beforeunload",e=>{if(pending.size){e.preventDefault();e.returnValue=""}});
document.addEventListener("visibilitychange",()=>{if(document.hidden)flush()});
$("retry").onclick=flush;
$("export").onclick=()=>{
  const content=JSON.stringify({library:library.library,reviews:[...reviews.values()]},null,2);
  const a=document.createElement("a");a.download="sahne-notlari.json";
  a.href=URL.createObjectURL(new Blob([content],{type:"application/json"}));a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),4000);
};
function showPin(){
  const at=current().at;
  $("unpin").hidden=$("jump").hidden=at==null;
  $("jump").textContent=at==null?"":"▶ "+clock(at);
}
function focusReview(next){
  mode=next;
  const r=current();
  $("state").value=r.status;$("score").value=r.rating??"";$("note").value=r.note;
  $("sceneFeedback").setAttribute("aria-pressed",String(mode==="scene"));
  $("turnFeedback").disabled=!turn;
  $("turnFeedback").setAttribute("aria-pressed",String(mode==="turn"));
  $("takeFeedback").hidden=!variant;
  $("takeFeedback").setAttribute("aria-pressed",String(mode==="take"));
  $("subject").textContent=mode==="scene"?"Tam sahne":clock(turn.start)+" · "+turn.speaker+(mode==="take"?" · "+variant.label:"");
  $("comparison").hidden=mode!=="take";
  if(mode!=="take")alt.pause();
  for(const [id,card] of cards){
    card.classList.toggle("focus",mode!=="scene"&&turn?.id===id);
    for(const b of card.querySelectorAll("[data-clip]"))b.setAttribute("aria-pressed",String(mode==="take"&&id===turn.id&&b.dataset.clip===variant.audio));
  }
  showPin();
}
$("state").onchange=e=>change({status:e.target.value});
$("score").oninput=e=>{
  const input=e.target;
  if(input.validity.valid)change({rating:input.value===""?null:input.valueAsNumber});
};
$("score").onchange=e=>{if(!e.target.validity.valid){e.target.value=current().rating??"";warn("Puan 0 ile 100 arasında bir tam sayı olmalı.")}};
$("note").oninput=e=>change({note:e.target.value});
$("pin").onclick=()=>{change({at:Math.min(scene.duration,Number(track.currentTime.toFixed(3)))});showPin()};
$("unpin").onclick=()=>{change({at:null});showPin()};
$("jump").onclick=()=>play(lang,current().at,null);
$("sceneFeedback").onclick=()=>focusReview("scene");
$("turnFeedback").onclick=()=>focusReview("turn");
$("takeFeedback").onclick=()=>focusReview("take");
function revealNotes(){
  const box=document.querySelector(".notes");
  const edge=getComputedStyle(document.querySelector(".deck")).position==="sticky"?document.querySelector(".deck").getBoundingClientRect().height:0;
  const rect=box.getBoundingClientRect();
  if(rect.top<edge||rect.bottom>innerHeight)window.scrollBy({top:rect.top-edge-10,behavior:"smooth"});
}
function refreshPlaying(){
  const sec=track.currentTime;
  const line=scene.turns.find(t=>sec>=t.start&&sec<t.end);
  if(playing!==line){
    if(playing)cards.get(playing.id)?.classList.remove("playing");
    playing=line;
    if(line)cards.get(line.id)?.classList.add("playing");
    $("now").textContent=line?line.speaker+" · "+line[lang]:"Sahne · "+lang.toUpperCase();
  }
}
function checkEnd(){
  if(segment&&track.currentTime>=segment.end){
    if($("loop").checked){track.currentTime=segment.start}
    else {track.pause();segment=null;$("continue").hidden=true}
  }
  refreshPlaying();
}
function ticking(){
  cancelAnimationFrame(frame);
  if(!track.paused&&segment){
    checkEnd();
    if(!track.paused)frame=requestAnimationFrame(ticking);
  }
}
track.onplay=()=>{alt.pause();ticking()};
track.ontimeupdate=checkEnd;
track.onpause=()=>cancelAnimationFrame(frame);
track.onended=()=>{if(segment&&$("loop").checked)play(lang,segment.start,segment)};
track.onerror=()=>warn("Sahne sesi okunamadı. Yerel MP3 arşivini kontrol et.");
alt.onplay=()=>track.pause();
alt.onerror=()=>{if(alt.hasAttribute("src"))warn("Bu adayın yerel kaydı bulunamadı.")};
async function startAudio(audio){
  try{await audio.play()}catch(e){if(e.name!=="AbortError")warn("Ses açılamadı. Oynatıcıdan tekrar başlatabilirsin.")}
}
function seekReady(){
  if(pendingSeek===null||track.readyState===0)return;
  track.currentTime=Math.min(pendingSeek,Number.isFinite(track.duration)?track.duration:scene.duration);
  pendingSeek=null;
}
track.onloadedmetadata=seekReady;
function play(language,at,clip,autoplay=true){
  alt.pause();warn("");lang=language;segment=clip;
  $("continue").hidden=!clip;
  $("en").setAttribute("aria-pressed",String(lang==="en"));
  $("tr").setAttribute("aria-pressed",String(lang==="tr"));
  const digest=scene[lang];
  if(loaded!==digest){
    track.pause();loaded=digest;track.src="/api/scenes/audio/"+digest;
  }
  if(playing)cards.get(playing.id)?.classList.remove("playing");
  playing=null;pendingSeek=Math.max(0,at);seekReady();
  if(autoplay)startAudio(track);
  ticking();
}
for(const language of ["en","tr"]){
  $(language).onclick=()=>play(language,pendingSeek??track.currentTime,segment);
}
$("full").onclick=()=>play(lang,0,null);
$("continue").onclick=()=>play(lang,pendingSeek??track.currentTime,null);
$("locate").onclick=()=>{
  const t=playing||scene.turns.find(t=>t.start>=track.currentTime)||scene.turns.at(-1);
  if(!t)return;
  if(!cards.has(t.id)){$("words").value="";$("lineFilter").value="";drawLines()}
  cards.get(t.id)?.scrollIntoView({block:"center",behavior:"smooth"});
};
function playLine(t,language){
  turn=t;variant=null;focusReview("turn");play(language,t.start,t);
}
function playAlternative(t,a){
  turn=t;variant=a;track.pause();segment=null;$("continue").hidden=true;warn("");
  $("variant").textContent=[a.label,a.score!=null?"Arşiv puanı "+a.score:"",a.text].filter(Boolean).join(" · ");
  focusReview("take");
  alt.src="/api/takes/"+a.audio;startAudio(alt);
}
function drawLines(){
  const list=$("turns"),filter=$("lineFilter").value,q=lower($("words").value.trim());
  const rows=scene.turns.filter(t=>{
    if(filter==="alternatives"&&!t.alternatives.length)return false;
    if(filter==="unrated"&&field(scene,t).rating!=null)return false;
    if((filter==="review"||filter==="notes")&&!has(scene,t,filter))return false;
    return !q||lower([t.id,t.speaker,t.en,t.tr,field(scene,t).note,...t.alternatives.map(a=>a.text)].join(" ")).includes(q);
  });
  const order=$("lineOrder").value;
  if(order==="speaker")rows.sort((a,b)=>textOrder.compare(a.speaker,b.speaker));
  if(order==="rating")rows.sort((a,b)=>(field(scene,a).rating??Infinity)-(field(scene,b).rating??Infinity));
  if(order==="score")rows.sort((a,b)=>(a.score??Infinity)-(b.score??Infinity));
  if(order==="alternates")rows.sort((a,b)=>b.alternatives.length-a.alternatives.length);
  $("count").textContent=rows.length+" / "+scene.turns.length;
  cards.clear();list.replaceChildren();
  if(!rows.length)node(list,"p","Bu filtreye uyan replik yok.");
  for(const t of rows){
    const card=node(list,"article","","turn");cards.set(t.id,card);
    card.classList.toggle("playing",playing===t);
    card.classList.toggle("focus",mode!=="scene"&&turn===t);
    const meta=node(card,"div","","row");
    node(meta,"b",t.speaker);node(meta,"small",clock(t.start)+" – "+clock(t.end));
    if(t.score!=null)node(meta,"small","Arşiv puanı "+t.score);
    node(meta,"small","","statusText");updateFlag(t);
    node(card,"p",t.en,"original");node(card,"p",t.tr);
    const controls=node(card,"div","","bar2");
    action(controls,"▶ EN · Orijinal",()=>playLine(t,"en"),"english");
    action(controls,"▶ TR · Dublaj",()=>playLine(t,"tr"),"accent");
    action(controls,"Sahnede dinle",()=>{turn=t;variant=null;focusReview("turn");play(lang,Math.max(0,t.start-1.5),null)});
    action(controls,"Not ve puan",()=>{turn=t;variant=null;focusReview("turn");revealNotes()},"right");
    if(!t.alternatives.length)continue;
    const choices=node(card,"div","","clips");
    node(choices,"small",t.alternatives.length+" aday");
    for(const [i,a] of t.alternatives.entries()){
      const b=action(choices,"▶ "+(i+1)+" · "+a.label+(a.score==null?"":" · "+a.score),()=>{
        if(mode==="take"&&variant===a&&!alt.paused){alt.pause();return}
        playAlternative(t,a);
      });
      b.dataset.clip=a.audio;b.title=a.text||a.label;
      b.setAttribute("aria-pressed",String(mode==="take"&&variant===a));
    }
    action(choices,"Adayı incele",()=>{
      if(turn!==t||!variant){turn=t;variant=t.alternatives[0];alt.pause();alt.src="/api/takes/"+variant.audio}
      $("variant").textContent=[variant.label,variant.text].filter(Boolean).join(" · ");
      focusReview("take");revealNotes();
    });
  }
}
function selectScene(next){
  flush();track.pause();alt.pause();
  alt.removeAttribute("src");alt.load();
  scene=next;turn=null;variant=null;playing=undefined;
  $("words").value="";$("lineFilter").value="";
  $("chapter").textContent=scene.mission+" · "+clock(scene.duration)+" · "+scene.pick;
  $("sceneName").textContent=scene.name.replaceAll("_"," ");
  $("prior").textContent="Arşiv notu · "+scene.previous;$("prior").hidden=!scene.previous;
  const i=view.indexOf(scene);
  $("back").disabled=i<=0;$("forward").disabled=i<0||i===view.length-1;
  for(const [id,b] of sceneButtons)b.setAttribute("aria-current",String(id===scene.key));
  const selected=sceneButtons.get(scene.key);
  if(selected){
    const area=$("scenes"),rect=selected.getBoundingClientRect(),bounds=area.getBoundingClientRect();
    if(rect.top<bounds.top||rect.bottom>bounds.bottom)area.scrollTop+=rect.top-bounds.top;
    if(rect.left<bounds.left||rect.right>bounds.right)area.scrollLeft+=rect.left-bounds.left;
  }
  $("now").textContent="Tam sahne · "+lang.toUpperCase();
  focusReview("scene");progress();drawLines();play(lang,0,null,false);
  window.scrollTo(0,0);
}
function drawList(){
  const q=lower($("find").value.trim()),filter=$("status").value,mission=$("mission").value;
  const order=$("order").value;
  view=library.scenes.filter(s=>{
    if(mission&&s.mission!==mission)return false;
    const r=field(s);
    if(filter==="new"&&r.status==="approved")return false;
    if(filter==="approved"&&r.status!=="approved")return false;
    if(filter==="review"&&r.status!=="review"&&!s.turns.some(t=>has(s,t,filter)))return false;
    if(filter==="notes"&&!r.note.trim()&&!s.turns.some(t=>has(s,t,filter)))return false;
    return !q||lower([s.key,s.name.replaceAll("_"," "),s.previous,r.note,...s.turns.map(t=>[t.speaker,t.en,t.tr].join(" "))].join(" ")).includes(q);
  });
  if(order==="name")view.sort((a,b)=>textOrder.compare(a.name,b.name));
  if(order==="long")view.sort((a,b)=>b.duration-a.duration);
  if(order==="short")view.sort((a,b)=>a.duration-b.duration);
  if(order==="lines")view.sort((a,b)=>b.turns.length-a.turns.length);
  if(order==="low")view.sort((a,b)=>(field(a).rating??Infinity)-(field(b).rating??Infinity));
  $("total").textContent=view.length+" / "+library.scenes.length;
  const nav=$("scenes");nav.replaceChildren();sceneButtons.clear();
  for(const s of view){
    const button=action(nav,s.name.replaceAll("_"," "),()=>selectScene(s));
    node(button,"small",summary(s));sceneButtons.set(s.key,button);
    button.setAttribute("aria-current",String(scene===s));
  }
  $("workspace").hidden=!view.length;
  if(!view.length){
    track.pause();alt.pause();node(nav,"p","Eşleşen sahne yok.");return;
  }
  if(!view.includes(scene))selectScene(view[0]);
  else{
    $("back").disabled=view.indexOf(scene)===0;
    $("forward").disabled=view.at(-1)===scene;
  }
}
$("back").onclick=()=>selectScene(view[view.indexOf(scene)-1]);
$("forward").onclick=()=>selectScene(view[view.indexOf(scene)+1]);
$("find").oninput=drawList;
$("words").oninput=drawLines;
for(const name of ["mission","order","status"])$(name).onchange=drawList;
for(const name of ["lineOrder","lineFilter"])$(name).onchange=drawLines;
async function init(){
  const res=await fetch("/api/scenes");
  if(!res.ok)throw Error("Ara sahne dizini bağlı değil. Studio’yu sahne arşiviyle aç.");
  library=await res.json();
  for(const r of library.reviews)reviews.set(key(r.scene,r.turn,r.candidate),r);
  for(const mission of new Set(library.scenes.map(s=>s.mission)))$("mission").add(new Option(mission,mission));
  for(const s of library.scenes)s.turns.sort((a,b)=>a.start-b.start);
  $("room").hidden=false;$("export").disabled=false;drawList();$("loading").hidden=true;
}
init().catch(e=>{$("loading").textContent=e.message});
