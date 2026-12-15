"use strict";
let pendingJob=null,recorder=null;
const currentTake=c=>c.candidates?.find(a=>a.take_id===c.selected);
function juryFor(c,a){
 const j=a?.jury;
 if(!j||j.source!==c.source||j.audio!==a.audio||j.start!==c.start||j.end!==c.end||j.speaker!==c.speaker)return null;
 return JSON.stringify(j.context)===JSON.stringify([c.source_text||"",c.intensity||"auto",c.style||"",c.text])?j:null;
}
function showJury(box,c,a){
 if(!a?.jury)return;
 const j=juryFor(c,a);
 caption(box,j?"Jüri · "+j.status+"   Ön "+(j.pre_score??"—")+"   MOSS "+(j.moss_score??"—")+"   Son "+(j.rank_score??"—"):"Jüri · eski analiz");
}
function syncFields(){
 p.project_id ||=crypto.randomUUID();
 p.s3_gateway??="openrouter";p.s3_model??="fish-audio/s3-pro:free";
 p.session ||= {mode:"fill",initial:1,accept:80,metric:"technical",cap:12,total_cap:10000,common_note:"",rules:[{after:1,low:0,below:80,count:2},{after:2,low:0,below:70,count:4}]};
 for(const c of p.cues){c.cue_id ||=crypto.randomUUID();c.candidates ||= []}
}
function label(parent,text,key,value,update,type="text",attrs={}){
 const l=elem("label"),input=elem(type==="textarea"?"textarea":"input");
 if(type!=="textarea")input.type=type;
 Object.assign(input,attrs);input.value=value??"";l.textContent=text;l.append(input);parent.append(l);
 input.setAttribute("aria-label",text);input.dataset.key=key;
 input.oninput=()=>{update(type==="number"?(input.value===""?null:+input.value):input.value);persist()};
 return input;
}
function button(parent,text,fn,cls){
 const b=elem("button",cls);b.textContent=text;b.onclick=fn;parent.append(b);return b;
}
function caption(parent,text,cls){
 const el=elem("small",cls);el.textContent=text;parent.append(el);return el;
}
function sessionFields(){
 const s=p.session;
 $("reuseIdentical").checked=!!s.reuse_identical;
 $("reuseIdentical").onchange=e=>{s.reuse_identical=e.target.checked;persist()};
 for(const k of ["initial","accept","cap","total_cap","metric","common_note"]){
  $(k).value=s[k]??"";
  $(k).oninput=()=>{s[k]=$(k).type==="number"?+$(k).value:$(k).value;if(["metric","accept"].includes(k))lines();persist()};
 }
 $("rules").replaceChildren();
 for(const [i,r] of s.rules.entries()){
   const row=elem("div","rule");
   for(const key of ["after","low","below","count"]){
     const x=elem("input");x.type="number";x.min=key==="after"?1:0;x.max={after:9,low:100,below:101,count:16}[key];
     x.value=r[key];x.setAttribute("aria-label",({after:"Tur",low:"Alt sınır",below:"Üst sınır",count:"Ek aday"})[key]);
     x.oninput=()=>{r[key]=+x.value;persist()};row.append(x);
   }
   button(row,"×",()=>{s.rules.splice(i,1);sessionFields();persist()});
   $("rules").append(row);
 }
 $("ruleAdd").onclick=()=>{s.rules.push({after:1+Math.max(0,...s.rules.map(r=>r.after)),low:0,below:s.accept||80,count:1});sessionFields();persist()};
 $("saveRule").onclick=()=>{localStorage.setItem("lastSession",JSON.stringify({...s,common_note:"",mode:"fill"}));notify("Oturum profili bu tarayıcıya kaydedildi.")};
 $("loadRule").onclick=()=>{const v=localStorage.getItem("lastSession");if(!v)return notify("Kaydedilmiş profil yok.");backup();p.session=JSON.parse(v);refresh()};
}
function matchesFilter(c,q){
 const a=currentTake(c);
 const type=$("filter").value;
 return (type==="all"||({underTarget:quality.underTarget.has(c),unrated:quality.unrated.has(c),timing:quality.timing.has(c),collision:quality.collision.has(c),eliminated:quality.eliminated.has(c),channels:hasChannelIssue(c),identity:c.candidates.some(x=>["konuşmacı","konuşmacı farkı"].includes(juryFor(c,x)?.status)),alternates:c.candidates.length>1,source:!!c.source,marked:c.marked,pending:c.candidates.some(x=>!x.heard),notes:c.candidates.some(x=>x.note&&!x.resolved),low:c.candidates.some(x=>[x.technical,x.rating,x.model_score,juryFor(c,x)?.rank_score].some(v=>v!=null&&v<p.session.accept)),approved:c.locked,empty:!a})[type])
 &&[c.speaker,c.text,c.source_text,c.cue_id,...c.candidates.map(x=>[x.note,x.provider,x.text,x.recipe?.prior,x.style,x.stats?.finding,x.stats?.archive_id,...x.tags].join(" "))].join(" ").toLocaleLowerCase("tr").includes(q);
}
function picked(){
 const n=p.cues.filter(c=>c.marked).length;
 $("bulk").textContent="Seçilenleri yenile · "+n;$("bulk").disabled=cfg.inspect||!n;
}
function selection(matches,pg){
 const set=(rows,val)=>{for(const [c] of rows)c.marked=val;lines();persist()};
 $("pagePick").onclick=()=>set(matches.slice(pg*30,pg*30+30),true);
 $("allPick").onclick=()=>set(matches,true);
 $("none").onclick=()=>set(p.cues.map(c=>[c]),false);
 picked();
}
function listen(parent,key,name){
 const row=elem("div","listen"),audio=elem("audio");
 caption(row,name);audio.controls=true;audio.preload="none";audio.src="/api/takes/"+key;
 audio.addEventListener("play",()=>document.querySelectorAll("audio").forEach(other=>{if(other!==audio)other.pause()}));
 row.append(audio);const a=elem("a");a.href=audio.src;a.textContent="↓";a.download=name+".wav";a.title="WAV indir";row.append(a);parent.append(row);
 return audio;
}
function reviewCard(c,i,parent,id,card){
 const mark=elem("input");mark.type="checkbox";mark.checked=!!c.marked;mark.setAttribute("aria-label","Replik "+(i+1)+" seç");
 mark.onchange=()=>{c.marked=mark.checked;card.classList.toggle("picked",mark.checked);picked();persist()};
 id.append(mark);card.classList.toggle("picked",!!c.marked);
 if(c.source_text)caption(parent,c.source_text,"sourceText");
 const bar=elem("div","bar2");
 if(p.provider==="hybrid"&&!cfg.inspect){
    const intensity=elem("select");intensity.setAttribute("aria-label","Replik "+(i+1)+" duygu yoğunluğu");
    for(const [val,name] of [["auto","Üsluptan belirle"],["intense","Yoğun · Vox"],["calm","Sakin · S3 Pro"]])intensity.add(new Option(name,val));
    intensity.value=c.intensity||"auto";intensity.disabled=!!c.locked||!!c.take;
    intensity.onchange=()=>{c.intensity=intensity.value;persist()};bar.append(intensity)
 }
 const active=currentTake(c);
 showJury(bar,c,active);
 if(p.scene_mix)caption(bar,(c.cut_channel||"?")+" → "+(c.output_channel||c.cut_channel||"?")+(hasChannelIssue(c)?" · Kanalı kontrol et":""),hasChannelIssue(c)?"alert":"");
 const desc=c.locked?"✓ Onaylı":c.take?"Kendi kaydım":active?c.candidates.length+" aday":"Ses bekliyor";
 caption(bar,desc,c.locked?"mint":"");
 if(active?.stats?.finding)caption(bar,active.stats.archive_id+" · "+active.stats.finding+" · "+active.stats.source_start_delta_ms+" / "+active.stats.source_end_delta_ms+" ms","mint");
 if(active&&!active.stats?.finding){
   const st=active.stats||{}, fromSource=st.source_start_delta_ms!=null;
   const start=fromSource?st.source_start_delta_ms:st.start_delta_ms;
   const end=fromSource?st.source_end_delta_ms:st.end_delta_ms;
   if(start!=null&&end!=null)caption(bar,(fromSource?"Kaynak":"Pencere")+" · Giriş "+start+" ms · Bitiş "+end+" ms");
 }
 if(active?.stats?.overlap_ms)caption(bar,"Çakışma "+active.stats.overlap_ms+" ms");
 if(active)caption(bar,(active.technical==null?"":"Teknik "+active.technical+"  ·  ")+"Model "+(active.model_score??"—")+"  ·  Kişisel "+(active.rating??"—"));
 button(bar,"Dalga formu",()=>openDesk(i));
 button(bar,c.locked?"İncele":"Dinle ve düzenle",()=>openPanel(c,i),"right");
 parent.append(bar);
 compareTakes(parent,c,i,a=>openPanel(c,i,a));
}
function openPanel(c,i,show=null){
 if(recorder?.state==="recording")return notify("Önce mikrofon kaydını durdur.");
 document.querySelectorAll("audio").forEach(a=>a.pause());
 const d=$("inspector");
 if(!d.open)d.showModal();
 d.oncancel=e=>{if(recorder?.state==="recording"){e.preventDefault();notify("Önce mikrofon kaydını durdur.")}};
 d.onclose=()=>{if(recorder?.state==="recording")recorder.stop();d.replaceChildren();lines()};
 d.replaceChildren();
 const head=elem("div","row");
 const h=elem("h2");h.textContent="#"+(i+1)+"  ·  "+c.speaker;head.append(h);
 button(head,"Kapat",()=>{if(recorder?.state==="recording")return notify("Önce mikrofon kaydını durdur.");d.close()},"right");d.append(head);
 const text=elem("p");text.textContent=c.text;d.append(text);
 if(c.source_text)caption(d,c.source_text);
 if(p.scene_mix?.video){
  const vBox=elem("div","sub");
  const vid=elem("video","cueVideo");vid.controls=true;vid.muted=true;vid.preload="metadata";
  vid.src="/api/videos/"+p.scene_mix.video.sha256;
  const startSec=c.start/1000,endSec=c.end/1000;
  vid.addEventListener("loadedmetadata",()=>{vid.currentTime=startSec},{once:true});
  vBox.append(vid);
  button(vBox,"Sahneyi bu replikten izle",()=>{
   vid.currentTime=startSec;vid.play();
   const stopAt=()=>{if(vid.currentTime>=endSec){vid.pause();vid.removeEventListener("timeupdate",stopAt)}};
   vid.addEventListener("timeupdate",stopAt);
  });
  d.append(vBox);
 }
 if(c.source)listen(d,c.source,p.source_language==="en"?"EN · Asıl":"Kaynak");
 cueMix(d,c);
 const captures=elem("div","bar2");d.append(captures);captures.hidden=cfg.inspect;
 function loadAudio(title,key){
  const file=elem("input");file.type="file";file.accept="audio/*";file.hidden=true;
  file.onchange=async()=>{if(file.files[0])await capture(file.files[0],c,key,i)};
  captures.append(file);button(captures,title,()=>file.click()).disabled=!!c.locked
 }
 loadAudio("Kaynak ses","source");loadAudio("Kayıt ekle","take");
 const mic=button(captures,"● Mikrofon",()=>record(c,i,mic));mic.disabled=!!c.locked;
 if(c.take){
  listen(d,c.take,"Ham kayıt");
  button(captures,"Kaydı ayır",()=>{c.take=null;persist();openPanel(c,i)}).disabled=!!c.locked;
 }
 const a=show||currentTake(c)||c.candidates.at(-1);
 if(a){
  const nav=elem("div","bar2 takes");d.append(nav);
  for(const [n,x] of c.candidates.entries()){
   button(nav,(c.selected===x.take_id?"✓ ":"")+"Aday "+(n+1)+" · "+(x.rating??"—"),()=>openPanel(c,i,x),x===a?"accent":"");
  }
  const audio=listen(d,a.audio,"Aday");
  audio.onended=()=>{a.heard=true;persist()};
  const modelTag=a.recipe?.model&&a.recipe.model!==a.provider?" / "+a.recipe.model:"";
  caption(d,"Tur "+a.round+" · "+a.provider+modelTag+" · "+a.voice+" · Teknik "+(a.technical??"—")+"/100 · Model "+(a.model_score??"—"));
  showJury(d,c,a);showIdentity(d,juryFor(c,a));
  const st=a.stats;
  if(a.recipe?.imported==="candidate")caption(d,"Arşiv adayı · "+a.recipe.prior);
  else if(a.recipe?.imported)caption(d,"Arşiv · İşlenmiş klip ve eski ölçümler. Ham kayıt bu arşive dahil değil.");
  if(st.overlap_ms)caption(d,"Önceki replikle çakışma · "+st.overlap_ms+" ms");
  button(d,"Bitişi dinle",()=>{const seek=()=>{audio.currentTime=Math.max(0,audio.duration-.9);audio.play()};
    if(Number.isFinite(audio.duration))seek();else{audio.addEventListener("loadedmetadata",seek,{once:true});audio.load()}});
  caption(d,"Pencere farkı   Başlangıç "+(st.start_delta_ms??"—")+" ms · Bitiş "+(st.end_delta_ms??"—")+" ms");
  if(st.source_start_delta_ms!=null)caption(d,(st.confidence==="archive"?"Önceki rapor · Kaynağa göre giriş / bitiş   ":"Kaynak farkı (enerji tahmini)   ")+st.source_start_delta_ms+" / "+st.source_end_delta_ms+" ms");
  if(a.style)caption(d,"Kayıt üslubu · "+a.style);
  if(a.model_note)caption(d,"Model gözlemi · "+a.model_note);
  if(a.direction)caption(d,"Önceki yönlendirme · "+a.direction);
  if(a.text!==c.text)caption(d,"Bu kayıttaki metin · "+a.text);
  const feedback=elem("div","row");d.append(feedback);
  label(feedback,"Puanım · 0–100","rating",a.rating,v=>a.rating=v,"number",{min:0,max:100});
  label(feedback,"Not anı · ms","at",a.at_ms,v=>a.at_ms=v,"number",{min:0,max:300000});
  button(feedback,"Anı işaretle",()=>{a.at_ms=Math.round(audio.currentTime*1000);feedback.querySelector('[data-key=at]').value=a.at_ms;persist()});
  label(d,"Dinleme notu","note",a.note,v=>{a.note=v;a.resolved=false},"textarea",{rows:2,maxLength:2000,placeholder:"Hangi kelime veya duygu düzeltilmeli?"});
  const tags=elem("div","bar2");d.append(tags);
  for(const tag of ["Geç giriş","Erken bitiş","Telaffuz","Yapay ton","Duygu","Benzerlik"]){
   const b=button(tags,tag,()=>{if(a.tags.includes(tag))a.tags=a.tags.filter(t=>t!==tag);else a.tags.push(tag);b.classList.toggle("accent",a.tags.includes(tag));persist()},a.tags.includes(tag)?"accent":"")
  }
  const actions=elem("div","bar2");d.append(actions);
  button(actions,a.resolved?"Notu aç":"Çözüldü",()=>{a.resolved=!a.resolved;openPanel(c,i,a);persist()});
  button(actions,a.rejected?"Reddi kaldır":"Reddet",()=>{a.rejected=!a.rejected;if(a.rejected&&a.take_id===c.selected)c.selected=null;openPanel(c,i,a);persist()}).disabled=!!c.locked;
  function choose(lock){
   if(a.rejected)return notify("Önce reddi kaldır.");
   if(a.text!==c.text&&!confirm("Bu adayın önceki metni geri yüklensin mi?"))return;
   c.text=a.text;c.selected=a.take_id;c.locked=lock;c.marked=false;c.take=a.provider==="recording"?a.raw:null;
   persist();openPanel(c,i,a);
  }
  button(actions,"Mikste kullan",()=>choose(false)).disabled=!!c.locked;
  button(actions,c.locked?"Kilidi aç":"Onayla ve kilitle",()=>{if(c.locked){c.locked=false;persist();openPanel(c,i,a)}else choose(true)},"accent");
 }
 const raw=c.take||a?.raw;
 if(!cfg.inspect&&raw&&cfg.rvc.length&&!c.locked){
    const rvc=elem("details","sub");const summary=elem("summary");summary.textContent="RVC · Ses rengini değiştir";rvc.append(summary);
    const rvcModel=elem("select");for(const m of cfg.rvc)rvcModel.add(new Option(m,m));rvc.append(rvcModel);
    const pitch=label(rvc,"Perde","pitch",0,()=>{},"number",{min:-24,max:24});
    const index=label(rvc,"İndeks etkisi","index",.3,()=>{},"number",{min:0,max:1,step:.05});
    const run=button(rvc,"Dönüştür",async()=>{run.disabled=true;try{
      const result=await api("rvc",{take:raw,model:rvcModel.value,pitch:+pitch.value,index_rate:+index.value});
      listen(rvc,result.id,"Dönüşüm");button(rvc,"Bu sürümü ata",()=>{c.take=result.id;persist();openPanel(c,i,a)})
    }finally{run.disabled=false}});d.append(rvc)
 }
 if(c.locked)return;
 if(cfg.inspect){
    button(d,c.marked?"İşareti kaldır":"Notlarımla işaretle",()=>{c.marked=!c.marked;c.parent_id=c.marked?a?.take_id||null:null;persist();d.close()});
    return
 }
 const tuning=elem("div","sub");d.append(tuning);
 caption(tuning,"Yeniden üretim · "+p.provider);
 const fields=elem("div","row");tuning.append(fields);
 label(fields,"Yeni aday","count",c.count??p.session.initial,v=>c.count=v,"number",{min:1,max:16});
 label(fields,"Hız sınırı","max_speed",c.max_speed??p.max_speed,v=>c.max_speed=v,"number",{min:1,max:1.3,step:.01});
 if(["vox","hybrid"].includes(p.provider)){
   label(fields,"CFG","cfg",c.cfg??2,v=>c.cfg=v,"number",{step:.05,min:.5,max:5});
   label(fields,"Adım","steps",c.steps??28,v=>c.steps=v,"number",{min:4,max:80});
 }
 const fields2=elem("div","row");tuning.append(fields2);
 label(fields2,"Ses / profil","voice",c.voice||"",v=>c.voice=v||null,"text",{placeholder:p.voice}).setAttribute("list","voices");
 if(["vox","hybrid"].includes(p.provider))label(fields2,p.tagged?"Üslup":"Üslup · etiket kapalı","style",c.style,v=>c.style=v,"text",{disabled:!p.tagged});
 if(p.provider==="hybrid"&&!p.s3_prompt)label(tuning,"Repliğe özel S3 ses kimliği","s3_voice",c.s3_voice,v=>c.s3_voice=v||null,"text",{placeholder:p.s3_voice||"Varsayılan S3 sesi"});
 label(tuning,"Bu tur için ek not","direction",c.direction,v=>c.direction=v,"text",{maxLength:1000});
 const bar=elem("div","bar2");tuning.append(bar);
 function mark(){
   c.marked=true;c.parent_id=a?.take_id||null;persist();
   d.onclose=null;d.replaceChildren();d.close();lines();
 }
 button(bar,"Notlarla işaretle",mark);
 if(!cfg.inspect)button(bar,c.take?"Kaydı miks için hazırla":"Yeniden üret →",()=>{mark();preview("marked",c.cue_id)},"accent right");
}
async function record(c,i,btn){
 if(recorder?.state==="recording"){recorder.stop();return}
 if(!navigator.mediaDevices||!window.MediaRecorder)return notify("Mikrofon kullanılamıyor. Ses dosyası ekleyebilirsin.");
 const stream=await navigator.mediaDevices.getUserMedia({audio:true});
 if(!$("inspector").open||!btn.isConnected){stream.getTracks().forEach(t=>t.stop());return}
 const chunks=[];
 try{
  recorder=new MediaRecorder(stream);
  const rec=recorder;
  rec.ondataavailable=e=>chunks.push(e.data);
  rec.onstop=async()=>{
   stream.getTracks().forEach(t=>t.stop());
   btn.textContent="● Mikrofon";
   if(!btn.isConnected)return notify("Kayıt kapatıldı.");
   await capture(new Blob(chunks,{type:rec.mimeType}),c,"take",i)
  };
  rec.start();btn.textContent="■ Durdur ve kaydet";
  setTimeout(()=>{if(rec.state==="recording")rec.stop()},299000)
 }catch(e){stream.getTracks().forEach(t=>t.stop());throw e}
}
async function capture(file,c,key,i){
 if(file.size>64000000)throw Error("Dosya 64 MB sınırını aşıyor.");
 const ctx=new AudioContext({sampleRate:48000});
 try{
  const buffer=await ctx.decodeAudioData(await file.arrayBuffer());
  if(buffer.duration>300)throw Error("Kayıt en fazla 5 dakika olabilir.");
  const count=buffer.length,bytes=new ArrayBuffer(44+count*2),v=new DataView(bytes);
  const word=(at,text)=>[...text].forEach((x,k)=>v.setUint8(at+k,x.charCodeAt(0)));
  word(0,"RIFF");v.setUint32(4,36+count*2,true);word(8,"WAVEfmt ");v.setUint32(16,16,true);
  v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,buffer.sampleRate,true);
  v.setUint32(28,buffer.sampleRate*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);word(36,"data");v.setUint32(40,count*2,true);
  const channels=Array.from({length:buffer.numberOfChannels},(_,idx)=>buffer.getChannelData(idx));
  for(let j=0;j<count;j++){
   let sum=0;for(const ch of channels)sum+=ch[j];v.setInt16(44+2*j,Math.max(-1,Math.min(1,sum/channels.length))*32767,true)
  }
  const url=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(new Blob([bytes]))});
  const result=await api("takes",{wav:url.split(",")[1]});
  if(c.locked)return;
  c[key]=result.id;persist();if($("inspector").open)openPanel(c,i);notify("Kayıt saklandı · "+result.ms+" ms");
 }finally{await ctx.close()}
}
async function preview(mode,only=null){
 if(!p.cues.length)return notify("Üretim veya miks planlamak için önce en az bir replik ekle.");
 if(pendingJob){
    const last=await api("jobs/"+pendingJob.id);
    if(["queued","running","stopping"].includes(last.state)&&!confirm("Önceki iş henüz tamamlanmadı. Aynı replikler tekrar işlenebilir. Yeni plan açılsın mı?"))return;
 }
 const baseRev=rev,baseProjectId=p.project_id;
 const draft=structuredClone(p);
 draft.session.mode=mode;
 if(only)for(const c of draft.cues)c.marked=c.cue_id===only;
 const plan=await api("plan",draft);
 if(rev!==baseRev||p.project_id!==baseProjectId){
   return notify("Plan beklenirken taslak değişti. Güncel taslakla yeniden planla.");
 }
 const table=$("batch");table.replaceChildren();
 const locked=plan.items.filter(x=>x.reason==="locked").length;
 $("estimate").textContent=plan.total+" yeni aday · "+plan.items.filter(x=>x.count>0).length+" replik · "+locked+" kilitli · "+plan.characters+" karakter";
 const issuesBox=$("planIssues");issuesBox.replaceChildren();
 const missingCues=plan.missing_cues||[],assetIssues=plan.asset_issues||[];
 const blockingAssets=assetIssues.filter(x=>x.blocking),skippableAssets=assetIssues.filter(x=>!x.blocking);
 if(missingCues.length||assetIssues.length){
   issuesBox.hidden=false;
   if(missingCues.length){
     const mTitle=elem("b");mTitle.textContent="Mikste eksik kalacak replikler ("+missingCues.length+")";issuesBox.append(mTitle);
     for(const m of missingCues.slice(0,12))caption(issuesBox,"#"+m.index+" ("+m.cue_id+") · "+m.detail);
     if(missingCues.length>12)caption(issuesBox,"+"+(missingCues.length-12)+" diğer eksik replik");
   }
   if(assetIssues.length){
     const aTitle=elem("b");aTitle.textContent="Eksik veya bozuk ses dosyaları ("+assetIssues.length+")";issuesBox.append(aTitle);
     for(const a of assetIssues.slice(0,12))caption(issuesBox,a.detail,"alert");
     if(assetIssues.length>12)caption(issuesBox,"+"+(assetIssues.length-12)+" diğer dosya sorunu","alert");
   }
 }else{
   issuesBox.hidden=true;
 }
 $("missingConsent").hidden=!skippableAssets.length||!!blockingAssets.length;
 $("allowMissing").checked=false;
 const mismatchLabels={model:"farklı model",provider:"farklı motor",text:"farklı metin",settings:"farklı ayarlar"};
 for(const [i,it] of plan.items.entries()){
  const c=draft.cues[i];
  if(!it.count&&!c.marked&&mode!=="next"&&!it.excluded_candidates)continue;
  const x=elem("div","planrow");
  const parent=c.candidates.find(a=>a.take_id===c.parent_id)||currentTake(c);
  const why={original:"Özgün konuşma",mute:"Sessiz",locked:"Kilitli",review:"Dinle",rule:"Kural",unscored:"Puan bekliyor",accepted:"Eşik geçildi",limit:"Sınır",recording:"Kayıt",reuse:"Mevcut",mix:"Miks"};
  const title=elem("b");title.textContent="#"+(i+1)+" · "+c.speaker+" · "+(it.count?it.count+" aday / tur "+it.round:why[it.reason]||"Atla");
  x.append(title);caption(x,c.text);
  if(it.reuse_from!=null)caption(x,"Ham kayıt #"+(it.reuse_from+1)+" · Zamanlama ayrı hesaplanacak");
  if(it.excluded_candidates){
    const reasons=(it.mismatch_reasons||[]).map(r=>mismatchLabels[r]||r).join(", ");
    const diffModels=(it.previous_models||[]).filter(m=>m!==it.model);
    const prev=(it.mismatch_reasons||[]).includes("model")&&diffModels.length?" ("+diffModels.join(", ")+" ≠ "+it.model+")":"";
    caption(x,"Önceki "+it.excluded_candidates+" aday "+reasons+prev+" nedeniyle bu turda puanlanmadı.");
  }
  if(draft.scene_mix)caption(x,(c.cut_channel||"?")+" → "+(c.output_channel||c.cut_channel||"?")+" · "+(c.mix_gain_db||0)+" dB · "+(c.mix_offset_ms||0)+" ms"+(c.mix_mode==="original"?" · Özgün konuşma":c.mix_mode==="mute"?" · Sessiz":!c.selected&&!it.count?" · Dublaj eksik":""));caption(x,[parent?.note,c.direction].filter(Boolean).join(" · "));
  if(it.count)caption(x,(it.provider==="vox"?"Vox":it.provider==="recording"?"Kayıt":it.provider+" / "+(it.model||"default"))+" · "+it.voice+(it.sends_reference?" · Ses örneği + döküm":"")+" · "+(c.max_speed||draft.max_speed)+"×"+(it.provider==="vox"?" · CFG "+(c.cfg??2)+" · "+(c.steps??28)+" adım":""));
  table.append(x);
 }
 $("budget").textContent=[draft.session.common_note,plan.remote_calls?plan.remote_characters+" karakter · En çok "+plan.remote_calls+" API çağrısı. Fiyat bilinmiyor. Replikler uzak hizmete gönderilecek.":"Yerel işlem · API çağrısı yok."].filter(Boolean).join(" · ");
 $("estimate").textContent+=" · "+plan.synthesis_calls+" sentez · "+plan.reused+" paylaşılan aday";
 if(plan.provider==="api")$("estimate").textContent+=" · Etkin model: "+plan.effective_model;
 $("estimate").textContent+=" · "+Object.entries(plan.routes).map(([k,n])=>k+" × "+n).join(" · ");
 $("consent").hidden=!plan.reference_calls;$("allowReference").checked=false;
 $("dispatch").textContent=plan.remote_calls?"Onayla ve gönder":"Kuyruğa gönder";
 const noWork=(!plan.total&&mode!=="mix"&&mode!=="fill")||(!plan.total&&!draft.cues.some(c=>c.selected)&&!(draft.scene_mix&&mode==="mix"));
 const updateDispatchState=()=>{
   $("dispatch").disabled=noWork||!!blockingAssets.length||(!!skippableAssets.length&&!$("allowMissing").checked);
 };
 $("allowMissing").onchange=updateDispatchState;
 updateDispatchState();
 const dispatchKey=crypto.randomUUID();
 $("dispatch").onclick=async()=>{
   if(rev!==baseRev||p.project_id!==baseProjectId){
     $("plan").close();
     return notify("Önizleme açıkken taslak değişti. Güncel taslakla yeniden planla.");
   }
   $("dispatch").disabled=true;
   try{
     if(plan.reference_calls&&!$("allowReference").checked)return notify("Örnek kayıt paylaşımını onaylamadan gönderim yapılamaz.");
     if(skippableAssets.length&&!$("allowMissing").checked)return notify("Eksik ses dosyaları var. Devam etmek için onayı işaretle veya dosyaları geri yükle.");
     const job=await api("jobs",draft,plan.remote_calls,$("allowReference").checked,{
       "X-Idempotency-Key":dispatchKey,
       "X-Allow-Missing":String($("allowMissing").checked)
     });
     pendingJob={id:job.id,rev:baseRev,project_id:baseProjectId,only};current=job.id;
     $("plan").close();
     if(rev!==baseRev||p.project_id!==baseProjectId)notify("Gönderim sırasında taslak değişti. Mevcut taslağın korunacak; iş bitince sonucu İşler → Projeyi aç ile incele.");
     else notify("İşler bölümüne eklendi.");
     await jobs();
   }finally{updateDispatchState()}
 };
 $("plan").showModal();
}
