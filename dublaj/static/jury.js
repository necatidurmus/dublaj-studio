"use strict";
const juryNames={camp:"CAM++",ecapa:"ECAPA-TDNN",wavlm:"WavLM-SV"};
const phaseNames={source:"Kaynak",screen:"Ön eleme",final:"Final"};
const juryStages=["EN · Whisper","EN · Karakter","EN · Praat","EN · Duygu","EN · audEERING",
 "TR · Whisper","TR · Karakter","TR · Praat","TR · Duygu","TR · audEERING","MOSS"];
function juryOptions(){
 const value=id=>$(id).value;
 return {
  phase:value("juryPhase"),scope:value("juryScope"),marked:$("juryMarked").checked,
  speakers:[...$("jurySpeakers").querySelectorAll("input:checked")].map(x=>x.value),
  top_k:value("juryCount")?Number(value("juryCount")):null,asr:value("juryAsr"),
  model:value("juryMoss"),precision:value("juryPrecision"),cap:Number(value("juryCap"))
 };
}
function bindJury(){
 const panel=$("juryPanel"),go=$("juryStart"),summary=$("jurySummary"),preview=$("juryPreview");
 let checked=null,reading=0;
 function reset(){
  reading++;checked=null;go.disabled=true;preview.disabled=false;
  const opts=juryOptions();
  $("juryFinal").hidden=opts.phase!=="final";
  $("juryChoices").hidden=opts.phase==="source";
  $("juryCount").placeholder=opts.scope==="cutscene"?"3":"2";
  summary.textContent=opts.speakers.length<3?"Azaltılmış model seçimi · benzerlik eşikleri üçlü jüriyle aynıdır.":"Ön kontrol yalnızca yerel dosyaları ve replikleri sayar.";
 }
 panel.addEventListener("input",reset);
 reset();
 preview.onclick=async()=>{
  reset();
  const snapshot=rev,options=juryOptions(),seq=reading;
  if(!options.speakers.length)return notify("En az bir konuşmacı modeli seç.");
  if(options.phase!=="source"&&!$("juryCount").reportValidity())return;
  preview.disabled=true;
  try{
   const data=await api("jury/preview",{project:p,options});
   if(seq!==reading||rev!==snapshot)return;
   const lines=[data.cues+" replik · "+data.characters+" karakter"+(options.phase==="source"?"":" · "+data.candidates+" aday")];
   if(data.missing.length)lines.push("Eksik model dosyaları\n"+data.missing.join(" · "));
   if(data.missing_audio||data.missing_references)lines.push("Eksik ses "+data.missing_audio+" · Eksik referans "+data.missing_references);
   if(data.characters===1)lines.push("Tek karakter seçili. Diğer karakterlerle fark ölçülmez.");
   if(!data.candidates&&options.phase!=="source")lines.push("Güncel metne ait, reddedilmemiş aday yok.");
   if(data.ready){
    checked={snapshot,options};go.disabled=false;
    lines.push("Dosyalar bulundu. "+(options.phase==="final"?"MOSS yalnız finalistleri dinler.":"MOSS çalışmayacak."));
   }
   summary.textContent=lines.join("\n");
  }catch(error){if(seq===reading)summary.textContent=error.message}
  finally{if(seq===reading)preview.disabled=false}
 };
 go.onclick=async()=>{
  if(!checked||checked.snapshot!==rev){reset();return notify("Proje değişti. Ön kontrolü yenile.")}
  const request=checked;checked=null;go.disabled=true;
  try{
   const job=await api("jury",{project:p,options:request.options});
   current=job.id;
   summary.textContent="Analiz kuyruğa alındı. İlerlemeyi İşler bölümünden takip edebilirsin.";
   await jobs();
  }catch(error){summary.textContent=error.message}
 };
}
function showJuryReport(report,base){
 const rows=Object.values(report.cues);
 const counts=new Map();
 let finalists=0,scored=0;
 for(const row of rows){
  finalists+=row.finalists.length;
  for(const take of Object.values(row.candidates)){
   if(take.rank_score!=null)scored++;
   counts.set(take.status,(counts.get(take.status)||0)+1);
  }
 }
 const info=$("juryHistory");
 info.replaceChildren();
 const title=elem("b");title.textContent=phaseNames[report.phase]+" · "+rows.length+" replik";info.append(title);
 caption(info,report.speakers.map(k=>juryNames[k]).join(" + "));
 if(report.phase!=="source"){
  caption(info,finalists+" finalist · "+scored+" puanlı · "+rows.filter(x=>x.needs_review).length+" replik inceleme bekliyor");
  for(const [reason,n] of counts)caption(info,reason+" · "+n);
 }
 const link=elem("a");link.href="/api/"+base+"report.json";link.download="juri-raporu.json";link.textContent="Jüri raporu ↓";info.append(link);
 if(report.phase!=="source")button(info,"Jüri sonuçlarını taslağa al",async()=>{
  const result=await api(base+"result/project");
  if(result.project_id!==p.project_id)return notify("Bu sonuç başka bir projeye ait.");
  const updates=[];
  const cues=new Map(result.cues.map(c=>[c.cue_id,c]));
  for(const c of p.cues){
   if(c.locked)continue;
   const prior=cues.get(c.cue_id), row=report.cues[c.cue_id];
   if(!prior||!row||c.mix_mode==="mute"||c.mix_mode==="original")continue;
   const oldProfile=result.profiles?.[prior.voice||result.voice],profile=p.profiles?.[c.voice||p.voice];
   if((oldProfile?.reference||null)!==(profile?.reference||null))continue;
   for(const a of c.candidates){
    if(a.rejected||!Object.hasOwn(row.candidates,a.take_id))continue;
    const old=prior.candidates.find(x=>x.take_id===a.take_id&&x.audio===a.audio&&x.raw===a.raw&&x.text===a.text);
    const j=juryFor(c,old);
    if(j)updates.push([a,j]);
   }
  }
  if(!updates.length)return notify("Güncel kayıtlarla eşleşen açık aday yok.");
  backup();for(const [a,j] of updates)a.jury=j;
  lines();persist();notify(updates.length+" aday güncellendi. Notlar, onaylar ve seçimler korundu.");
 });
 caption(info,"Projeyi aç ile işin tam kopyasını görebilirsin.");
 info.hidden=false;
}
function showIdentity(parent,j){
 const match=j?.identity;
 if(!match)return;
 const area=elem("section","identity");
 const fmt=x=>Number(x).toLocaleString("tr",{minimumFractionDigits:3,maximumFractionDigits:3});
 const title=elem("b");title.textContent="Karakter benzerliği";area.append(title);
 for(const [name,value] of Object.entries(match.by_model)){
  const row=elem("div","row");
  caption(row,juryNames[name]);caption(row,fmt(value),"right");area.append(row);
 }
 const mark=match.target>=match.target_min?"mint":"below";
 caption(area,"Ortalama "+fmt(match.target)+" · Alt sınır "+fmt(match.target_min),mark);
 if(match.rival){
  caption(area,"En yakın diğer karakter · "+match.rival+" ("+fmt(match.rival_score)+")");
  caption(area,"Fark "+fmt(match.margin)+" · Alt sınır "+fmt(match.margin_min),match.margin>=match.margin_min?"mint":"below");
 }else caption(area,"Tek karakter · rakip farkı ölçülmedi");
 parent.append(area);
}
