"use strict";
const positions={L:"Sol",R:"Sağ",C:"Merkez",SL:"Sol yan",SR:"Sağ yan",BL:"Sol arka",BR:"Sağ arka",BC:"Arka merkez",M:"Mono",LFE:"Bas efektleri"};
function channelLabel(name){return name+" · "+positions[name]}
function choices(area,title,object,key,options,change=()=>{}){
 const field=elem("label"),input=elem("select");
 field.textContent=title;field.append(input);area.append(field);
 for(const [value,text] of options)input.add(new Option(text,value));
 input.value=object[key]||"";
 input.onchange=()=>{object[key]=input.value||null;change();persist()};
}
function channelOptions(title){
 return [["",title],...p.scene_mix.tracks.filter(t=>t.name!=="LFE").map(t=>[t.name,channelLabel(t.name)])];
}
function mixNumber(area,title,object,key,min,max,step=.5){
 const input=label(area,title,key,object[key]??0,v=>object[key]=v??0,"number",{min,max,step});
 input.onchange=()=>{
  const raw=input.valueAsNumber;
  object[key]=Number.isFinite(raw)?Math.max(min,Math.min(max,step===1?Math.round(raw):raw)):0;
  input.value=object[key];persist();
 };
 return input;
}
function toggleMix(area,title,object,key,initial=false){
 const field=elem("label","row check"),box=elem("input");
 box.type="checkbox";box.checked=object[key]??initial;field.append(box,document.createTextNode(title));area.append(field);
 box.onchange=()=>{object[key]=box.checked;persist()};
}
function hasChannelIssue(c){
 if(!p.scene_mix||c.locked||c.mix_mode==="mute")return false;
 if(!c.cut_span||c.cut_span[0]!==c.start||c.cut_span[1]!==c.end||c.cut_channel!==(c.source_channel||p.scene_mix.channel||c.detected_channel))return true;
 const levels=Object.values(c.channel_db||{}).sort((a,b)=>b-a);
 return !c.source_channel&&!p.scene_mix.channel&&levels.length>1&&levels[0]-levels[1]<3;
}
function sceneControls(){
 const s=p.scene_mix,panel=$("sceneMixer");
 if($("juryScope").dataset.project!==p.project_id){
  $("juryScope").dataset.project=p.project_id;
  $("juryScope").value=s?"cutscene":"mission";
  $("juryScope").dispatchEvent(new Event("input",{bubbles:true}));
 }
 panel.hidden=!s||cfg.inspect;panel.replaceChildren();
 if(panel.hidden)return;
 const title=elem("h2");title.textContent=(s.video?"Video ve sahne miksi · ":"Sahne miksi · ")+s.tracks.length+" kanal";panel.append(title);
 caption(panel,s.tracks.map(t=>t.name).join(" / ")+" · "+(s.method==="bandit"?"Bandit v2":"Hazır kanallar"));
 if(s.video)caption(panel,"Video · "+(s.video.width&&s.video.height?s.video.width+"×"+s.video.height+" · ":"")+(s.video.fps?s.video.fps+" fps · ":"")+s.video.ext.slice(1).toUpperCase()+" · Kayıpsız görüntü aktarımı","mint");
 if(s.layout_source==="inferred")caption(panel,"Kanal etiketleri tahmini. Tek tek dinleyerek sırayı kontrol et.","alert");
 choices(panel,"Konuşma kaynağı",s,"channel",channelOptions("Her replikte otomatik"),lines);
 caption(panel,"Sahne genelinde en güçlü konuşma · "+channelLabel(s.dominant));
 const recuts=elem("div","bar2");panel.append(recuts);
 async function cut(marked){
  const snapshot=rev;
  const next=await api("recut?marked="+marked,p);
  if(snapshot!==rev)return notify("Taslak değişti. Yeniden kesmeyi tekrarla.");
  replace(next);notify("Kaynak kesitleri güncellendi. Kilitli replikler korundu.");
 }
 button(recuts,"Tekrar kes",()=>cut(false));button(recuts,"İşaretlileri kes",()=>cut(true));
 caption(panel,"Zamanı veya kaynağı değiştirince yeniden kes. Bu işlem ses üretmez.");
 const grid=elem("div","mixGrid");panel.append(grid);
 for(const [key,name,min,max,step] of [
  ["voice_db","Konuşma · dB",-60,12],["music_db","Müzik · dB",-60,12],["effects_db","Efekt · dB",-60,12],
  ["duck_db","Arka plan kısma · dB",0,24],["attack_ms","Kısma · ms",0,2000,1],["release_ms","Geri açma · ms",0,4000,1],
  ["peak_db","Tepe sınırı · dB",-12,0]
 ])mixNumber(grid,name,s,key,min,max,step);
 toggleMix(panel,"Konuşmanın girişini hizala",s,"align",true);
 toggleMix(panel,"Kaynakla ses düzeyini eşleştir",s,"match_level",true);
 for(const t of s.tracks){
  const area=elem("details","stem"),heading=elem("summary");
  heading.textContent=channelLabel(t.name)+(t.name==="LFE"?"":" · "+t.speech_db.toFixed(1)+" dB");
  area.append(heading);panel.append(area);
  for(const [key,name] of [["speech","Konuşma"],["music","Müzik"],["effects","Efekt"]])if(key!=="speech"||t.name!=="LFE")listen(area,t[key],name);
  mixNumber(area,"Kanal düzeyi · dB",t,"gain_db",-60,12);
  toggleMix(area,"Kanalı sustur",t,"muted");
 }
 button(panel,"Sahne miksini planla",()=>preview("mix"),"primary");
}
function cueMix(d,c){
 if(!p.scene_mix)return;
 const area=elem("details","stem"),heading=elem("summary");
 heading.textContent="Kaynak ve miks · "+(c.cut_channel||"Kesit bekliyor");area.append(heading);d.append(area);
 const levels=Object.entries(c.channel_db||{}).sort((a,b)=>b[1]-a[1]);
 caption(area,levels.map(([name,db])=>name+" "+db.toFixed(1)+" dB").join(" · "));
 if(hasChannelIssue(c))caption(area,"Kanal seçimini ve kesit zamanını kontrol et.","alert");
 if(cfg.inspect||c.locked)return;
 const grid=elem("div","mixGrid");area.append(grid);
 choices(grid,"Mikste kullan",c,"mix_mode",[["dub","Dublaj"],["original","Orijinal konuşma"],["mute","Konuşmayı sustur"]]);
 if(!c.mix_mode)grid.querySelector("select").value="dub";
 choices(grid,"Kaynak kanalı",c,"source_channel",channelOptions("Sahne ayarı"));
 choices(grid,"Çıkış kanalı",c,"output_channel",channelOptions("Kaynağı izle"));
 mixNumber(grid,"Replik düzeyi · dB",c,"mix_gain_db",-60,12);
 mixNumber(grid,"Giriş kaydırma · ms",c,"mix_offset_ms",-300000,300000,1);
 toggleMix(area,"Otomatik hizalama ve düzey ayarına katıl",c,"mix_auto",true);
 caption(area,"Kaynak değişirse sahne panelinden yeniden kes. Çıkış değişikliği yalnızca miksi etkiler.");
}
