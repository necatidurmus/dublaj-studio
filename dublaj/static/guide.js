"use strict";

// Only aggregate counts and fixed interface labels may enter the clipboard prompt.
function guideFacts(){
 const count=fn=>p.cues.filter(fn).length;
 const dub=c=>!p.scene_mix||!c.mix_mode||c.mix_mode==="dub";
 const metric={technical:"Teknik",human:"Kişisel",model:"Model",jury:"Jüri"}[p.session.metric]||"Belirsiz";
 const target=Number.isFinite(p.session.accept)?p.session.accept:"—";
 const facts={
  total:p.cues.length, source:count(c=>!!c.source), locked:count(c=>c.locked),
  example:isExampleProject(p),
  candidates:count(c=>c.candidates.length),missing:count(c=>dub(c)&&!c.candidates.length&&!c.take),
  unselected:count(c=>dub(c)&&c.candidates.length&&!c.selected),
  notes:count(c=>c.candidates.some(a=>a.note&&!a.resolved)),
  marked:count(c=>c.marked),timing:quality.timing.size,overlap:quality.collision.size,
  channels:count(hasChannelIssue),tracks:p.scene_mix?.tracks.length||0,
  low:quality.underTarget.size,unrated:quality.unrated.size,metric,target
 };
 return facts;
}

function guideTopics(f,inspect){
 const topics=[];
 function add(id,title,advice,check,target,filter){
  topics.push({id,title,advice,check,target,filter});
 }
 if(!inspect){
  add("start","İlk proje ve CSV","Model kurmadan başlangıç dersi: ↑ İçe aktar ile skills/dublaj-rehberi/assets/ilk-sahne.csv aç, sonra CSV güncelle ile duzeltme.csv uygula (yalnız 3. replik değişir). Dolu taslağı önce Projeler → Sürüm kaydet ile koru.",
   "İngilizce metin (source_text) yazıdır, dinlenebilir özgün ses ayrıdır. Jüri için özgün İngilizce ses gerekir. Kendi kaydını kullanıyorsan Dinle ve düzenle → Kaydı miks için hazırla adımını uygula (kilitli replikte düğme adı İncele olur).","import");
  add("hardware","Donanım, düşük bellek ve seçenekler","Önce modelsiz çalış: metin düzenleme, CSV/SRT, mevcut sesleri dinleme, puanlama ve miks hiç model indirmez. GPU bilgisi okunamazsa bu cihazın kesinlikle desteklenmediği anlamına gelmez.",
   "Düşük bellek/CPU için daha küçük parti (1–2) veya hafif Piper seçebilirsin. İsteğe bağlı Colab (özel ZIP aktarımı) veya harici API (metin/isteğe bağlı örnek gönderimi ve sağlayıcı ücreti) yalnızca senin onayınla çalışır.","modelsPanel");
  add("voice","Ses ve karakter seçimi","Ses ayarlarında motoru ve profili kontrol et. Karma modda yoğun replikler Vox’a, sakinler S3’e yönelir. Karakterler bölümünde kayıtlı adlarla eşleştirme yapabilirsin. Kendi sesin için Dinle ve düzenle → Mikrofon / Kayıt ekle ardından Kaydı miks için hazırla kullan.",
   "Üretimi planla ekranında etkin modeli, uzak çağrı sayısını ve örnek paylaşımını kontrol et. Öğrenirken önizlemeyi göndermeden kapat.","provider");
 }
 if(f.tracks&&!inspect){
  add("channels","Sahne kanalları ve miks","Önce kanal sırasını incele. Replik bazında Dinle ve düzenle → Kaynak ve miks → Kaynak kanalı ile kesit kanalını, Çıkış kanalı ile dublajın miksteki konumunu seç.",
   "Kanal uyarısı varsa kesit zamanı ve en güçlü iki kanalın farkına bak. Kilitli veya inceleme modundaki satırlarda ayarlar salt okunurdur. Kaynak veya zaman değişirse Tekrar kes ile kesiti güncelle.",f.channels?"filter":"sceneMixer",f.channels?"channels":null);
 }
 add("timing","Giriş, bitiş ve çakışma","Dalga formunda ilk ve son heceyi ayrı ayrı karşılaştır. Pozitif sapma gecikmeyi, negatif sapma erken başlamayı veya bitmeyi gösterir.",
  "Kaynak farkını pencere farkından ayır. İki konuşmacının çakışması bilinçli olabilir. Ölçümü olmayan satırı hatasız sayma.","filter",f.timing?"timing":f.overlap?"collision":"all");
 add("review","Dinleme ve aday seçimi","Listede özgün kaydı ve varsa alternatifleri karşılaştır. Dinle ve düzenle içinde sorunlu anı işaretleyebilir, puan ve not ekleyebilirsin.",
  f.candidates?"Mikste seçili adayı ✓ simgesinden tanırsın. Sadece dinlemek seçimi değiştirmez.":"Henüz aday yok. Özgün ses yalnızca kayıt bağlıysa dinlenebilir.","filter",f.unselected?"empty":f.notes?"notes":"all");
 if(!inspect){
  add("round","Puan eşiği ve yeni tur","Oturum kurallarında önce puan kaynağını belirle. İkinci turda 70 altına dört aday için Tur 2, Alt 0, Üst 70, Adet 4 kullan.",
   "Üst sınır hariçtir. Sonraki tur en iyi geçerli puana bakar. Puansız adaylar sıfır sayılmaz.","metric");
  add("jury","İngilizce kaynak ve MOSS","Ön kontrol ile eksik sesleri ve modelleri gör. Kaynak aşaması İngilizce sesi inceler. Türkçe ön elemeden geçen finalistler MOSS’a gider.",
   "İngilizce metin tek başına yetmez. Analizi başlat düğmesi gerçek model işlemi başlatır.","juryPanel");
  add("transfer","Sürüm kaydı ve Colab","Projeler bölümünde sürüm kaydı bu cihazdaki dosyaları kullanır. Colab’a geçmek için Seslerle indir ile özel paket oluşturulur.",
   "Proje JSON’u ses içermez. Sesli paket kişisel kayıtları ve notları da taşır. Colab’da 3. adım dinleme, 4. adım puanlamadır.","projectsPanel");
 }
 const next=(!f.total||f.example)?"start":f.channels?"channels":f.timing||f.overlap?"timing":
  f.unselected||f.notes?"review":f.missing?"voice":f.unrated?"review":f.low||f.marked?"round":"transfer";
 const first=topics.find(t=>t.id===next)||topics.find(t=>t.id==="review");
 return [first,...topics.filter(t=>t!==first)];
}

