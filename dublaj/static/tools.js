"use strict";
const componentLabels={vox:"VoxCPM2",moss4:"MOSS Audio 4B",moss8:"MOSS Audio 8B",jury:"İngilizce ve Türkçe jüri",asr:"Whisper · sahne zamanları",bandit:"Bandit v2 · ayrıştırma"};
function utilityPanel(title){
 const d=$("utilities");
 d.replaceChildren();
 const header=elem("div","deskHead"),name=elem("h2");name.textContent=title;header.append(name);
 const close=button(header,"Kapat",()=>d.close(),"right");
 const content=elem("div"),message=elem("p"),progress=elem("progress");progress.hidden=true;
 message.setAttribute("role","status");d.append(header,content,progress,message);
 d.oncancel=e=>{if(!progress.hidden)e.preventDefault()};
 if(!d.open)d.showModal();
 function waiting(text){
  progress.hidden=!text;close.disabled=!!text;message.textContent=text;
  for(const b of content.querySelectorAll("button"))b.disabled=!!text;
 }
 return {d,content,message,waiting};
}
function toolText(parent,txt,cls=""){
 const line=elem("p",cls);line.textContent=txt;parent.append(line);return line;
}
function modelDialog(){
 const {d,content,message,waiting}=utilityPanel("Model yöneticisi");
 let state;
 async function load(){
  waiting("Yerel dosyalar ve donanım bilgileri kontrol ediliyor…");
  try{state=await api("equipment");waiting("");render()}
  catch(e){waiting("");message.textContent=e.message;button(content,"Tekrar kontrol et",load)}
 }
 function render(){
  content.replaceChildren();
  const size=n=>(n/2**30).toFixed(1)+" GiB";
  const hint=elem("div","module");
  caption(hint,"Model diskinde boş alan · "+size(state.free),"mint");
  if(!state.gpu.length){
   toolText(hint,"NVIDIA GPU bellek bilgisi okunamadı (cihaz desteklenmiyor anlamına gelmez; sürücü veya nvidia-smi görünmüyor ya da CPU ortamında olabilirsin).");
   caption(hint,"1) Modelsiz yol: Metin, CSV/SRT, mevcut sesleri dinleme, puanlama, not ve miks için hiç model indirme gerekmez.");
   caption(hint,"2) Düşük donanım / CPU: Hafif yerel Piper sesi (terminalde python3 install.py menüsünden kurulur), küçük parti üst sınırı (1–2) veya kendi ses kaydınla çalışabilirsin.");
   caption(hint,"3) İsteğe bağlı Colab veya harici API: Colab geçici bulut GPU sunar (özel ZIP yüklemesi gerekir). Harici ses API’si replik metnini dış servise gönderir ve sağlayıcı ücretlendirmesi uygulanır. Hiçbir seçenek otomatik işlem başlatmaz.");
  }
  for(const card of state.gpu){
   const freeGiB=card.free/1024;
   toolText(hint,card.name+" · "+freeGiB.toFixed(1)+" / "+(card.total/1024).toFixed(1)+" GiB boş");
   caption(hint,"Bellek tahmini · "+componentLabels[card.suggest]+" · "+(card.precision==="nf4"?"NF4":"Standart")+(freeGiB<8?" · Düşük boş VRAM: parti üst sınırını 1–2 tut, modelsiz incelemeyi veya Colab seçeneğini değerlendir.":""));
   button(hint,"Final ayarına uygula",()=>{
    $("juryMoss").value=card.suggest;$("juryPrecision").value="auto";
    $("juryPhase").value="final";$("juryPhase").dispatchEvent(new Event("input",{bubbles:true}));
    $("juryPanel").open=true;d.close();$("juryPanel").scrollIntoView({block:"center"});
   });
  }
  content.append(hint);
  toolText(content,"Dosya ve Python ortamı kontrolü modelleri çalıştırmaz. Boyutlar ağırlıklar içindir. Kurulum sırasında ek Python paketleri indirilir.");
  for(const item of state.items){
   const box=elem("section","module"),row=elem("div","deskHead"),title=elem("b");
   content.append(box);box.append(row);row.append(title);
   title.textContent=componentLabels[item.name]+(item.bytes?" · "+size(item.bytes):"");
   const ok=item.environment&&!item.missing.length;
   caption(row,ok?"Dosyalar bulundu":"Kurulum eksik",ok?"mint right":"alert right");
   if(!item.environment)caption(box,"Yerel ortam bulunamadı.");
   if(item.missing.length)caption(box,item.missing.length+" dosya eksik veya boyutu uyumsuz · "+item.missing.slice(0,4).join(", ")+(item.missing.length>4?" …":""));
   if(item.name==="jury")caption(box,"Whisper large-v3, CAM++, ECAPA-TDNN, WavLM-SV, Emotion2Vec+ ve audEERING. MOSS ayrıca kurulur.");
   if(item.name==="bandit")caption(box,"Harici kurulum · DUBLAJ_BANDIT ve DUBLAJ_BANDIT_PYTHON.");
   if(item.name==="asr")caption(box,"Bu bileşen Whisper ortamını kurar. Seçilen ağırlık ilk kullanımda indirilebilir.");
   if(!item.installable&&!ok&&item.name!=="bandit")caption(box,"Özel dizini veya kaynak klasöründe install.py dosyasını kontrol et.");
   if(!ok&&item.installable)button(box,"Kur ve indir",async()=>{
    if(!confirm(componentLabels[item.name]+" bileşeni ve bağımlılıkları bu bilgisayara kurulsun mu? "+(item.bytes?"Ağırlıklar yaklaşık "+size(item.bytes)+". ":"")+"İşlem internet ve disk kullanır."))return;
    waiting(componentLabels[item.name]+" kuruluyor. Bu pencereyi açık tut. Ayrıntılar Studio terminalinde.");
    try{
     state=await api("component",{name:item.name,confirm:true});cfg=await api("config");settings();
     waiting("");render();message.textContent="Kurulum işlemi tamamlandı. Güncel dosya durumunu kontrol et.";
    }catch(e){waiting("");message.textContent=e.message}
   },"accent");
  }
  const piperBox=elem("section","module"),piperRow=elem("div","deskHead"),piperTitle=elem("b");
  content.append(piperBox);piperBox.append(piperRow);piperRow.append(piperTitle);
  piperTitle.textContent="Piper · Hafif yerel CPU sesi (isteğe bağlı)";
  const hasPiper=!!(cfg?.piper?.length);
  caption(piperRow,hasPiper?cfg.piper.length+" ses kurulu":"Terminal kurulumu",hasPiper?"mint right":"right");
  caption(piperBox,hasPiper?"Kurulu sesler: "+cfg.piper.join(", "):"GPU olmadan yerel ses sentezi için proje klasöründe python3 install.py çalıştırıp Piper seslerinden birini seçebilirsin.");
  button(content,"Yeniden kontrol et",load);
 }
 load();
}
function importScene(){
 const {content,d,waiting,message}=utilityPanel("Ara sahne veya oyun videosu ekle");
 const form=elem("form");content.append(form);
 const field=(title,key,accept,multiple=true)=>{
  const label=elem("label"),input=elem("input");
  input.type="file";input.name=key;input.multiple=multiple;input.accept=accept;
  label.textContent=title;label.append(input);form.append(label);
  return input;
 };
 toolText(form,"Oyun videosu (MP4, MKV, MOV, WEBM — yalnız oyun sesleriyle), çok kanallı ses veya C.wav, L.wav, R.wav, SL.wav, SR.wav gibi ayrı kanallar seç. Video akışı kayıpsız korunur ve dublaj bitince otomatik birleştirilir (sınır 4 saat).");
 const mode=elem("select");mode.add(new Option("Bandit v2 ile otomatik ayır (konuşma / müzik / efekt)","auto"));mode.add(new Option("Hazır konuşma, müzik ve efektler","stems"));
 mode.setAttribute("aria-label","Ayrıştırma yöntemi");form.append(mode);
 const media=field("Oyun videosu, sahne dosyası veya konuşma kanalları","media","video/*,audio/*");media.required=true;
 const music=field("Müzik","music","audio/*"),effects=field("Efektler","effects","audio/*");
 const order=elem("label"),layout=elem("input");order.textContent="Kanal sırası · isteğe bağlı";
 layout.name="layout";layout.placeholder="Otomatik veya C,L,R,SL,SR";order.append(layout);form.append(order);
 const script=field("Zaman çizelgesi · SRT, CSV veya proje JSON","script",".srt,.csv,.json",false);
 const lang=elem("select");lang.name="language";lang.setAttribute("aria-label","Kaynak konuşma dili");
 for(const [code,name] of [["en","Kaynak dil · İngilizce"],["auto","Kaynak dil · Otomatik algıla"],["tr","Kaynak dil · Türkçe"],["ja","Kaynak dil · Japonca"],["de","Kaynak dil · Almanca"],["fr","Kaynak dil · Fransızca"],["es","Kaynak dil · İspanyolca"],["ru","Kaynak dil · Rusça"]])lang.add(new Option(name,code));
 const asr=elem("select");asr.name="asr";asr.setAttribute("aria-label","Whisper modeli");
 for(const name of ["medium","large-v3","large-v3-turbo","small","base"])asr.add(new Option("Whisper · "+name,name));
 const note=elem("p");form.append(lang,asr,note);
 const submit=elem("button","accent");submit.type="submit";submit.textContent="Sahneyi / videoyu hazırla";form.append(submit);
 function update(){
  const prepared=mode.value==="stems";
  for(const input of [music,effects]){
   input.parentElement.hidden=input.disabled=!prepared;input.required=prepared;
  }
  asr.hidden=!!script.files.length;
  lang.hidden=!!script.files.length;
  note.textContent=[prepared?"Üç dosya grubunun süresi ve kanal düzeni aynı olmalı.":"Bandit v2 oyun sesini konuşma, müzik ve efekt olarak ayırır (5 dk üstü videolarda otomatik parçalı çalışır).",
   asr.hidden?"Zamanlar dosyadan alınır.":"Whisper konuşma zamanlarını ve özgün metni çıkarır. İlk kullanımda ağırlık indirebilir.",
   "Video verilirse görüntü akışı kayıpsız saklanır ve miks bitince dublajlı video üretilir. Mevcut taslak hazırlama bitene kadar korunur."].join(" ");
 }
 mode.onchange=script.onchange=update;update();
 form.onsubmit=async event=>{
  event.preventDefault();
  if(!form.reportValidity())return;
  const data=new FormData(form);
  if(mode.value==="auto")data.set("allow_bandit","yes");
  if(!script.files.length)data.set("allow_asr","yes");
  data.set("title",media.files.length>1?"Çok kanallı sahne":media.files[0].name.replace(/\.[^.]+$/,""));
  waiting("Video ve ses kanalları hazırlanıyor. İşlem sürerken Studio’yu açık tut.");
  for(const input of form.querySelectorAll("input,select"))input.disabled=true;
  try{
   const res=await fetch("/api/prepare-scene",{method:"POST",headers:{"X-Studio-Upload":"1"},body:data});
   const next=await res.json();
   if(!res.ok)throw Error(next.detail||"Sahne hazırlanamadı.");
   waiting("");content.replaceChildren();
   const v=next.scene_mix.video;
   toolText(content,next.title+" · "+next.cues.length+" replik · "+next.scene_mix.tracks.map(t=>t.name).join(" / ")+(v?" · Video "+v.width+"×"+v.height+" ("+v.ext.slice(1).toUpperCase()+")":""),"mint");
   toolText(content,"Yeni projeyi açarak kanalları dinleyebilir, metni çevirebilir ve karakter atayabilirsin. Miks bitince dublajlı video otomatik üretilir.");
   button(content,"Projeyi aç",async()=>{if(await safeReplace(next,"Sahne açmadan önce"))d.close()},"accent");
   button(content,"Proje JSON indir",()=>save(JSON.stringify(next,null,2),"sahne.json"));
  }catch(e){
   for(const input of form.querySelectorAll("input,select"))input.disabled=false;
   update();waiting("");message.textContent=e.message;
  }
 };
}
function bindTools(){
 if(cfg.inspect)return;
 $("modelsPanel").hidden=$("prepareScene").hidden=false;
 $("modelsPanel").onclick=modelDialog;
 $("prepareScene").onclick=importScene;
}
