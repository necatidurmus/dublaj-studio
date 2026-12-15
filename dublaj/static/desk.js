"use strict";
// Timeline and quality controls work on cue identities, never the order of the filtered list.
const clampTime=(value,min,max)=>Math.max(min,Math.min(max,value));
function stampTime(ms){
 const n=Math.max(0,Math.round(ms));
 return Math.floor(n/60000)+":"+String(Math.floor(n/1000)%60).padStart(2,"0")+"."+String(n%1000).padStart(3,"0");
}
const quality={
 update(){
  this.timing=new Set();this.collision=new Set();this.eliminated=new Set();
  this.underTarget=new Set();this.unrated=new Set();
  const metric=p.session.metric,metricName={technical:"Teknik",human:"Kişisel",jury:"Jüri",model:"Model"}[metric];
  let graded=0,sum=0,last=null,empty=0,channels=0,identity=0;
  for(const c of p.cues){
   const a=currentTake(c),s=a?.stats;
   if(!a)empty++;
   if(a&&!a.rejected&&a.text===c.text&&(!p.scene_mix||!c.mix_mode||c.mix_mode==="dub")){
    const value=metric==="jury"?juryFor(c,a)?.rank_score:a[{technical:"technical",human:"rating",model:"model_score"}[metric]];
    if(value==null)this.unrated.add(c);
    else{sum+=value;graded++;if(value<p.session.accept)this.underTarget.add(c)}
   }
   if(hasChannelIssue(c))channels++;
   if(s&&Math.max(...["start","end"].map(k=>Math.abs(s["source_"+k+"_delta_ms"]??s[k+"_delta_ms"]??0)))>100)this.timing.add(c);
   if(s?.overlap_ms>0)this.collision.add(c);
   if(last&&c.start<last.end){this.collision.add(c);this.collision.add(last)}
   if(!last||c.end>last.end)last=c;
   let mismatch=false;
   for(const x of c.candidates||[]){
    const j=juryFor(c,x);
    if(!j)continue;
    if(["konuşmacı","konuşmacı farkı"].includes(j.status))mismatch=true;
    if(j.pre_score==null)this.eliminated.add(c);
   }
   if(mismatch)identity++;
  }
  $("qualitySummary").textContent=metricName+" puan · Seçilen "+graded+" adayda ortalama "+(graded?(sum/graded).toFixed(1):"—")+" · Eşiği geçen "+(graded-this.underTarget.size)+" · Kabul "+p.session.accept;
  const bar=$("qualityStrip");bar.replaceChildren();
  for(const [key,title,count] of [["underTarget","Eşik altı",this.underTarget.size],["unrated","Puansız",this.unrated.size],["timing","Sapma >100 ms",this.timing.size],["collision","Çakışma",this.collision.size],
   ["identity","Karakter",identity],["eliminated","Elenen",this.eliminated.size],["channels","Kanal",channels],["empty","Ses bekleyen",empty]]){
   if(key==="channels"&&!p.scene_mix)continue;
   const active=$("filter").value===key;
   const b=button(bar,title,()=>{page=0;$("search").value="";$("filter").value=active?"all":key;lines()});
   b.setAttribute("aria-pressed",String(active));b.disabled=!count&&!active;
   const n=elem("b");n.textContent=count;b.append(n);
  }
 }
};
const overview={left:0,total:1,span:1,zoom:1,boxes:[],selected:0};
function surface(el,h){
 const w=Math.max(1,el.clientWidth),scale=window.devicePixelRatio||1;
 el.width=Math.round(w*scale);el.height=Math.round(h*scale);el.style.height=h+"px";
 const g=el.getContext("2d");g.scale(scale,scale);g.font="11px ui-monospace, monospace";return {g,w};
}
function ruler(g,w,left,span,height){
 const approx=span*90/w,base=10**Math.floor(Math.log10(approx));
 const step=base*([1,2,5,10].find(x=>x*base>=approx)||10);
 for(let ms=Math.ceil(left/step)*step;ms<left+span;ms+=step){
  const x=(ms-left)*w/span;g.fillStyle="#30404b";g.fillRect(x,22,1,height-22);
  g.fillStyle="#a5b6c7";g.fillText(stampTime(ms),x+4,15);
 }
}
function timeline(){
 const v=overview;
 if(!p.cues)return;
 if(v.project!==p.project_id){Object.assign(v,{project:p.project_id,left:0,zoom:1,selected:0})}
 v.selected=Math.max(0,Math.min(v.selected,p.cues.length-1));
 const displayTotal=p.scene_mix?.duration_ms||Math.max(0,...p.cues.map(c=>c.end));
 v.total=Math.max(1,displayTotal);
 v.zoom=clampTime(v.zoom,1,Math.max(1,v.total/200));
 v.span=Math.round(v.total/v.zoom);v.left=clampTime(v.left,0,v.total-v.span);
 $("summary").textContent=p.cues.length+" replik · "+stampTime(displayTotal);
 $("visibleTime").textContent=displayTotal?stampTime(v.left)+" – "+stampTime(v.left+v.span):"0:00.000 – 0:00.000";
 $("panTime").max=v.total-v.span;$("panTime").value=v.left;$("panTime").hidden=v.zoom<=1;
 $("timeEdit").disabled=!p.cues.length;
 const channels=p.scene_mix?.tracks.map(t=>t.name).filter(n=>n!=="LFE");
 const laneNames=channels||[...new Set(p.cues.map(c=>c.speaker))];
 const count=Math.max(1,channels?channels.length:Math.min(4,laneNames.length));
 const h=28+count*23,{g,w}=surface($("timeline"),h);
 ruler(g,w,v.left,v.span,h);v.boxes=[];
 const lanes=new Map(laneNames.map((name,i)=>[name,i%count]));
 for(const [i,c] of p.cues.entries()){
  if(c.end<=v.left||c.start>=v.left+v.span)continue;
  const lane=lanes.get(channels?(c.output_channel||c.cut_channel||p.scene_mix.dominant):c.speaker)||0;
  const x=Math.max(0,(c.start-v.left)*w/v.span),y=26+lane*23;
  const width=Math.max(2,Math.min(w,(c.end-v.left)*w/v.span)-x-2);
  g.fillStyle=["#83eaba","#97bdff","#f8c98c","#cbacff"][lane%4];
  g.globalAlpha=c.locked ? .5 : .88;g.beginPath();g.roundRect(x,y,width,18,3);g.fill();g.globalAlpha=1;
  if(i===v.selected){g.strokeStyle="white";g.strokeRect(x+.5,y+.5,width-1,17)}
  if(width>52){
   g.save();g.beginPath();g.rect(x+3,y,width-6,18);g.clip();g.fillStyle="#101b22";
   g.fillText((channels?laneNames[lane]+" · ":"")+"#"+(i+1)+" "+c.speaker,x+5,y+13);g.restore();
  }
  if(quality.collision?.has(c)||quality.timing?.has(c)){g.fillStyle="#f28270";g.fillRect(x,y+16,width,2)}
  v.boxes.push({x,y,width,i});
 }
}
function bindDesk(){
 const v=overview,el=$("timeline");
 $("timeEdit").onclick=()=>openDesk(v.selected);
 el.onkeydown=e=>{if(e.key==="Enter")openDesk(v.selected)};
 el.onclick=e=>{
  const box=v.boxes.findLast(b=>e.offsetY>=b.y&&e.offsetY<=b.y+20&&e.offsetX>=b.x&&e.offsetX<=b.x+b.width);
  if(box)openDesk(box.i);
 };
 function zoom(next){
  const focus=p.cues[v.selected],mid=focus?(focus.start+focus.end)/2:0;
  const center=mid>=v.left&&mid<=v.left+v.span?mid:v.left+v.span/2;
  v.zoom=Math.max(1,next);v.left=center-v.total/v.zoom/2;timeline();
 }
 $("zoomIn").onclick=()=>zoom(v.zoom*2);$("zoomOut").onclick=()=>zoom(v.zoom/2);
 $("zoomAll").onclick=()=>zoom(1);$("panTime").oninput=e=>{v.left=+e.target.value;timeline()};
}
let waveSession=null;
async function openDesk(i){
 if(waveSession||!p.cues[i])return;
 const original=p.cues[i],c=structuredClone(original),s=p.scene_mix;
 const dialog=$("desk"),canvas=$("wave"),locked=!!(cfg.inspect||c.locked);
 const profile=s&&structuredClone(s),choice=$("waveTake"),adopt=$("waveSelect");
 let take=currentTake(c)||c.candidates.find(a=>!a.rejected&&a.text===c.text)||c.candidates[0];
 choice.replaceChildren(...c.candidates.map((a,k)=>{
  const score=juryFor(c,a)?.rank_score;
  return new Option((c.selected===a.take_id?"✓ ":"")+"Aday "+(k+1)+" · "+a.provider+" · Tur "+a.round+
    (a.rejected?" · Red":"")+(a.text!==c.text?" · Eski metin":"")+(score==null?"":" · Jüri "+score)+(a.rating==null?"":" · Puanım "+a.rating),a.take_id);
 }));
 $("waveChoices").hidden=!take;
 function selected(){
  choice.value=take?.take_id||"";adopt.checked=false;
  adopt.disabled=locked||!take||take.rejected||take.text!==c.text||c.selected===take.take_id;
  $("useWaveChoice").hidden=adopt.disabled;
 }
 selected();
 choice.onchange=()=>{take=c.candidates.find(a=>a.take_id===choice.value);selected();load()};
 const limit=s?.duration_ms||14400000;
 const lower=p.cues[i-1]?.start||0,upper=p.cues[i+1]?.start??limit;
 const baseRev=rev;
 overview.selected=i;timeline();
 document.querySelectorAll("audio").forEach(a=>a.pause());
 $("deskNo").textContent="REPLİK "+String(i+1).padStart(3,"0")+" / "+p.cues.length+(locked?" · Salt okunur":"");
 $("deskTitle").textContent=c.speaker;$("deskText").textContent=c.text;
 $("waveScene").hidden=!s;$("listenMix").hidden=!s;
 $("waveHelp").textContent=locked?"İnceleme modunda ve kilitli repliklerde zamanlar korunur.":
 "Kenarlardan giriş ve bitişi, ortadan tüm aralığı taşı. Shift ile 1 ms hassasiyete geç."+
 (s?" Ön miks yalnız bu repliği ve çıkış kanalının arka planını çalar. Müzik ve efekt düzeyleri tüm sahneye uygulanır.":" Zaman değişikliği klibin kendisini kesmez.");
 $("waveChannel").replaceChildren(...channelOptionsFor(s,"Otomatik"));
 $("waveOutput").replaceChildren(...channelOptionsFor(s,"Kaynağı izle"));
 function channelOptionsFor(scene,title){
  return [new Option(title,""),...(scene?.tracks||[]).filter(t=>t.name!=="LFE").map(t=>new Option(channelLabel(t.name),t.name))];
 }
 const initial=()=>({start:original.start,end:original.end,offset:original.mix_offset_ms||0,gain:original.mix_gain_db||0,
  music:s?.music_db||0,effects:s?.effects_db||0,channel:original.source_channel||"",output:original.output_channel||""});
 let state=initial(),frame=0,drag=null,request=0,play=null,loading=false;
 let tracks=[],view,ctx=null,abort=null;
 const fields={start:"waveStart",end:"waveEnd",gain:"waveGain",offset:"waveOffset",channel:"waveChannel",output:"waveOutput",music:"waveMusic",effects:"waveEffects"};
 let detected=c.detected_channel;
 const autoChannel=()=>locked&&c.cut_channel?c.cut_channel:state.channel||profile?.channel||detected||profile?.dominant;
 const dest=()=>state.output||autoChannel();
 for(const [key,id] of Object.entries(fields))$(id).disabled=locked||(!s&&!["start","end"].includes(key));
 for(const id of ["waveGain","waveOffset"])$(id).parentElement.hidden=!s;
 $("saveDesk").disabled=$("waveReset").disabled=locked;
 $("waveInfo").textContent="";
 const token={};waveSession=token;
 function sync(){
  for(const [key,id] of Object.entries(fields))$(id).value=state[key];
  $("waveInfo").textContent=(state.end-state.start)+" ms"+(s?" · "+autoChannel()+" → "+dest():"")+
   (state.end>(p.cues[i+1]?.start??limit)||state.start<(p.cues[i-1]?.end??0)?" · Çakışma":"");
 }
 function fit(){
  const len=Math.max(80,state.end-state.start),pad=Math.max(250,len*.20);
  const a=tracks.find(x=>x.id==="TR"),tail=a?Math.max(state.end,origin(a)+a.buffer.duration*1000):state.end;
  const from=Math.max(0,Math.min(state.start,a?origin(a):Infinity,(!s&&c.source)?original.start:Infinity)-pad);
  const to=Math.max(tail+pad,state.end+50,!s&&c.source?original.end+pad:0);
  view={from,to,left:from,span:to-from};draw();
 }
 function origin(track){
  if(track.id==="TR")return Math.max(0,state.start+(s?state.offset:0)+autoShift());
  return track.pos;
 }
 function autoShift(){
  const en=tracks.find(t=>t.id==="EN"),tr=tracks.find(t=>t.id==="TR");
  if(!s||!s.align||!c.mix_auto||!en||!tr)return 0;
  return Math.max(-state.start,en.pos+en.first-state.start-tr.first);
 }
 function draw(){
  if(!view||waveSession!==token)return;
  const h=36+Math.max(2,tracks.length)*77;
  const {g,w}=surface(canvas,h),x=t=>(t-view.left)*w/view.span;
  ruler(g,w,view.left,view.span,h);
  g.fillStyle="#7bf2bf13";g.fillRect(x(state.start),22,x(state.end)-x(state.start),h-22);
  for(const [lane,t] of tracks.entries()){
   const mid=68+lane*77,rate=t.buffer.sampleRate/1000,data=t.buffer.getChannelData(0);
   const pos=origin(t),per=rate*view.span/w;
   g.fillStyle="#31414c";g.fillRect(0,mid,w,1);g.fillStyle=t.color;
   for(let px=0;px<w;px++){
    const a=Math.floor((view.left-pos)*rate+px*per),b=Math.min(data.length,Math.ceil(a+per));
    if(b<=0||a>=data.length)continue;
    let low=0,high=0;
    for(let j=Math.max(0,a);j<b;j+=Math.max(1,Math.floor(per/100))){
     low=Math.min(low,data[j]);high=Math.max(high,data[j]);
    }
    g.fillRect(px,mid-high*27,1,Math.max(1,(high-low)*27));
   }
   g.fillStyle=t.color;g.fillText(t.name,8,mid-26);
  }
  for(const [ms,label] of [[state.start,"Giriş"],[state.end,"Bitiş"]]){
   const left=x(ms);g.fillStyle="#f4d58f";g.fillRect(left-1,22,2,h-22);g.fillRect(left-5,22,10,9);
  }
  if(play)moveCursor();
  else{
   $("deskClock").textContent=stampTime(state.start)+" – "+stampTime(state.end);
   $("playhead").hidden=true;
  }
  $("wavePan").max=Math.round(view.to-view.from-view.span);$("wavePan").value=view.left-view.from;
  $("wavePan").disabled=view.span>=view.to-view.from-1;
 }
 function moveCursor(){
   const elapsed=(ctx.currentTime-play.when)*1000;
   const cursor=play.from+Math.max(0,elapsed);
   $("deskClock").textContent=stampTime(cursor);
   $("playhead").hidden=false;
   $("playhead").style.left=((cursor-view.left)/view.span*100)+"%";
 }
 function stop(){
  cancelAnimationFrame(frame);
  const prev=play;play=null;
  for(const node of prev?.nodes||[])try{node.stop()}catch{}
  prev?.bus?.disconnect();
  draw();
 }
 async function load(){
  stop();const seq=++request;
  abort?.abort();abort=new AbortController();loading=true;
  tracks=[];fit();
  const opts=[];
  $("waveStatus").textContent="Kesit okunuyor…";
  for(const id of ["listenEN","listenTR","listenMix"])$(id).disabled=true;
  if(s&&!locked&&!state.channel&&!s.channel){
   detected=c.detected_channel;
   if(!detected||state.start!==c.cut_span?.[0]||state.end!==c.cut_span?.[1]){
    try{
     const levels=await api("channel-levels",{scene:s,start:state.start,end:state.end});
     if(seq!==request||waveSession!==token)return;
     detected=levels.channel;
    }catch(e){
     if(seq===request&&waveSession===token){loading=false;$("waveStatus").textContent=e.message}
     return;
    }
   }
   sync();
  }
  const lo=Math.max(0,state.start-5000),hi=Math.min(limit,state.end+5000);
  const src=s?.tracks.find(t=>t.name===autoChannel()),out=s?.tracks.find(t=>t.name===dest());
  if(src||c.source)opts.push(["EN","Kaynak"+(src?" · "+src.name:""),"#91baff",src?.speech||c.source,src?lo:original.start,!!src]);
  if(take)opts.push(["TR","Dublaj · "+(choice.selectedIndex+1),"#8ef2c1",take.audio,state.start,false]);
  if(out)opts.push(["music","Müzik · "+out.name,"#dbb4ff",out.music,lo,true],["effects","Efekt · "+out.name,"#ffc985",out.effects,lo,true]);
  $("waveStatus").textContent=opts.length?"Sesler okunuyor…":"Bağlı ses yok";
  for(const id of ["listenEN","listenTR","listenMix"])$(id).disabled=true;
  if(opts.length)try{ctx??=new AudioContext({sampleRate:48000})}
  catch{loading=false;$("waveStatus").textContent="Tarayıcı ses motoru açılamadı.";return}
  const results=await Promise.allSettled(opts.map(async([id,name,color,key,pos,slice])=>{
   const url=slice?"/api/segment/"+key+"?start="+lo+"&end="+hi:"/api/takes/"+key;
   const res=await fetch(url,{signal:abort.signal});
   if(!res.ok)throw Error("Kayıt okunamadı");
   const buffer=await ctx.decodeAudioData(await res.arrayBuffer()),data=buffer.getChannelData(0);
   const start=slice?Math.max(0,Math.round((state.start-pos)*buffer.sampleRate/1000)):0;
   const end=slice?Math.min(data.length,Math.round((state.end-pos)*buffer.sampleRate/1000)):data.length;
   let first=start,sum=0;
   while(first<end&&Math.abs(data[first])<.012)first++;
   for(let k=start;k<end;k++)sum+=data[k]**2;
   return {id,name,color,pos,buffer,first:(first===end?start:first)*1000/buffer.sampleRate,rms:Math.sqrt(sum/Math.max(1,end-start))};
  }));
  if(seq!==request||waveSession!==token)return;
  tracks=results.filter(r=>r.status==="fulfilled").map(r=>r.value);loading=false;
  $("waveStatus").textContent=results.length!==tracks.length?"Bazı kayıtlar okunamadı":tracks.length?tracks.length+" ses katmanı":"Bağlı ses yok";
  $("listenEN").disabled=!tracks.some(t=>t.id==="EN");$("listenTR").disabled=!tracks.some(t=>t.id==="TR");
  $("listenMix").disabled=!s||!tracks.some(t=>t.id==="music")||!tracks.some(t=>t.id==="effects");
  fit();
 }
 function setGains(){
  if(!play)return;
  const output=s?.tracks.find(t=>t.name===dest());
  const en=tracks.find(t=>t.id==="EN"),tr=tracks.find(t=>t.id==="TR");
  for(const [id,node] of play.gains){
   let db=0;
   if(play.mode==="mix"){
    db=output.gain_db+(id==="music"?state.music:id==="effects"?state.effects:s.voice_db+state.gain);
    if(id==="TR"&&s.match_level&&c.mix_auto&&en?.rms&&tr?.rms)db+=clampTime(20*Math.log10(en.rms/tr.rms),-9,9);
   }
   node.gain.setTargetAtTime(10**(db/20),ctx.currentTime,.012);
  }
 }
 async function listenTo(mode){
  if(loading||!ctx||waveSession!==token)return;
  stop();await ctx.resume();
  if(waveSession!==token||play||loading)return;
  document.querySelectorAll("audio").forEach(a=>a.pause());
  const mix=mode==="mix",voice=adopt.checked?"TR":c.mix_mode==="original"?"EN":c.mix_mode==="mute"?null:"TR";
  if(mix&&voice&&!tracks.some(t=>t.id===voice))notify("Konuşma kaydı yok. Yalnızca arka plan çalınıyor.");
  if(mix&&s.tracks.find(t=>t.name===dest())?.muted)return notify("Bu çıkış kanalı susturulmuş.");
  const use=tracks.filter(t=>mix?[voice,"music","effects"].includes(t.id):t.id===mode);
  const tr=use.find(t=>t.id==="TR");
  if(!use.length)return;
  const mixStart=tr?origin(tr):Math.max(0,state.start+state.offset);
  const from=mode==="TR"?origin(tr):mix?Math.max(0,Math.min(mixStart,state.start)-300):s?state.start:original.start;
  const until=mode==="TR"?from+tr.buffer.duration*1000:mix?Math.max(state.end,tr?origin(tr)+tr.buffer.duration*1000:state.end+state.offset)+300:s?state.end:original.start+use[0].buffer.duration*1000;
  const session={from,when:ctx.currentTime+.04,mode,nodes:[],gains:new Map()};
  play=session;
  const bus=ctx.createDynamicsCompressor();bus.threshold.value=-2;bus.ratio.value=16;bus.knee.value=0;
  bus.connect(ctx.destination);
  for(const t of use){
   const bed=["music","effects"].includes(t.id);
   const src=ctx.createBufferSource(),amp=ctx.createGain(),duck=ctx.createGain();
   let pos=origin(t),offset=Math.max(0,from-pos);
   if(s&&t.id==="EN"){
    offset=Math.max(offset,state.start-pos);
    if(mix)pos+=mixStart-state.start;
   }
   const start=Math.max(from,pos+offset),end=Math.min(until,pos+t.buffer.duration*1000,t.id==="EN"&&s?state.end+(mix?mixStart-state.start:0):Infinity);
   if(end<=start)continue;
   src.buffer=t.buffer;src.connect(amp).connect(duck).connect(bus);
   if(bed&&use.some(x=>x.id===voice)){
    const at=ms=>session.when+Math.max(0,ms-from)/1000,down=10**(-s.duck_db/20);
    const lo=mixStart,hi=tr?lo+tr.buffer.duration*1000:lo+state.end-state.start;
    duck.gain.setValueAtTime(1,at(lo-s.attack_ms));
    duck.gain.linearRampToValueAtTime(down,at(lo));
    duck.gain.setValueAtTime(down,at(hi));
    duck.gain.linearRampToValueAtTime(1,at(hi+s.release_ms));
   }
   session.gains.set(t.id,amp);session.nodes.push(src);
   src.start(session.when+(start-from)/1000,(start-pos)/1000,(end-start)/1000);
  }
  setGains();
  const tick=()=>{
   if(play!==session)return;
   if(ctx.currentTime>=session.when+(until-from)/1000){
    stop();if($("repeatDesk").checked&&session.nodes.length)listenTo(mode);return;
   }
   moveCursor();frame=requestAnimationFrame(tick);
  };
  session.bus=bus;tick();
 }
 function zoom(k){
  const center=view.left+view.span/2;
  view.span=clampTime(view.span*k,Math.min(100,view.to-view.from),view.to-view.from);
  view.left=clampTime(center-view.span/2,view.from,view.to-view.span);draw();
 }
 function edge(x){
  const a=(state.start-view.left)*canvas.clientWidth/view.span,b=(state.end-view.left)*canvas.clientWidth/view.span;
  if(Math.min(Math.abs(x-a),Math.abs(x-b))<=12)return Math.abs(x-a)<Math.abs(x-b)?"start":"end";
  return x>a&&x<b?"move":null;
 }
 function changeBounds(key,value){
  if(key==="start")state.start=clampTime(value,Math.max(lower,state.end-300000),Math.min(upper,state.end-80));
  else if(key==="end")state.end=clampTime(value,state.start+80,Math.min(limit,state.start+300000));
  sync();draw();
 }
 canvas.onpointerdown=e=>{
  if(locked||loading||e.button!==0)return;
  const key=edge(e.offsetX);if(!key)return;
  stop();canvas.setPointerCapture(e.pointerId);drag={x:e.clientX,key,start:state.start,end:state.end};
 };
 canvas.onpointermove=e=>{
  if(locked)return;
  if(!drag){const key=edge(e.offsetX);canvas.style.cursor=key==="move"?"grab":key?"ew-resize":"default";return}
  const step=e.shiftKey?1:10;
  const delta=Math.round((e.clientX-drag.x)*view.span/canvas.clientWidth/step)*step;
  if(drag.key==="move"){
   const move=clampTime(delta,lower-drag.start,Math.min(limit-drag.end,upper-drag.start));
   state.start=drag.start+move;state.end=drag.end+move;sync();draw();
  }else changeBounds(drag.key,drag[drag.key]+delta);
 };
 canvas.onpointercancel=()=>{if(drag){state.start=drag.start;state.end=drag.end;drag=null;sync();draw()}};
 canvas.onpointerup=()=>{if(!drag)return;drag=null;if(s)load();else fit()};
 for(const [key,id] of Object.entries(fields)){
  const input=$(id);
  input.oninput=()=>{
   if(locked||!["music","effects","gain"].includes(key)||!input.validity.valid||!input.value)return;
   state[key]=+input.value;setGains();
  };
  input.onchange=()=>{
   if(locked)return;
   if(["channel","output"].includes(key)){state[key]=input.value;sync();load();return}
   if(!Number.isFinite(input.valueAsNumber)){sync();return}
   const n=clampTime(input.valueAsNumber,+input.min,+input.max||limit);
   if(key==="start"||key==="end"){
    stop();changeBounds(key,Math.round(n));if(s)load();else fit();
   }else{
    state[key]=key==="offset"?Math.round(n):n;
    if(key==="offset"){stop();fit()}else setGains();
    sync();
   }
  };
 }
 $("listenEN").onclick=()=>listenTo("EN");$("listenTR").onclick=()=>listenTo("TR");$("listenMix").onclick=()=>listenTo("mix");
 $("stopDesk").onclick=stop;$("waveLess").onclick=()=>zoom(2);$("waveMore").onclick=()=>zoom(.5);
 $("waveFit").onclick=fit;$("wavePan").oninput=e=>{view.left=view.from+(+e.target.value);draw()};
 $("waveReset").onclick=()=>{state=initial();take=currentTake(c)||c.candidates[0];selected();sync();load()};
 $("closeDesk").onclick=()=>dialog.close();
 $("saveDesk").onclick=async()=>{
  if(locked)return;
  stop();$("saveDesk").disabled=true;
  try{
   const saveState={...state};
   const updated=structuredClone(c);
   updated.start=state.start;updated.end=state.end;
   if(adopt.checked&&!adopt.disabled&&take&&!take.rejected&&take.text===c.text){
    updated.selected=take.take_id;updated.take=take.provider==="recording"?take.raw:null;
    if(s)updated.mix_mode="dub";
   }
   if(s){
    Object.assign(updated,{source_channel:state.channel||null,output_channel:state.output||null,mix_gain_db:state.gain,mix_offset_ms:state.offset});
    if(state.start!==c.start||state.end!==c.end||state.channel!==(c.source_channel||"")||!c.cut_span||c.cut_channel!==autoChannel()){
     const result=await api("recut",{...p,cues:[updated]});
     Object.assign(updated,result.cues[0]);
    }
   }
   if(waveSession!==token)return;
   if(rev!==baseRev||p.cues[i]!==original)return notify("Taslak değişti. Editörü yeniden aç.");
   backup();p.cues[i]=updated;
   if(s){s.music_db=saveState.music;s.effects_db=saveState.effects;sceneControls()}
   dialog.close();lines();persist();notify("Replik #"+(i+1)+" güncellendi.");
  }finally{if(waveSession===token)$("saveDesk").disabled=false}
 };
 const observer=new ResizeObserver(()=>draw());
 dialog.onclose=()=>{
  observer.disconnect();stop();request++;abort?.abort();ctx?.close();tracks=[];waveSession=null;dialog.onclose=null;
  for(const node of dialog.querySelectorAll("input,select,button"))node.oninput=node.onchange=node.onclick=null;
  canvas.onpointerdown=canvas.onpointermove=canvas.onpointercancel=canvas.onpointerup=null;
 };
 dialog.showModal();observer.observe($("deskPlot"));sync();await load();
}
