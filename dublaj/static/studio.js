"use strict";
const $ = id => document.getElementById(id);
const blank = () => ({title:"Yeni proje",version:1,project_id:crypto.randomUUID(),provider:"hybrid",voice:"default",tagged:false,
  profiles:{default:{mode:"design"}},max_speed:1.15,cues:[]});
const EXAMPLE_TEXTS=[
  "İskeledeki son ışığı görüyor musun?",
  "Evet, bizi bekliyorlar.",
  "Öyleyse bu gece yola çıkıyoruz."
];
const makeExample = () => ({...blank(),title:"Gece seferi",cues:[
  {start:0,end:2500,speaker:"Deniz",text:EXAMPLE_TEXTS[0],style:"curious"},
  {start:2900,end:4700,speaker:"Ekin",text:EXAMPLE_TEXTS[1],style:"calm"},
  {start:5200,end:7600,speaker:"Deniz",text:EXAMPLE_TEXTS[2],style:"excited"}]});
function isExampleProject(proj){
  if(!proj||proj.title!=="Gece seferi"||!Array.isArray(proj.cues)||proj.cues.length!==3)return false;
  if(proj.scene_mix||proj.cues.some(c=>c.candidates?.length||c.source||c.take||c.locked))return false;
  return proj.cues.every((c,i)=>c.text===EXAMPLE_TEXTS[i]);
}
const tabId=crypto.randomUUID();
const draftChannel=typeof BroadcastChannel==="function"?new BroadcastChannel("dublaj-studio-draft"):null;
let cfg, page=0, before, toast, shown="", current="", timer, rev=0;
let knownRevision=0, draftConflict=null, remoteNotice=false;
const DRAFT_KEY=pid=>(cfg?.inspect?"inspect_draft:":"draft:")+pid;
function parseStoredDraft(raw){
  if(!raw)return null;
  try{
    const obj=JSON.parse(raw);
    if(obj&&obj.version===2)return obj;
    if(obj&&obj.savedId)return {version:2,project_id:obj.savedId,revision:0,tab_id:"",storage:"server",savedId:obj.savedId};
    if(obj&&typeof obj==="object"&&"title" in obj)return {version:2,project_id:obj.project_id||"",revision:0,tab_id:"",storage:"local",project:obj};
  }catch{}
  return null;
}
function readRecovery(){
  try{const arr=JSON.parse(localStorage.getItem("draft_recovery")||"[]");return Array.isArray(arr)?arr:[]}
  catch{return []}
}
function pushRecovery(proj,reason){
  if(!proj||!Array.isArray(proj.cues)||!proj.cues.length)return;
  const list=readRecovery();
  const entry={id:crypto.randomUUID(),reason,saved_at:new Date().toISOString(),project_id:proj.project_id,title:proj.title,count:proj.cues.length,project:proj};
  const next=[entry,...list].slice(0,8);
  while(next.length){
    try{localStorage.setItem("draft_recovery",JSON.stringify(next));return}
    catch{next.pop()}
  }
}
function loadInitialLocal(){
  const root=parseStoredDraft(localStorage.getItem("draft"));
  if(!root)return {project:makeExample(),revision:0,savedId:null};
  if(root.active_id){
    const sub=parseStoredDraft(localStorage.getItem("draft:"+root.active_id));
    if(sub){
      if(sub.storage==="server"||sub.savedId)return {project:makeExample(),revision:sub.revision||0,savedId:sub.savedId||sub.project_id};
      if(sub.project)return {project:sub.project,revision:sub.revision||0,savedId:null};
    }
  }
  if(root.storage==="server"||root.savedId)return {project:makeExample(),revision:root.revision||0,savedId:root.savedId||root.project_id};
  if(root.project)return {project:root.project,revision:root.revision||0,savedId:null};
  return {project:makeExample(),revision:0,savedId:null};
}
const initialLoad=loadInitialLocal();
let p=initialLoad.project;
knownRevision=initialLoad.revision;
const messageNode=$("message");
const notify=text=>{(document.querySelector("dialog[open]")||document.body).append(messageNode);clearTimeout(toast);messageNode.textContent=text;messageNode.hidden=false;toast=setTimeout(()=>messageNode.hidden=true,6000)};
window.addEventListener("unhandledrejection",e=>{e.preventDefault();notify(e.reason?.message||String(e.reason))});
async function api(path,body,allowed=0,refs=false,extraHeaders={}){
 const headers=body===undefined?{}:{"Content-Type":"application/json","X-Max-Calls":String(allowed),"X-Allow-Reference":String(refs),...extraHeaders};
 const res=await fetch("/api/"+path,body===undefined?{}:{method:"POST",headers,body:JSON.stringify(body)});
 if(!res.ok){
   let detail="İşlem başarısız.";
   try{
     const data=await res.json();
     detail=Array.isArray(data.detail)?data.detail[0].loc.slice(1).join(" · ")+" "+data.detail[0].msg:(data.detail||detail);
   }catch{}
   const err=new Error(detail);err.status=res.status;throw err;
 }
 return ["csv","feedback"].includes(path)?res.text():res.json();
}
function updateDraftNotice(){
 const box=$("draftNotice");if(!box)return;
 box.replaceChildren();
 if(draftConflict){
   box.hidden=false;
   const h=elem("b");h.textContent="Çakışma · Başka bir sekme bu projeyi güncelledi (değişikliklerin ezilmedi)";box.append(h);
   const desc=elem("p");desc.textContent="Bu sekmedeki düzenlemeler kurtarma geçmişine alındı. Hangi sürümle devam etmek istediğini seç.";box.append(desc);
   const bar=elem("div","bar2");box.append(bar);
   button(bar,"Diğer sekmeyi yükle",async()=>{
     pushRecovery(structuredClone(p),"Çakışma (bu sekme)");
     const remote=draftConflict.remote;
     let next=remote.project;
     if(!next&&(remote.savedId||remote.project_id)){
       const res=await fetch("/api/draft/"+(remote.savedId||remote.project_id));
       if(res.ok){next=await res.json();knownRevision=Number(res.headers.get("X-Draft-Revision")||remote.revision||0)}
     }else knownRevision=remote.revision||0;
     draftConflict=null;remoteNotice=false;
     if(next){p=next;page=0;refresh();notify("Diğer sekmedeki güncel sürüm yüklendi. Kendi kopyan kurtarma geçmişinde.")}
   },"accent");
   button(bar,"Bu sekmeyi koru ve kaydet",async()=>{
     const remote=draftConflict.remote;
     if(remote?.project)pushRecovery(remote.project,"Çakışma (diğer sekme)");
     knownRevision=Math.max(knownRevision,remote?.revision||0);
     draftConflict=null;remoteNotice=false;
     await saveDraft(true);updateDraftNotice();notify("Bu sekmedeki sürüm kaydedildi. Diğer kopya kurtarma geçmişinde.");
   });
   button(bar,"Bu kopyayı JSON indir",()=>save(JSON.stringify(p,null,2),"cakisma-kopyasi.json"));
   return;
 }
 if(remoteNotice){
   box.hidden=false;
   const h=elem("b");h.textContent="Başka sekmede güncelleme algılandı";box.append(h);
   const desc=elem("p");desc.textContent="Aynı proje başka bir sekmede kaydedildi. Düzenleme yaparsan çakışma koruması devreye girer.";box.append(desc);
   const bar=elem("div","bar2");box.append(bar);
   button(bar,"Güncel sürümü yükle",async()=>{
     const stored=parseStoredDraft(localStorage.getItem(DRAFT_KEY(p.project_id)));
     let next=stored?.project;
     if(!next&&stored?.savedId){
       const res=await fetch("/api/draft/"+stored.savedId);
       if(res.ok){next=await res.json();knownRevision=Number(res.headers.get("X-Draft-Revision")||stored.revision||0)}
     }else if(stored)knownRevision=stored.revision||0;
     remoteNotice=false;
     if(next){p=next;page=0;refresh();notify("Diğer sekmedeki güncel taslak yüklendi.")}
     updateDraftNotice();
   },"accent");
   return;
 }
 if(!cfg?.inspect&&p.cues.length===0){
   box.hidden=false;
   const h=elem("b");h.textContent="Boş taslak · Dışa aktarma veya sürüm için en az 1 replik gerekli";box.append(h);
   const bar=elem("div","bar2");box.append(bar);
   button(bar,"＋ İlk repliği ekle",()=>$("add").click(),"accent");
   button(bar,"↑ SRT / CSV içe aktar",()=>$("import").click());
   return;
 }
 if(!cfg?.inspect&&isExampleProject(p)){
   box.hidden=false;
   const h=elem("b");h.textContent="Örnek proje · Gece seferi (başlangıç alıştırması)";box.append(h);
   const desc=elem("p");desc.textContent="Model kurmadan güvenli ilk 3 repliklik CSV alıştırmasını AI Rehberi ile izleyebilir veya yeni boş projeye geçebilirsin.";box.append(desc);
   const bar=elem("div","bar2");box.append(bar);
   button(bar,"İlk dersi aç (AI Rehberi)",()=>showGuide("start"),"accent");
   button(bar,"Örnekten çık · Yeni proje",()=>$("clear").click());
   return;
 }
 box.hidden=true;
}
let savedRev=0, saving=false, pendingForce=false;
async function saveDraft(force=false){
 if(saving){if(force)pendingForce=true;return}
 saving=true;
 try{
   while(savedRev!==rev||force||pendingForce){
     if(pendingForce){force=true;pendingForce=false}
     const snapshot=rev, project=p;
     if(!project.project_id)project.project_id=crypto.randomUUID();
     const key=DRAFT_KEY(project.project_id);
     const stored=parseStoredDraft(localStorage.getItem(key));
     if(!force&&stored&&stored.revision>knownRevision&&stored.tab_id&&stored.tab_id!==tabId){
       pushRecovery(structuredClone(project),"Çakışma kopyası");
       if(!cfg?.inspect&&project.cues.length)api("versions",{project,label:"Çakışma kopyası"}).catch(()=>{});
       draftConflict={remote:stored,local:structuredClone(project)};
       $("saved").textContent="Çakışma · Kaydedilmedi (başka sekme güncelledi)";
       updateDraftNotice();
       return;
     }
     const nextRev=Math.max(knownRevision,stored?.revision||0)+1;
     const envelope={version:2,project_id:project.project_id,revision:nextRev,tab_id:tabId,saved_at:new Date().toISOString(),storage:"local",project};
     let local=true, finalRev=nextRev;
     try{
       localStorage.setItem(key,JSON.stringify(envelope));
       if(!cfg?.inspect)localStorage.setItem("draft",JSON.stringify({version:2,active_id:project.project_id,project_id:project.project_id,revision:nextRev,tab_id:tabId}));
     }catch{
       local=false;
       const res=await fetch("/api/draft",{
         method:"POST",
         headers:{
           "Content-Type":"application/json",
           "X-Draft-Base-Revision":String(knownRevision),
           "X-Draft-Tab":tabId,
           ...(force?{"X-Draft-Force":"true"}:{})
         },
         body:JSON.stringify(project)
       });
       if(res.status===409){
         const data=await res.json();
         pushRecovery(structuredClone(project),"Çakışma kopyası");
         if(!cfg?.inspect&&project.cues.length)api("versions",{project,label:"Çakışma kopyası"}).catch(()=>{});
         draftConflict={remote:{version:2,project_id:project.project_id,revision:data.server_revision,storage:"server",savedId:project.project_id,project:data.server_project},local:structuredClone(project)};
         $("saved").textContent="Çakışma · Kaydedilmedi (başka sekme güncelledi)";
         updateDraftNotice();
         return;
       }
       if(!res.ok)throw Error("Sunucuya taslak kaydedilemedi.");
       const data=await res.json();
       finalRev=data.revision??nextRev;
       const ptr={version:2,project_id:project.project_id,revision:finalRev,tab_id:tabId,saved_at:new Date().toISOString(),storage:"server",savedId:project.project_id};
       if(snapshot===rev){
         try{
           localStorage.setItem(key,JSON.stringify(ptr));
           if(!cfg?.inspect)localStorage.setItem("draft",JSON.stringify({version:2,active_id:project.project_id,project_id:project.project_id,revision:finalRev,tab_id:tabId,savedId:project.project_id}));
         }catch{}
       }
     }
     knownRevision=finalRev;
     savedRev=snapshot;
     force=false;
     draftConflict=null;remoteNotice=false;
     if(draftChannel)try{draftChannel.postMessage({project_id:project.project_id,revision:finalRev,tab_id:tabId,inspect:!!cfg?.inspect})}catch{}
     $("saved").textContent=project.cues.length===0?"Boş taslak kayıtlı · Dışa aktarma için replik ekle":(local?"Taslak bu cihazda kayıtlı":"Yerel arşive kaydedildi");
     updateDraftNotice();
   }
 }catch{$("saved").textContent="Kayıt başarısız · JSON indir"}
 finally{saving=false}
}
function handleRemoteUpdate(msg){
 if(!msg||msg.tab_id===tabId||msg.project_id!==p?.project_id)return;
 if(!!msg.inspect!==!!cfg?.inspect)return;
 if(msg.revision>knownRevision){
   remoteNotice=true;
   if(savedRev!==rev){
     const stored=parseStoredDraft(localStorage.getItem(DRAFT_KEY(p.project_id)));
     if(stored)draftConflict={remote:stored,local:structuredClone(p)};
     $("saved").textContent="Çakışma · Başka sekme güncelledi";
   }else{
     $("saved").textContent="Başka sekmede güncellendi";
   }
   updateDraftNotice();
 }
}
if(draftChannel)draftChannel.onmessage=e=>handleRemoteUpdate(e.data);
window.addEventListener("storage",e=>{
 if(!e.key||!e.newValue||!p?.project_id)return;
 if(e.key===DRAFT_KEY(p.project_id)){
   const stored=parseStoredDraft(e.newValue);
   if(stored)handleRemoteUpdate({project_id:stored.project_id,revision:stored.revision,tab_id:stored.tab_id,inspect:!!cfg?.inspect});
 }
});
function persist(){
 rev++;clearTimeout(timer);
 $("saved").textContent=draftConflict?"Çakışma · Kaydedilmedi":"Kaydediliyor…";
 updateDraftNotice();
 timer=setTimeout(()=>saveDraft(),250);
}
document.addEventListener("visibilitychange",()=>{if(document.hidden&&savedRev!==rev)saveDraft()});
window.addEventListener("beforeunload",e=>{
 if(draftConflict||savedRev!==rev){saveDraft();if(draftConflict||savedRev!==rev){e.preventDefault();e.returnValue=""}}
});
function backup(){before=structuredClone(p);$("undo").disabled=false}
function trackUndo(el){
 let armed=true;
 el.addEventListener("focus",()=>{armed=true});
 return ()=>{if(armed){backup();armed=false}};
}
function replace(next,{clearUndo=false}={}){if(clearUndo){before=null;$("undo").disabled=true}else backup();p=next;draftConflict=null;remoteNotice=false;const stored=next?.project_id?parseStoredDraft(localStorage.getItem(DRAFT_KEY(next.project_id))):null;knownRevision=stored?.revision||0;page=0;$("filter").value="all";$("search").value="";refresh()}
async function safeReplace(next,reason="Proje değiştirmeden önce",{skipProtect=false}={}){
 const switchingProject=!p||!next||p.project_id!==next.project_id;
 if(!skipProtect&&p&&p.cues.length>0&&!isExampleProject(p)){
   pushRecovery(structuredClone(p),reason);
   if(!cfg?.inspect){
     try{await api("versions",{project:p,label:reason})}
     catch(e){
       notify("Mevcut taslak korunamadığı için geçiş durduruldu: "+e.message+" Önce eksik alanı düzelt veya Projeyi indir ile sakla.");
       return false;
     }
   }
 }
 replace(next,{clearUndo:switchingProject});
 await saveDraft(true);
 return true;
}
$("undo").onclick=()=>{if(before){p=before;before=null;$("undo").disabled=true;refresh()}};
window.onresize=timeline;
const elem=(tag,cls)=>{let el=document.createElement(tag);if(cls)el.className=cls;return el};
function lines(){
 quality.update();
 const q=$("search").value.toLocaleLowerCase("tr");
 const matches=sortView(p.cues.map((c,i)=>[c,i]).filter(([c])=>matchesFilter(c,q)));
 $("matches").textContent=matches.length+" / "+p.cues.length+" replik";
 document.querySelectorAll("#lines audio").forEach(a=>a.pause());

 const n=Math.max(1,Math.ceil(matches.length/30));page=Math.min(Math.max(0,page),n-1);
 selection(matches,page);
 $("prev").disabled=page===0;$("next").disabled=page===n-1;$("pages").textContent=(page+1)+" / "+n;
 const list=$("lines");list.replaceChildren();
 for(const [cue,i] of matches.slice(page*30,page*30+30)){
   const card=elem("div","cue"),id=elem("b"),body=elem("div"),times=elem("div","times");
   card.dataset.cue=cue.cue_id;id.textContent=String(i+1).padStart(2,"0");card.append(id,body);body.append(times);
   for(const [k,name] of [["speaker","Konuşan"],["start","Başlangıç · sn"],["end","Bitiş · sn"],["voice","Ses / profil"]]){
     const label=elem("label"),input=elem("input");label.textContent=name;label.append(input);times.append(label);
     const time=k==="start"||k==="end";
     if(time){input.type="number";input.step=".001";input.min="0"}
     if(k==="voice"){input.setAttribute("list","voices");input.placeholder=p.voice}
     input.value=time?(cue[k]/1000).toFixed(3):cue[k]||"";
     const armField=trackUndo(input);
     input.disabled=!!cue.locked;input.oninput=()=>{armField();cue[k]=time?Math.round(input.value*1000):k==="voice"?input.value||null:input.value;quality.update();timeline();persist()};
   }
   const del=elem("button");del.textContent="×";del.title="Repliği sil";
   del.disabled=!!cue.locked;del.onclick=()=>{backup();p.cues.splice(i,1);lines();persist()};times.append(del);
   const text=elem("textarea");text.rows=2;text.value=cue.text;text.placeholder="Replik veya yazım notu";text.setAttribute("aria-label","Replik "+(i+1));
   const armText=trackUndo(text);
   text.disabled=!!cue.locked;text.oninput=()=>{
     armText();
     cue.text=text.value;
     const sel=currentTake(cue);
     if(sel&&sel.text!==cue.text){
       const pos=text.selectionStart;
       cue.selected=null;
       lines();
       const el=document.querySelector(`[data-cue="${cue.cue_id}"] textarea`);
       if(el){el.focus();if(pos!=null)el.setSelectionRange(pos,pos)}
     }else{
       quality.update();
     }
     persist();
   };body.append(text);
   if(["hybrid","vox"].includes(p.provider)&&p.tagged){
     const tag=elem("input","tag");tag.placeholder="Üslup etiketi · ör. calm, slightly slower";tag.value=cue.style||"";
     const armTag=trackUndo(tag);
     tag.disabled=!!cue.locked;tag.oninput=()=>{armTag();cue.style=tag.value;persist()};body.append(tag);
   }
   reviewCard(cue,i,body,id,card);list.append(card);
 }
 if(!matches.length)list.textContent="Gösterilecek replik yok.";
 timeline();
}
$("search").oninput=()=>{page=0;lines()};
$("prev").onclick=()=>{page--;lines()};$("next").onclick=()=>{page++;lines()};
$("add").onclick=()=>{
 backup();const start=p.cues.length?p.cues.at(-1).end+200:0;
 p.cues.push({start,end:start+2000,speaker:p.cues.at(-1)?.speaker||"Anlatıcı",text:""});
 syncFields();$("sort").value="original";$("direction").value="asc";$("filter").value="all";$("search").value="";page=Math.floor((p.cues.length-1)/30);lines();persist();$("lines").lastChild.querySelector("textarea").focus();
};
$("clear").onclick=async()=>{await safeReplace(blank(),"Yeni projeden önce")};
const armTitle=trackUndo($("title"));
$("title").oninput=e=>{armTitle();p.title=e.target.value;persist()};
$("speed").oninput=e=>{p.max_speed=+e.target.value;$("speedval").textContent=p.max_speed.toFixed(2)+"×";persist()};
const options=(id,values)=>$(id).replaceChildren(...values.map(v=>new Option(v,v)));
function profile(){
 const x=p.profiles[p.voice];$("mode").value=x.mode;
 $("refs").hidden=x.mode==="design";$("refblock").hidden=!["both","voice"].includes(x.mode);
 $("promptblock").hidden=!["both","prompt"].includes(x.mode);
 $("transcript").value=x.transcript||"";
 for(const id of ["reference","prompt"]){
   $(id).value="";$(id==="reference"?"refstate":"promptstate").textContent=x[id]?"Bağlı · "+x[id].slice(0,10):"";
 }
}
function settings(){
 const hybrid=p.provider==="hybrid",vox=p.provider==="vox"||hybrid,piper=p.provider==="piper";
 $("hybrid").hidden=!hybrid;
 $("gateway").value=p.s3_gateway;$("s3Model").value=p.s3_model;
 $("s3Voice").value=p.s3_voice||"";$("s3Prompt").checked=!!p.s3_prompt;
 $("s3Use").hidden=p.s3_gateway!=="openrouter";$("s3VoiceLabel").hidden=!!p.s3_prompt&&p.s3_gateway==="openrouter";
 $("provider").value=p.provider;$("voxpane").hidden=!vox;$("other").hidden=vox;
 $("tagged").checked=p.tagged;
 if(vox){
   if(!Object.hasOwn(p.profiles,p.voice))p.profiles[p.voice]={mode:"design"};
   options("profile",Object.keys(p.profiles));$("profile").value=p.voice;profile();
 }else $("voice").value=p.voice;
 options("voices",vox?Object.keys(p.profiles):piper?cfg.piper:[cfg.default_voice]);
 const ok=hybrid?cfg.vox&&cfg[p.s3_gateway]:piper?cfg.piper.includes(p.voice):cfg[p.provider];$("cloud").hidden=vox||piper;$("model").value=p.model||"";
 $("render").disabled=cfg.inspect;
 $("ready").textContent=cfg.inspect?"Arşiv incelemesi":ok?"● Yapılandırıldı":"○ Kurulum gerekli";
 if(hybrid){
   $("ready").textContent="Vox "+(cfg.vox?"✓":"○")+" · S3 "+(cfg[p.s3_gateway]?"✓":"○");
   $("setup").textContent="Üretim planı hangi satırın dışarı gönderileceğini gösterir. Model ve ücret koşullarını hesabında doğrula.";
   return
 }
 $("setup").textContent=cfg.inspect?"Dinle, puanla ve notlarını proje olarak kaydet. Bu modda üretim kapalı.":ok?(vox||piper?"Sesler bu cihazda üretilir.":"API gönderimleri önizleme sonrasında başlar."):(vox||piper?"Yerel modeli kurulum menüsünden seç. Kayıtlı sesleri inceleyebilir ve miksleyebilirsin.":p.provider==="api"?"DUBLAJ_TTS_URL ayarla.":"DUBLAJ_"+p.provider.toUpperCase()+"_KEY ayarla.");
}
function refresh(shouldPersist=true){
 syncFields();sessionFields();sceneControls();
 $("title").value=p.title;$("speed").value=p.max_speed;$("speedval").textContent=p.max_speed.toFixed(2)+"×";
 settings();lines();updateDraftNotice();if(shouldPersist)persist();
 else $("saved").textContent=p.cues.length===0?"Boş taslak · Dışa aktarma için replik ekle":(knownRevision?"Taslak bu cihazda kayıtlı":"Yerel çalışma alanı");
}
$("provider").onchange=e=>{
 backup();const prev=p.provider;p.provider=e.target.value;p.model="";p.s3_prompt=false;
 if(["hybrid","vox"].includes(prev)&&["hybrid","vox"].includes(p.provider)){refresh();return}
 p.voice=["hybrid","vox"].includes(p.provider)?"default":p.provider==="piper"?cfg.piper[0]||"tr_TR-dfki-medium":p.provider==="api"?cfg.default_voice:"";
 for(const c of p.cues)if(!c.locked)c.voice=null;
 refresh();notify("Motor değişti. Repliklere varsayılan ses atandı.");
};
$("profile").onchange=e=>{p.voice=e.target.value;refresh()};
$("newprofile").onclick=()=>{
 const key=$("newname").value.trim();
 if(!/^[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}$/.test(key)||Object.hasOwn(p.profiles,key))return notify("Benzersiz kısa bir ad seç. A–Z, 0–9, - ve _ kullanabilirsin.");
 backup();p.profiles[key]={mode:"design"};p.voice=key;$("newname").value="";refresh();
};
$("mode").onchange=e=>{p.profiles[p.voice].mode=e.target.value;profile();persist()};
$("transcript").oninput=e=>{p.profiles[p.voice].transcript=e.target.value;persist()};
$("tagged").onchange=e=>{p.tagged=e.target.checked;lines();persist()};
$("voice").onchange=e=>{p.voice=e.target.value;refresh()};
for(const id of ["prompt","reference"])$(id).onchange=async e=>{
 const f=e.target.files[0],x=p.profiles[p.voice];if(!f)return;
 if(f.size>12000000)return notify("WAV dosyası en fazla 12 MB olabilir.");
 const reader=new FileReader();reader.onload=async()=>{
   const data=await api("references",{wav:reader.result.split(",")[1],offset_ms:Math.round(+$("offset").value*1000),length_ms:Math.round(+$("length").value*1000)});
   x[id]=data.id;persist();if(["vox","hybrid"].includes(p.provider))profile();notify(data.ms+" ms kaydedildi. Örnek dökümünü bu süreyle eşleştir.");
 };reader.readAsDataURL(f);
};
function save(content,name){
 const a=elem("a");a.href=URL.createObjectURL(new Blob([content],{type:"application/octet-stream"}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
}
$("save").onclick=async()=>{
 if(!p.cues.length)return notify("Boş taslak dışa aktarılamaz. Önce ＋ Replik ekle veya ↑ İçe aktar kullan.");
 save(JSON.stringify(await api("validate",p),null,2),"project.json");
};
$("feedback").onclick=async()=>{
 if(!p.cues.length)return notify("Notları dışa aktarmak için önce en az bir replik ekle veya içe aktar.");
 save(await api("feedback",p),"ozel-notlar.csv");
};
$("csv").onclick=async()=>{
 if(!p.cues.length)return notify("CSV indirmek için önce en az bir replik ekle veya içe aktar.");
 save(await api("csv",p),"dialogue.csv");
};
$("import").onclick=()=>$("input").click();
$("input").onchange=async e=>{
 const file=e.target.files[0];if(!file)return;e.target.value="";
 if(file.size>120000000)throw Error("Dosya 120 MB sınırını aşıyor.");
 const text=await file.text(),format=file.name.split(".").at(-1).toLowerCase();
 if(format==="json"){
   const validated=await api("validate",JSON.parse(text));
   await safeReplace(validated,"JSON içe aktarmadan önce");
   return;
 }
 const cues=await api("import",{text,format});
 const fresh={...blank(),project_id:crypto.randomUUID(),title:file.name.replace(/\.[^.]+$/,"")||"Yeni proje",cues};
 await safeReplace(fresh,"İçe aktarmadan önce");
};
$("merge").onclick=async()=>{const cues=await api("turns",p);notify((p.cues.length-cues.length)+" replik birleştirildi.");replace({...p,cues})};
$("translate").onclick=async()=>{
 const count=p.cues.filter(c=>!c.locked&&!c.take).length;
 if(!count)return notify("Düzenlenebilecek satır yok.");
 if(!confirm(count+" replik yapılandırılmış metin modeline gönderilecek. En fazla "+Math.ceil(count/20)+" çağrı yapılacak. Devam edilsin mi?"))return;
 const start=rev;$("translate").disabled=true;
 try{
   const next=await api("translate",{project:p,target:$("target").value,task:$("task").value});
   if(rev!==start){save(JSON.stringify(next,null,2),"metin.json");notify("Düzenleme yaptığın için sonuç ayrı kaydedildi.");return}
   replace(next);
 }finally{$("translate").disabled=false}
};
const states={queued:"Sırada",running:"Üretiliyor",stopping:"Durduruluyor",cancelled:"İptal edildi",failed:"Hata",done:"Tamamlandı"};
let busy=false;
async function jobs(){
 if(busy)return;busy=true;
 try{
 const rows=await api("jobs");
 $("empty").hidden=!!rows.length;$("history").hidden=!rows.length;
 if(!rows.length)return;
 const job=rows.find(x=>x.id===current)||rows[0];current=job.id;
 const key=rows.map(x=>x.id+x.state).join();
 if($("job").dataset.key!==key){
  $("job").dataset.key=key;
  $("job").replaceChildren(...rows.map(x=>new Option((x.phase?"Jüri · "+phaseNames[x.phase]+" · ":"")+x.title+" · "+states[x.state]+" · "+x.id.slice(0,5),x.id)));
 }
 $("job").value=current;
 $("progress").max=job.total;$("progress").value=job.done;
 $("status").textContent=states[job.state]+" "+job.done+"/"+job.total;$("error").textContent=job.error;
 if(job.phase&&job.state==="running"&&job.done<job.total)$("status").textContent=juryStages[job.done]+" · "+(job.done+1)+"/"+job.total;
 $("action").hidden=["done","stopping"].includes(job.state);
 const retry=["failed","cancelled"].includes(job.state);
 $("action").textContent=retry?"Yeniden dene":"İptal";
 $("action").onclick=async()=>{
   let allowed=0,refs=false,allowMissing=false;
   if(retry&&!job.phase){
     const spec=await api("jobs/"+job.id+"/project");
     const details=await api("plan",spec);
     allowed=details.remote_calls;
     const skippable=(details.asset_issues||[]).filter(x=>!x.blocking);
     if(skippable.length){
       allowMissing=confirm("Eksik veya bozuk ses/video dosyaları ("+skippable.length+") var. Eksik replikleri atlayarak devam edilsin mi?");
       if(!allowMissing)return;
     }
     if(details.reference_calls){
       refs=confirm("Tekrarda örnek ses ve dökümü OpenRouter’a gönderilsin mi?");
       if(!refs)return;
     }
     if(allowed&&!confirm("Tekrar denendiğinde "+spec.provider+" için en fazla "+allowed+" yeni çağrı yapılabilir. Ücret doğabilir. Devam edilsin mi?"))return;
   }
   await api("jobs/"+job.id+"/"+(retry?"retry":"cancel"),{},allowed,refs,allowMissing?{"X-Allow-Missing":"true"}:{});await jobs()
 };
 const base="jobs/"+job.id+"/";
 $("restore").onclick=async()=>{
   const loaded=await api(base+(job.state==="done"?"result/project":"project"));
   await safeReplace(loaded,"İş sonucu açmadan önce");
 };
 if(job.state!=="done"||shown!==current){$("juryHistory").hidden=true;$("results").hidden=true;$("mix").pause();$("videoMix").pause();$("videoMix").hidden=true;$("downloadVideo").hidden=true;shown=""}
 if(job.state==="done"&&shown!==current){
   const result=await api(base+"report.json");
   if(current!==job.id)return;
   if(job.phase){
    showJuryReport(result,base);shown=current;return;
   }
   if(pendingJob?.id===job.id){
     const submitted=pendingJob;pendingJob=null;
     const completed=await api(base+"result/project");
     if(submitted.rev===rev&&submitted.project_id===p.project_id){
      if(submitted.only)for(const [i,c] of completed.cues.entries())if(c.cue_id!==submitted.only)c.marked=p.cues[i].marked;
      await safeReplace(completed,"İş sonucu açmadan önce",{skipProtect:true});notify("Adaylar hazır. Repliklerden dinleyebilirsin.")}
     else notify("Taslağını korudum. Yeni adayları İşler → Projeyi aç ile ayrı incele.");
   }if(current!==job.id)return;
   const videoFile=result.scene?.video_file;
   if(videoFile){
     $("videoMix").src="/api/"+base+videoFile;$("videoMix").hidden=false;
     $("downloadVideo").href="/api/"+base+videoFile;$("downloadVideo").download=videoFile;$("downloadVideo").hidden=false;
   }else{
     $("videoMix").pause();$("videoMix").hidden=true;$("downloadVideo").hidden=true;
   }
   $("mix").src="/api/"+base+"mix.wav";$("download").href="/api/"+base+"bundle.zip";
   $("review").textContent=result.review+" replik incelenecek · "+result.clipped_samples+" kırpılmış örnek";
   if(result.scene){
     const inOrd=(result.scene.input_order||[]).join(" / ");
     const outOrd=(result.scene.output_order||[]).join(" / ");
     const orderInfo=outOrd&&outOrd!==inOrd?" · Ayrı kanallar "+inOrd+" · Çok kanallı WAV "+outOrd:" · ZIP içinde "+inOrd;
     $("review").textContent+=" · Stereo önizleme"+orderInfo+" · Uzama "+result.scene.extra_ms+" ms"+(videoFile?" · Dublajlı video hazır ("+videoFile+")":result.scene.video_missing?" · Video kaynağı eksik olduğu için yalnız ses üretildi":"");
   }
   $("warnings").replaceChildren(...result.cues.filter(r=>r.review).map(r=>{
     const el=elem("button");el.onclick=()=>{const t=Math.max(0,(r.mix_voice_start_ms??r.start_ms??0)/1000-.2);const player=videoFile?$("videoMix"):$("mix");player.currentTime=t;player.play()};
   if(result.scene&&!r.missing){
    el.textContent="#"+r.index+" "+(r.channel||"")+" · "+[r.ambiguous_channel?"Kanal belirsiz":"",r.channel_muted?"Kanal sessiz":"",r.silent?"Sessiz kaynak":"",r.mix_clamped?"Başlangıç sınırı":"",r.mix_overrun_ms?"Taşma "+r.mix_overrun_ms+" ms":"",r.mix_overlap_ms?"Çakışma "+r.mix_overlap_ms+" ms":""].filter(Boolean).join(" · ");
    if(el.textContent.endsWith("· "))el.textContent+="Zamanlamayı dinle";
    return el;
   }
   el.textContent=r.missing?"#"+r.index+" kayıt bekliyor":"#"+r.index+" başlangıç "+r.start_delta_ms+" ms · bitiş "+r.end_delta_ms+" ms · çakışma "+r.overlap_ms+" ms";return el;
   }));
   $("results").hidden=false;shown=current;
 }
 }finally{busy=false}
}
$("job").onchange=e=>{current=e.target.value;jobs()};
$("render").onclick=()=>preview("fill");
$("remix").onclick=()=>preview("mix");
$("nextRound").onclick=()=>preview("next");
$("bulk").onclick=()=>preview("marked");
$("filter").onchange=()=>{page=0;lines()};
$("model").oninput=e=>{p.model=e.target.value;persist()};
$("cancelPlan").onclick=()=>$("plan").close();
$("update").onclick=()=>$("patch").click();
$("patch").onchange=async e=>{
 const f=e.target.files[0];e.target.value="";if(!f)return;
 const result=await api("merge-csv",{project:p,text:await f.text()});
 const preview=(result.diff||[]).slice(0,5).map(d=>d.cue_id+": "+d.before.slice(0,40)+" → "+d.after.slice(0,40)).join("\n");
 const extra=(result.diff||[]).length>5?"\n… (+"+((result.diff||[]).length-5)+" satır daha)":"";
 const msg=result.changed.length+" çeviri güncellenecek. "+result.skipped.length+" kilitli veya kayıtlı satır korunacak."+(preview?"\n\n"+preview+extra:"");
 if(confirm(msg))replace(result.project)
};
$("gateway").onchange=e=>{p.s3_gateway=e.target.value;p.s3_prompt=false;p.s3_voice=null;p.s3_model=p.s3_gateway==="fish"?"s3-pro-free":"fish-audio/s3-pro:free";for(const c of p.cues)if(!c.locked)c.s3_voice=null;refresh()};
$("s3Model").oninput=e=>{p.s3_model=e.target.value;persist()};
$("s3Voice").oninput=e=>{p.s3_voice=e.target.value||null;persist()};
$("s3Prompt").onchange=e=>{p.s3_prompt=e.target.checked;settings();persist()};
async function loadServerDraft(pid){
 const res=await fetch("/api/draft/"+encodeURIComponent(pid));
 if(!res.ok)return null;
 return {project:await res.json(),revision:Number(res.headers.get("X-Draft-Revision")||0)};
}
async function loadInspectDraft(pid){
 const scoped=parseStoredDraft(localStorage.getItem("inspect_draft:"+pid));
 if(scoped){
   if(scoped.storage==="server"||scoped.savedId){
     const srv=await loadServerDraft(scoped.savedId||pid);
     if(srv)return srv;
   }else if(scoped.project&&scoped.project.project_id===pid){
     return {project:scoped.project,revision:scoped.revision||0};
   }
 }
 // Backwards compatibility with legacy unscoped draft ONLY when project_id matches.
 const legacy=parseStoredDraft(localStorage.getItem("draft"));
 if(legacy){
   if((legacy.storage==="server"||legacy.savedId)&&(legacy.savedId===pid||legacy.project_id===pid)){
     const srv=await loadServerDraft(pid);
     if(srv&&srv.project.project_id===pid)return srv;
   }else if(legacy.project&&legacy.project.project_id===pid){
     return {project:legacy.project,revision:legacy.revision||0};
   }
 }
 return null;
}
async function init(){
 bindSort();cfg=await api("config");bindDesk();bindTools();bindWorkspace();$("sceneLink").hidden=!cfg.scenes;
 $("aiGuide").hidden=false;$("aiGuide").onclick=()=>showGuide();
 if(cfg.inspect){
   const archive=await api("archive");
   const saved=await loadInspectDraft(archive.project_id);
   if(!saved){
     p=archive;knownRevision=0;
   }else{
     p=saved.project;knownRevision=saved.revision;
     const added=mergeArchive(p,archive);
     if(added)notify(added+" eski aday eklendi. Taslaktaki seçimler ve notlar korundu.");
   }
   $("archive").hidden=false;
   $("archive").onclick=async()=>{if(confirm("Arşivin ilk kopyası açılsın mı? Kaydetmediğin değişiklikleri önce indir."))await safeReplace(await api("archive"),"Arşiv sıfırlanmadan önce")};
   for(const id of ["remix","nextRound","bulk","render","translate","reference","prompt"])$(id).disabled=true;
   $("workers").parentElement.parentElement.hidden=true;
   $("translate").closest("details").hidden=true;
   $("provider").closest(".card").hidden=true;
   $("bulk").hidden=true;
   $("timeline").parentElement.querySelector("b").textContent="İnceleme sırası · Arşiv";
   $("archive").title="İlk açılan arşiv kopyasına dön";
   refresh(false);return
 }
 if(initialLoad.savedId){
   const srv=await loadServerDraft(initialLoad.savedId);
   if(srv){p=srv.project;knownRevision=srv.revision}
 }
 $("juryPanel").hidden=false;bindJury();
 $("workers").textContent=cfg.workers+" yerel işçi";
 $("llmInfo").textContent=cfg.translate?"Çıktıyı geri alabilirsin. Süreler ve konuşmacılar korunur.":"Yerel veya uzak bir model için DUBLAJ_LLM_URL ve DUBLAJ_LLM_MODEL ayarla.";
 $("translate").disabled=!cfg.translate;refresh(false);await jobs();setInterval(()=>jobs().catch(()=>{$("status").textContent="Sunucuya erişilemiyor"}),2200);
}
init();
$("scoresOut").onclick=()=>{
 const rows=["cue_id,take_id,sha256,score"];
 for(const c of p.cues)for(const a of c.candidates)rows.push([c.cue_id,a.take_id,a.audio,a.model_score??""].join(","));
 save(rows.join("\r\n"),"puanlar.csv")
};
$("scoresIn").onclick=()=>$("scoresFile").click();
$("scoresFile").onchange=async e=>{
 const f=e.target.files[0];e.target.value="";if(!f)return;
 const result=await api("scores",{project:p,text:await f.text()});
 if(confirm(result.changed+" aday için model değerlendirmesi kaydedilsin mi?"))replace(result.project)
};