function showGuide(initialTopic=null){
 quality.update();
 const {d,content,message}=utilityPanel("AI Rehberi");
 const snapshot=rev,f=guideFacts(),topics=guideTopics(f,cfg.inspect);
 const summary=[
  cfg.inspect?"Arşiv incelemesi":f.tracks?f.tracks+" kanallı sahne":"Replik projesi",
  f.total+" replik",f.source+" kaynak bağlı",f.candidates+" adaylı",f.unselected+" adaylı ama seçimsiz",f.missing+" kayıtsız ve adaysız dublaj satırı",
  f.locked+" kilitli",f.notes+" açık notlu",f.marked+" işaretli",
  f.timing+" sapma >100 ms",f.overlap+" çakışan",f.channels+" kanal uyarısı",
  f.metric+" puan eşiği "+f.target,f.low+" eşik altı",f.unrated+" puansız seçim"
 ].join(" · ");
 const choice=workField(content,"Ne öğrenmek istiyorsun?","select");
 for(const [i,t] of topics.entries())choice.add(new Option((i?"":"Önerilen · ")+t.title,t.id));
 if(initialTopic&&topics.some(t=>t.id===initialTopic))choice.value=initialTopic;
 const lesson=workGroup(content);
 const transfer=workGroup(content,"guideTransfer");
 const prompt=workField(transfer,"Codex’e veya başka bir asistana verebileceğin istem","textarea");
 prompt.readOnly=true;prompt.rows=6;prompt.spellcheck=false;
 const controls=workGroup(transfer,"bar2");
 button(controls,"İstemi kopyala",async()=>{
  try{await navigator.clipboard.writeText(prompt.value);message.textContent="İstem panoya kopyalandı."}
  catch{prompt.focus();prompt.select();message.textContent="Metni seçtim. Kopyalamak için Ctrl+C veya ⌘C kullan."}
 },"accent");
 caption(transfer,"Bu ekran dışarı veri göndermez. İstemde proje adı, metin, ses, anahtar veya not içeriği bulunmaz. Sayılar aynı repliği birden fazla kez kapsayabilir.");
 function update(){
  const t=topics[choice.selectedIndex];
  message.textContent="";lesson.replaceChildren();
  toolText(lesson,t.advice,"guideAdvice");toolText(lesson,t.check);
  button(lesson,t.filter?"Replikleri göster":"İlgili bölümü göster",()=>{
   if(rev!==snapshot){message.textContent="Taslak değişti. Güncel öneriler için rehberi yeniden aç.";return}
   d.close();
   if(t.filter){$("search").value="";$("filter").value=t.filter;page=0;lines()}
   const node=$(t.target);
   if(node.tagName==="DETAILS")node.open=true;
   const focus=node.tagName==="DETAILS"?node.querySelector("summary"):node;
   if(focus.tabIndex<0)focus.tabIndex=-1;
   focus.focus({preventScroll:true});node.scrollIntoView({block:"center"});
  },"primary");
  prompt.value=["$dublaj-rehberi ile Dublaj Studio’da şu konuyu adım adım öğret.",
   t.title,summary,"Studio ipucu · "+t.advice,"İlk adımı ve ekranda ne görmem gerektiğini anlat. Dosya değiştirme, üretim veya analiz başlatma."].join("\n");
 }
 choice.onchange=update;update();
}
