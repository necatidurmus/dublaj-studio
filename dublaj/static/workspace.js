"use strict";
function hasCastSample(ch){return !!(ch.original||ch.profile.mode!=="design"&&(ch.profile.reference||ch.profile.prompt))}
function workField(parent,text,tag="input",value=""){
 const line=elem("label"),field=elem(tag);
 line.textContent=text;line.append(field);parent.append(line);field.value=value;return field;
}
function workToggle(parent,text,checked=false){
 const line=elem("label","row check"),field=elem("input");
 field.type="checkbox";field.checked=checked;line.append(field,text);parent.append(line);return field;
}
function workGroup(parent,cls="module"){
 const block=elem("div",cls);parent.append(block);return block;
}
function workDialog(title){
 const panel=utilityPanel(title),initial=rev;
 const check=()=>{if(initial!==rev)throw Error("Taslak değişti. Pencereyi kapatıp yeniden aç.")};
 const run=async fn=>{
  check();panel.waiting("İşleniyor…");
  try{await fn()}finally{panel.waiting("")}
 };
 return {...panel,run,check};
}
async function projectDialog(){
 const {d,content,run,check}=workDialog("Projeler ve sürümler");
 const block=workGroup(content);
 toolText(block,p.title+" · "+p.cues.length+" replik");
 const note=workField(block,"Sürüm notu");note.maxLength=120;note.placeholder="Örn. İlk jüri sonrası";
 const toolbar=workGroup(block,"bar2");
 const store=label=>{
  if(!p.cues.length)throw Error("Boş taslak için sürüm alınamaz. Önce en az bir replik ekle veya SRT/CSV içe aktar.");
  return api("versions",{project:p,label});
 };
 button(toolbar,"Sürüm kaydet",()=>run(async()=>{
  await store(note.value);note.value="";await load();notify("Yerel sürüm kaydedildi.");
 }),"primary");
 const copy=project=>({...project,title:(project.title.slice(0,110)+" · Kopya"),project_id:crypto.randomUUID()});
 button(toolbar,"Kopya oluştur",()=>run(async()=>{
  if(!p.cues.length)throw Error("Boş taslağın kopyası alınamaz. Önce en az bir replik ekle.");
  const next=copy(p);await store("Kopyalamadan önce");await api("versions",{project:next,label:"İlk kopya"});
  check();d.close();replace(next);await saveDraft(true);
 }));
 caption(block,"Sürümler ses dosyalarına bu cihazda bağlanır. Başka cihaza taşımak için özel proje paketini kullan.");
 const transfer=workGroup(content);
 toolText(transfer,"Özel proje paketi · ZIP");
 const refKeys=new Set(Object.values(p.profiles||{}).flatMap(pr=>[pr.reference,pr.prompt]).filter(Boolean));
 const takeKeys=new Set(p.cues.flatMap(c=>[c.source,c.take,...(c.candidates||[]).flatMap(a=>[a.raw,a.audio])]).filter(Boolean));
 const noteCount=p.cues.reduce((n,c)=>n+(c.candidates||[]).filter(a=>a.note).length,0)+(p.session?.common_note?1:0);
 const sceneCount=p.scene_mix?p.scene_mix.tracks.length:0;
 caption(transfer,"Paket özeti: "+p.cues.length+" replik · "+takeKeys.size+" ses kaydı · "+refKeys.size+" ses referansı · "+sceneCount+" sahne kanalı · "+noteCount+" not."+(p.scene_mix?.video?" Video kaynağı ("+p.scene_mix.video.ext.slice(1).toUpperCase()+") boyut nedeniyle bu cihazda tutulur.":""));
 caption(transfer,"Tüm adaylar, özgün sesler, sahne kanalları, referanslar ve notlar dahildir. Paketi herkese açık paylaşma.");
 const io=workGroup(transfer,"bar2"),file=elem("input");file.type="file";file.accept=".zip";file.hidden=true;io.append(file);
 button(io,"Seslerle indir",()=>run(async()=>{
  if(!p.cues.length)throw Error("Boş taslak paketlenemez. Önce en az bir replik ekle veya içe aktar.");
  const res=await fetch("/api/pack",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(p)});
  if(!res.ok){const issue=await res.json();throw Error(typeof issue.detail==="string"?issue.detail:"Önce projeyi ve ses bağlantılarını kontrol et.")}
  save(await res.blob(),"project-private.zip");
 }));
 button(io,"Paketi aç",()=>file.click());
 file.onchange=()=>run(async()=>{
  if(!file.files.length)return;
  const body=new FormData();body.append("archive",file.files[0]);file.value="";
  const res=await fetch("/api/unpack",{method:"POST",headers:{"X-Studio-Upload":"1"},body});
  const data=await res.json();
  if(!res.ok)throw Error(typeof data.detail==="string"?data.detail:"Özel proje paketi okunamadı.");
  check();
  if(await safeReplace(data,"Paket açmadan önce")){d.close();notify("Özel proje paketi açıldı.")}
 });
 const carry=workGroup(content);
 toolText(carry,"Önceki sürümden ayar aktar (isteğe bağlı)");
 caption(carry,"Yeni projeler temiz başlar. İstersen kayıtlı bir sürümden yalnızca seçtiğin bölümleri aktarabilirsin.");
 const carrySource=workField(carry,"Kaynak sürüm","select");
 const carryProfiles=workToggle(carry,"Ses profilleri ve referansları",false);
 const carryEngine=workToggle(carry,"Motor ve hizmet ayarları (örnek paylaşımı hariç)",false);
 const carryRules=workToggle(carry,"Oturum kuralları (ortak not hariç)",false);
 button(carry,"Seçilen ayarları aktar",()=>run(async()=>{
  if(!carrySource.value)throw Error("Önce bir kaynak sürüm seç.");
  if(!carryProfiles.checked&&!carryEngine.checked&&!carryRules.checked)throw Error("Aktarılacak en az bir ayar grubu seç.");
  const src=await api("versions/"+carrySource.value);
  check();backup();
  if(carryProfiles.checked){p.profiles=structuredClone(src.profiles||{default:{mode:"design"}});p.voice=src.voice||"default"}
  if(carryEngine.checked){p.provider=src.provider;p.model=src.model||"";p.s3_gateway=src.s3_gateway;p.s3_model=src.s3_model;p.s3_voice=src.s3_voice;p.s3_prompt=false;p.tagged=!!src.tagged}
  if(carryRules.checked&&src.session){p.session={...structuredClone(src.session),common_note:"",mode:"fill"}}
  d.close();refresh();notify("Seçilen ayarlar projeye aktarıldı.");
 }));
 const recovery=readRecovery();
 if(recovery.length){
  const recBox=workGroup(content);
  toolText(recBox,"Tarayıcı kurtarma geçmişi ("+recovery.length+")");
  for(const item of recovery.slice(0,5)){
   const row=workGroup(recBox,"deskHead");
   toolText(row,(item.title||"Taslak")+" · "+item.count+" replik · "+item.reason);
   button(row,"Geri yükle",()=>run(async()=>{
    check();
    if(await safeReplace(structuredClone(item.project),"Kurtarma kopyası açmadan önce")){d.close();notify("Kurtarma kopyası yüklendi.")}
   }),"right");
  }
 }
 const search=workField(content,"Geçmişte ara");search.type="search";
 const list=workGroup(content,"");let history=[],limit=20;
 function draw(){
  list.replaceChildren();
  carrySource.replaceChildren(new Option("Sürüm seç…",""),...history.map(v=>new Option(v.title+(v.label?" · "+v.label:""),v.id)));
  const term=search.value.toLocaleLowerCase("tr");
  const matches=history.filter(v=>[v.title,v.label,v.project_id].join(" ").toLocaleLowerCase("tr").includes(term));
  if(!matches.length)toolText(list,"Kayıtlı sürüm bulunamadı.");
  for(const v of matches.slice(0,limit)){
   const row=workGroup(list),head=workGroup(row,"deskHead");
   toolText(head,v.title+" · "+v.project_id.slice(0,7));
   caption(row,new Date(v.saved).toLocaleString("tr-TR")+" · "+v.approved+"/"+v.total+" onaylı");
   if(v.label)toolText(row,v.label);
   const open=duplicate=>run(async()=>{
    const project=await api("versions/"+v.id);
    check();
    if(await safeReplace(duplicate?copy(project):project,"Sürüm açmadan önce"))d.close();
   });
   button(head,"Aç",()=>open(false),"right");button(head,"Kopyasını aç",()=>open(true));
  }
  if(limit<matches.length)button(list,"Daha fazla göster",()=>{limit+=20;draw()});
 }
 async function load(){history=await api("versions");draw()}
 search.oninput=()=>{limit=20;draw()};await run(load);
}
async function characterDialog(){
 const {d,content,run,check}=workDialog("Karakter kütüphanesi");
 d.onclose=()=>d.querySelectorAll("audio").forEach(a=>a.pause());
 if(!["vox","hybrid"].includes(p.provider)){
  toolText(content,"Karakter atamak için önce Vox veya karma motoru seç.");return;
 }
 const box=workGroup(content),top=workGroup(box,"row");
 const name=workField(top,"Karakter adı"),aliases=workField(top,"Diğer adlar · virgülle ayır");
 name.maxLength=80;
 const fields=workGroup(box,"row");
 const profile=workField(fields,"Vox profili","select");
 for(const key of Object.keys(p.profiles))profile.add(new Option(key,key));
 profile.value=p.voice;
 const s3=workField(fields,"S3 sesi · "+p.s3_gateway,"input",p.s3_voice||"");
 const sample=workField(box,"Tanıma örneği · özgün konuşmacı","select");
 sample.add(new Option("Profildeki ses örneğini kullan",""));
 const byId=new Map(p.cues.map((c,i)=>[c.cue_id,{c,i}]));
 const examples=p.cues.filter(c=>c.source);
 let batch=0;
 const hint=workGroup(box,"");
 function sources(){
  for(const c of examples.slice(batch,batch+100)){
   sample.add(new Option("#"+(byId.get(c.cue_id).i+1)+" · "+c.speaker+" · "+(c.source_text||c.text).slice(0,60),c.cue_id));
  }
  batch+=100;more.hidden=batch>=examples.length;
 }
 const more=button(box,"100 örnek daha",sources);sources();
 sample.onchange=()=>{
  hint.replaceChildren();const c=byId.get(sample.value)?.c;
  if(c){listen(hint,c.source,"Özgün");if(!name.value)name.value=c.speaker}
 };
 const panel=workGroup(content,""),results=workGroup(content,"");
 let bank={},selected=null;
 button(box,"Kartı kaydet",()=>run(async()=>{
  if(!name.value.trim())throw Error("Bir karakter adı gir.");
  const item=await api("characters",{name:name.value.trim(),aliases:aliases.value.split(",").map(v=>v.trim()).filter(Boolean),
   original:byId.get(sample.value)?.c.source||null,profile:p.profiles[profile.value],s3_voice:s3.value.trim()||null,gateway:p.s3_gateway});
  selected.add(item.id);name.value=aliases.value=sample.value="";hint.replaceChildren();
  await load();notify("Kart bu cihazdaki kütüphaneye kaydedildi.");
 }));
 caption(box,"Tanıma için tek kişinin konuştuğu temiz bir kesit seç. Dublajda Vox profili ve ilgili sağlayıcının S3 sesi kullanılır.");
 async function load(){
  bank=await api("characters");panel.replaceChildren();results.replaceChildren();
  const entries=Object.entries(bank);
  selected??=new Set(Object.keys(bank).slice(0,100));
  if(!entries.length){toolText(panel,"İlk karakter kartını kaydederek başla.");return}
  const toggles=workGroup(panel,"bar2"),cards=workGroup(panel,"castCards");
  const checkboxes=new Map();
  function chooseAll(withAudio,clear){
   selected.clear();
   for(const [key,toggle] of checkboxes){
    const ch=bank[key];
    toggle.checked=!clear&&selected.size<100&&(!withAudio||hasCastSample(ch));
    if(toggle.checked)selected.add(key);
   }
   reset();
  }
  button(toggles,"Tüm kartlar",()=>chooseAll(false,false));
  button(toggles,"Örneği olanlar",()=>chooseAll(true,false));
  button(toggles,"Temizle",()=>chooseAll(false,true));
  function reset(){results.replaceChildren()}
  for(const [k,ch] of entries){
   const card=workGroup(cards,"module"),toggle=workToggle(card,ch.name+" · "+k.slice(0,6),selected.has(k));
   checkboxes.set(k,toggle);
   toggle.onchange=()=>{if(toggle.checked)selected.add(k);else selected.delete(k);reset()};
   caption(card,[...ch.aliases,ch.profile.mode,ch.original?"Özgün örnek":hasCastSample(ch)?"Profil örneği":"Ses örneği yok",ch.s3_voice&&ch.gateway+" / "+ch.s3_voice].filter(Boolean).join(" · "));
   if(ch.original)listen(card,ch.original,"Örnek");
  }
  const marked=workToggle(panel,"Yalnız işaretli replikler");marked.onchange=reset;
  toolText(panel,"Kilitli, elle ses atanmış, kayıtlı, özgün ve sessiz replikler atlanır. Ses analizi yerel jüri modellerini kullanır.");
  const controls=workGroup(panel,"bar2");
  const match=audio=>run(async()=>{
   if(!selected.size||selected.size>100)throw Error("1–100 karakter seç.");
   const ids=[...selected],scope=marked.checked;
   reset();
   const opts=audio?juryOptions():undefined;
   if(audio&&!opts.speakers.length)throw Error("Jüri panelinden en az bir konuşmacı modeli seç.");
   if(audio&&ids.some(id=>!hasCastSample(bank[id])))throw Error("Örneği olanlar düğmesini kullan veya örneksiz kartları kaldır.");
   const report=await api("cast",{project:p,characters:ids,marked:scope,audio,options:opts});
   check();
   if(scope!==marked.checked||ids.join()!==[...selected].join())throw Error("Seçim değişti. Tekrar eşleştir.");
   review(report,ids,scope);
  });
  button(controls,"Adla eşleştir",()=>match(false));
  button(controls,"Sesle analiz et",()=>match(true));
  caption(panel,"Ses modelleri · "+juryOptions().speakers.map(k=>juryNames[k]).join(", ")+" · Jüri panelinden seçilir.");
 }
 function review(report,ids,scope){
  const rows=report.rows,chosen=new Map(),strong=rows.filter(r=>r.reliable);
  const summary=workGroup(results,"module");
  toolText(summary,rows.length+" açık · "+strong.length+" güçlü öneri · "+report.skipped+" atlandı");
  if(!rows.length)return;
  const actions=workGroup(summary,"bar2");
  const pick=()=>{for(const r of strong)chosen.set(r.cue_id,r.character);show()};
  button(actions,"Güçlü önerileri seç",pick);
  button(actions,"Seçimleri temizle",()=>{chosen.clear();show()});
  const apply=button(actions,"",()=>run(async()=>{
   const choices=Object.fromEntries(chosen);
   if(!Object.keys(choices).length)throw Error("Önce önerileri seç.");
   const next=await api("assign",{project:p,choices,marked:scope});
   check();await api("versions",{project:p,label:"Karakter atamasından önce"});
   check();d.close();replace(next);notify(Object.keys(choices).length+" repliğe karakter atandı.");
  }),"primary");
  const only=workToggle(summary,"Yalnız kararsız ve eşleşmeyenler");
  let start=0;only.onchange=()=>{start=0;show()};
  const list=workGroup(results,"");
  function count(){apply.textContent=chosen.size+" atamayı uygula"}
  function show(){
   list.replaceChildren();count();
   const filtered=only.checked?rows.filter(r=>!r.reliable):rows;
   const nav=workGroup(list,"deskHead");
   if(start)button(nav,"Önceki",()=>{start-=20;show()});
   caption(nav,filtered.length?(start+1)+"–"+Math.min(start+20,filtered.length)+" / "+filtered.length:"Kayıt yok");
   if(start+20<filtered.length)button(nav,"Sonraki",()=>{start+=20;show()});
   for(const r of filtered.slice(start,start+20)){
    const {c,i}=byId.get(r.cue_id),row=workGroup(list),head=workGroup(row,"row");
    toolText(head,"#"+(i+1)+" · "+c.speaker+" · "+c.text.slice(0,100));
    const select=workField(head,"Atama","select");select.add(new Option("Değiştirme",""));
    for(const k of ids)select.add(new Option(bank[k].name+" · "+k.slice(0,6),k));
    select.value=chosen.get(r.cue_id)||"";
    select.onchange=()=>{if(select.value)chosen.set(r.cue_id,select.value);else chosen.delete(r.cue_id);count()};
    caption(row,[r.character&&"Öneri "+bank[r.character].name+" · "+r.character.slice(0,6),r.reason,r.score!=null&&"Benzerlik "+r.score,r.rival&&"İkinci "+bank[r.rival].name+" · Fark "+r.margin].filter(Boolean).join(" · "));
    if(c.source)listen(row,c.source,"Özgün");
   }
  }
  show();summary.scrollIntoView({block:"nearest"});
 }
 await run(load);
}
function bindWorkspace(){
 if(cfg.inspect)return;
 $("projectsPanel").hidden=$("castPanel").hidden=false;
 $("projectsPanel").onclick=projectDialog;$("castPanel").onclick=characterDialog;
}
