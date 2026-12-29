(() => {
"use strict";
const $ = id => document.getElementById(id);
const audio = $("bgm"), sheet = $("sheet"), violin = $("violin");
const quoteEl = document.querySelector(".quote"), creditEl = document.querySelector(".quote-credit");
const quoteCopy = [quoteEl.textContent, quoteEl.lang, creditEl.textContent];
const tracks = playlist.map((song, id) => ({...song, id, lines: [], blob: null, broken:false}));
const ready = s => !!(s.blob || s.file) && !s.broken;
let lastMessage = "按歌名或 01–12 批量匹配，也可以点 ＋ 单独选一首。";
const playable = () => tracks.filter(ready).map(s => s.id);
let current = null, pending = [], history = [], forward = [], songURL, target = null;
let generation = 0, storage, mode = "";
const motion = matchMedia("(prefers-reduced-motion: reduce)");
const say = msg => $("notice").textContent = lastMessage = msg;
const title = s => s.title + " — " + s.artist;
const remember = $("remember");
const getPref = key => {try { return localStorage.getItem("yukii."+key); } catch {return null;}};
const pref = (key,value) => {try {localStorage.setItem("yukii."+key,value);} catch {}};
remember.checked = getPref("remember") !== "no";
$("volume").value = getPref("volume") ?? "60";

// 文件保存在浏览器本地。若隐私模式或磁盘配额不允许，仍可临时播放。
function storeSong(s) {
    if (!storage || !remember.checked) return;
    try {
        const tx = storage.transaction("audio","readwrite");
        tx.onabort = () => say("无法永久保存这首歌，本次仍可播放。");
        const db = tx.objectStore("audio");
        if (!s.blob && !s.lines.length) db.delete(s.id);
        else db.put({blob:s.blob,lines:s.lines}, s.id);
    } catch { say("保存失败，本次仍可播放。"); }
}
function openDB() {
    return new Promise(resolve => {
        const fail = () => { remember.disabled=true; remember.checked=false; resolve(); };
        try {
            const req = indexedDB.open("Yukii.music.v1",1);
            req.onupgradeneeded = () => req.result.createObjectStore("audio");
            req.onerror = req.onblocked = fail;
            req.onsuccess = () => {
                storage = req.result;
                if (!remember.checked) return resolve();
                const tx = storage.transaction("audio");
                const cursor = tx.objectStore("audio").openCursor();
                cursor.onsuccess = () => {
                    const item = cursor.result;
                    if (!item) return;
                    const s = tracks[item.key];
                    if (s && !s.modified) Object.assign(s,item.value);
                    item.continue();
                };
                tx.oncomplete = resolve;
                tx.onabort = fail;
            };
        } catch { fail(); }
    });
}
remember.onchange = () => {
    pref("remember",remember.checked?"yes":"no");
    if (!storage) return;
    if (remember.checked) tracks.forEach(storeSong);
    else {
        storage.transaction("audio","readwrite").objectStore("audio").clear();
        say("已清除浏览器中的歌曲缓存，本次仍可播放。");
    }
};

// 同一个时间点接受 mm:ss、mm:ss.xx 和 mm:ss.xxx，支持一行多个时间戳。
function parseLRC(text) {
    const offset = Number(text.match(/\[offset:([+-]?\d+)\]/i)?.[1] || 0) / 1000;
    const list = [];
    for (const line of text.split(/\r?\n/)) {
        const stamp = /\[(\d+):(\d+(?:[.:]\d+)?)\]/g;
        const lyric = line.replace(stamp,"").trim();
        for (const m of line.matchAll(stamp)) list.push({
            at: Number(m[1])*60 + Number(m[2].replace(":",".")) - offset, lyric
        });
    }
    return list.sort((a,b) => a.at-b.at);
}
const key = s => s.normalize("NFKD").toLowerCase().replace(/[^\p{L}\p{N}]/gu,"");
const base = f => f.name.replace(/\.[^.]*$/,"");
function identify(file) {
    const name = base(file), normalized = key(name);
    const hit = tracks.filter(s => normalized.includes(key(s.title)))
        .sort((a,b) => b.title.length-a.title.length)[0];
    if (hit) return hit;
    const n = name.trim().match(/^(0?[1-9]|1[0-2])(?:[ ._-]|$)/);
    return n ? tracks[Number(n[1])-1] : null;
}
function choose(id=null) {
    target=id;
    $("picker").value="";
    $("picker").click();
}
$("picker").onchange = e => importFiles([...e.target.files],target);
async function importFiles(files,assigned=null) {
    await dbReady;
    let loaded=0,lyrics=0,miss=[];
    const used=new Set();
    for (const f of files) {
        const s=assigned===null ? identify(f) : tracks[assigned];
        const lrc=/\.lrc$/i.test(f.name);
        const tag=s?.id + (lrc?"l":"a");
        if (!s || used.has(tag) || !(lrc || f.type.startsWith("audio/") || /\.(mp3|wav|m4a|flac|opus|ogg|aac|webm)$/i.test(f.name))) {
            miss.push(f.name); continue;
        }
        if (lrc) {
            const lines=parseLRC(await f.text());
            if (!lines.length) { miss.push(f.name); continue; }
            s.lines=lines; lyrics++;
        } else {
            if (s===current) stopTrack();
            s.blob=f; s.broken=false; loaded++;
        }
        s.modified=true;
        used.add(tag);
        storeSong(s);
    }
    pending=[]; forward=[];
    say("已导入 "+loaded+" 首音乐、"+lyrics+" 份歌词。"+(miss.length?
        "未匹配或重复的文件 "+miss.slice(0,2).join("、")+"，请在对应行单独添加。":""));
    renderList();
    update();
}

// 防止文件拖放触发浏览器跳转，仅在歌单内接受导入。
document.addEventListener("dragover",e=>{
    if(e.dataTransfer.types.includes("Files")) e.preventDefault();
});
document.addEventListener("drop",e=>{
    if(!e.dataTransfer.types.includes("Files")) return;
    e.preventDefault();
    if(sheet.open && sheet.contains(e.target)) importFiles([...e.dataTransfer.files]);
});

function makeButton(label,cls,action) {
    const btn=document.createElement("button");
    btn.type="button"; btn.className=cls; btn.textContent=label;
    btn.onclick=action;
    return btn;
}
function renderList() {
    const total=playable().length;
    $("count").textContent="共 "+tracks.length+" 首　·　已就绪 "+total+" 首";
    $("shuffle").disabled=!total;
    const list=$("songs");
    list.replaceChildren();
    for (const s of tracks) {
        const li=document.createElement("li");
        if (current===s) li.className="current";
        const row=makeButton("","entry",()=>{
            if (!ready(s)) return choose(s.id);
            sheet.close();
            if (current===s) toggle();
            else {
                if(!pending.length) pending=shuffled();
                pending=pending.filter(id=>id!==s.id);
                forward=[];
                start(s.id);
            }
        });
        const name=document.createElement("strong"),artist=document.createElement("small");
        name.textContent=s.title;
        artist.textContent=s.artist+(s.lines.length?" · LRC":"")+(s.broken?" · 无法解码":"");
        row.append(name,artist);
        const edit=makeButton(ready(s)?"换歌 / LRC":"＋","edit",()=>choose(s.id));
        edit.setAttribute("aria-label","导入 "+s.title+" 的音乐或歌词");
        li.append(row,edit);
        if (s.blob || s.lines.length) {
            const remove=makeButton("×","remove",()=>{
                if (current===s) stopTrack();
                s.blob=null; s.lines=[]; s.broken=false; s.modified=true;
                storeSong(s); pending=[]; renderList();
                say("已从本歌单移除，原文件保留。");
            });
            remove.setAttribute("aria-label","移除 "+s.title+" 的本地文件");
            li.append(remove);
        }
        list.append(li);
    }
}
function openList() {
    renderList();
    $("notice").textContent=lastMessage;
    if(!sheet.open) sheet.showModal();
}
$("add").onclick=()=>choose();
$("close").onclick=()=>sheet.close();
sheet.onclick=e=>{
    if(e.target!==sheet) return;
    const r=sheet.getBoundingClientRect();
    if(e.clientX<r.left || e.clientX>r.right || e.clientY<r.top || e.clientY>r.bottom) sheet.close();
};
$("now").onclick=toggle;
$("export").onclick=()=>{
    const data=playlist.map((item,i)=>{
        const file=tracks[i].blob?.name || item.file;
        return file ? {...item,file} : item;
    });
    if(!data.some(s=>s.file)) return say("请先导入歌曲。");
    const names=data.map(s=>s.file).filter(Boolean);
    if(new Set(names).size!==names.length) return say("有同名歌曲，请将文件分别改名后再导入。");
    const js="// 音频文件请放在 assets/music/，文件名大小写需一致。\nconst playlist = "+JSON.stringify(data,null,4)+";\n";
    const link=document.createElement("a");
    link.download="playlist.js";
    link.href=URL.createObjectURL(new Blob([js],{type:"text/javascript;charset=utf-8"}));
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),5000);
    say("将导出的 playlist.js 替换到网站根目录，原音频复制到 assets/music/。");
};
const dbReady=openDB().then(()=>{
    renderList();
    update();
});

// 洗牌袋。每一轮只取一次，下一轮的第一首也避开上一轮的最后一首。
function shuffled(exclude) {
    const ids=playable();
    for(let i=ids.length-1;i>0;i--) {
        const j=Math.floor(Math.random()*(i+1));
        [ids[i],ids[j]]=[ids[j],ids[i]];
    }
    if(ids.length>1 && ids[0]===exclude) [ids[0],ids[1]]=[ids[1],ids[0]];
    return ids;
}
function next() {
    if(!playable().length) {
        stopTrack();
        say("没有可播放的音频。请拖入歌曲，或检查 assets/music/ 里的文件。");
        return;
    }
    while(forward.length) {
        const id=forward.pop();
        if(ready(tracks[id])) return start(id);
    }
    pending=pending.filter(id=>ready(tracks[id]));
    if(!pending.length) pending=shuffled(current?.id);
    start(pending.shift());
}
$("shuffle").onclick=()=>{sheet.close();pending=[];forward=[];next();};
$("next").onclick=next;
$("prev").onclick=()=>{
    while(history.length){
        const id=history.pop();
        if(!ready(tracks[id])) continue;
        if(current) forward.push(current.id);
        return start(id,false);
    }
    if(current) audio.currentTime=0;
};
let context, analyser, samples, raf;
function analyserOn() {
    if(!window.AudioContext || (location.protocol==="file:" && tracks.some(s=>s.file))) return;
    try {
        if(!context) {
            context=new AudioContext();
            const node=context.createMediaElementSource(audio);
            node.connect(context.destination);
            analyser=context.createAnalyser();
            node.connect(analyser);
            analyser.fftSize=512;
            samples=new Uint8Array(analyser.frequencyBinCount);
        }
        if(context.state==="suspended") context.resume().catch(()=>{});
    } catch { /* 无分析器时保留静态琴弦高光 */ }
}
function glow() {
    cancelAnimationFrame(raf);
    if(audio.paused || motion.matches || !analyser || document.body.classList.contains("reading")) return;
    analyser.getByteFrequencyData(samples);
    let sum=0;
    for(let i=1;i<45;i++) sum+=samples[i];
    violin.style.setProperty("--level", Math.min(1,.23+sum/5800));
    raf=requestAnimationFrame(glow);
}
// 淡入从真正开始出声的 playing 事件计时，取消旧定时器可平滑反向。
let gain=0, fadeTimer, desired=false, sounding=false, waitingForDB=false;
function fadeTo(end,done){
    clearInterval(fadeTimer);
    const start=performance.now(), from=gain;
    const duration=1500*Math.abs(end-from);
    function step(){
        const t=duration?Math.min(1,(performance.now()-start)/duration):1;
        gain=from+(end-from)*t;
        volume();
        if(t===1){clearInterval(fadeTimer);done?.();}
    }
    fadeTimer=setInterval(step,25);
    step();
}
function resetGain(){
    clearInterval(fadeTimer);
    gain=0;
    sounding=false;
    volume();
}
function stopTrack(){
    generation++;
    desired=false;
    resetGain();
    audio.pause();
    current=null;
    audio.removeAttribute("src"); audio.load();
    if(songURL) URL.revokeObjectURL(songURL);
    songURL=null; history=[]; pending=[]; forward=[];
    update();
}
function failed(token){
    // 同一个文件的 error 和 play() 拒绝可能先后抵达，只跳过一次。
    if(token!==generation || !current || current.broken) return;
    current.broken=true;
    if(desired) next();
    else stopTrack();
    if(sheet.open) renderList();
}
function play(){
    analyserOn();
    desired=true;
    const token=generation;
    if(sounding&&!audio.paused) {fadeTo(1);update();return;}
    audio.play().catch(e=>{
        if(token!==generation||!desired||e.name==="AbortError") return;
        if(e.name==="NotAllowedError"){
            desired=false;update();say("浏览器限制了播放，请重新点击小提琴。");return;
        }
        failed(token);
    });
    update();
}
function start(id,save=true){
    if(current && current.id!==id && save && ready(current)) history.push(current.id);
    if(history.length>80) history.shift();
    generation++;
    resetGain();
    if(songURL) URL.revokeObjectURL(songURL);
    current=tracks[id];
    songURL=current.blob ? URL.createObjectURL(current.blob) : null;
    audio.src=songURL || "assets/music/"+encodeURIComponent(current.file);
    play();
    if(sheet.open) renderList();
}
function toggle(){
    if(!current){
        // 上一次全都失败时，允许用户修复文件后再次点击重试。
        if(!playable().length) tracks.forEach(s=>s.broken=false);
        if(playable().length) return next();
        if(waitingForDB) return;
        waitingForDB=true;
        dbReady.then(()=>{
            waitingForDB=false;
            if(!current) next();
        });
        return;
    }
    if(!desired) return play();
    desired=false;
    update();
    fadeTo(0,()=>{if(!desired) audio.pause();});
}
// A fresh install has no bundled recordings. Open the picker panel on first use.
violin.onclick=async () => {
    await dbReady;
    if (!current && !playable().length) return openList();
    toggle();
};
$("toggle").onclick=toggle;
audio.onplaying=()=>{
    if(!desired) return;
    sounding=true;
    fadeTo(1);
    update();
};
audio.onpause=()=>{
    if(!audio.paused || audio.ended) return;
    desired=false;
    resetGain();
    update();
};
audio.onended=()=>{
    if(!audio.ended) return;
    if(desired) next();
    else {resetGain();update();}
};
audio.onerror=()=>{if(audio.error && current) failed(generation);};

const clock=n=>Math.floor(n/60)+":"+String(Math.floor(n%60)).padStart(2,"0");
function syncText(){
    const t=audio.currentTime||0;
    $("seek").value=audio.duration?t/audio.duration*1000:0;
    $("clock").textContent=clock(t);
    const line=document.body.classList.contains("playing") && current?.lines.findLast(l=>l.at<=t)?.lyric;
    const str=line||quoteCopy[0];
    if(quoteEl.textContent!==str) {
        quoteEl.textContent=str;
        quoteEl.lang=line?(/[\u3040-\u30ff]/.test(str)?"ja":/[\u4e00-\u9fff]/.test(str)?"zh":"en"):quoteCopy[1];
        creditEl.hidden=!!line;
    }
}
audio.ontimeupdate=audio.onloadedmetadata=syncText;
$("seek").oninput=()=>{if(isFinite(audio.duration)) audio.currentTime=audio.duration*Number($("seek").value)/1000;};
function update(){
    const active=desired && sounding && !!current && ready(current) && !audio.paused && !audio.ended;
    $("music").hidden=!current;
    $("song").textContent=current?title(current):"打开歌单";
    $("toggle").querySelector("path").setAttribute("d",active?"M4 3h4v14H4zm8 0h4v14h-4z":"M5 3v14l12-7z");
    const tip=desired?"暂停":current?"继续播放":"随机播放";
    $("toggle").setAttribute("aria-label",tip);
    violin.setAttribute("aria-label",current?tip+" · "+title(current):"随机播放音乐");
    violin.setAttribute("aria-pressed",String(desired));
    document.body.classList.toggle("playing",active);
    document.body.classList.toggle("festive",active && !!current.christmas);
    syncText();glow();weather();
}
function volume(){
    const v=Number($("volume").value)/100;
    audio.volume = gain * v * ($("carol").paused ? 1 : 0.22);
    $("mute").classList.toggle("silent",!v);
    $("mute").setAttribute("aria-label",v?"静音":"恢复音量");
}
$("volume").oninput=()=>{pref("volume",$("volume").value);volume();};
let oldVolume=60;
$("mute").onclick=()=>{
    const v=Number($("volume").value);
    if(v) oldVolume=v;
    $("volume").value=v?0:oldVolume;
    $("volume").oninput();
};
for(const evt of ["play","pause","ended"]) $("carol").addEventListener(evt,volume);
volume();

// 只在歌曲播放时添加前景雪。借用 About 的雪花样式，保持正文可点击。
function weather(){
    const type=motion.matches||!document.body.classList.contains("playing")?"":current.winter?"ice":current.christmas?"gold":"";
    if(mode===type) return;
    mode=type;
    $("song-snow")?.remove();
    if(!type) return;
    const snow=document.createElement("div");
    snow.className="snowfall "+type;
    snow.id="song-snow"; snow.setAttribute("aria-hidden","true");
    const count=Math.min(65,Math.max(24,Math.round(innerWidth/22)));
    for(let i=0;i<count;i++) {
        const dot=document.createElement("i");
        const crystal=i%6===0;
        dot.className=crystal?"crystal":i%3===1?"soft":"";
        const seconds=(type==="ice"?18:10)+Math.random()*8;
        dot.style.cssText="--x:"+((i+Math.random())*100/count)+"%;--drift:"+((Math.random()-.5)*98)+"px;--size:"+((crystal?11:2)+Math.random()*(crystal?6:3.5))+"px;--alpha:"+(.34+Math.random()*.34)+";--duration:"+seconds+"s;--delay:"+(-Math.random()*seconds)+"s";
        snow.append(dot);
    }
    document.body.append(snow);
}
motion.addEventListener("change",()=>{weather();glow();});

// 让音频留在首页。带着音乐浏览时，在独立的阅读区域打开原来的三个页面。
// 即使双击 HTML 从本地打开，也不需要服务器或跨文件 fetch。
const reading=$("reading");
const routes={about:"About",blog:"Blog",album:"Album"};
let scrollYHome=0;
function showRoute(){
    const page=location.hash.slice(1);
    if(page==="music") {
        window.history.replaceState(null,"",location.href.split("#")[0]);
        openList();
    }
    const inside=Object.hasOwn(routes,page);
    if(inside&&!document.body.classList.contains("reading")) {
        scrollYHome=scrollY;
        $("carol").pause();
    }
    document.body.classList.toggle("reading",inside);
    document.querySelectorAll("body>header,body>main").forEach(el=>el.inert=inside);
    reading.hidden=!inside;
    reading.replaceChildren();
    document.title="Yukii · "+(inside?routes[page]:"Home");
    if(inside) {
        const frame=document.createElement("iframe");
        frame.name="yukii-reading";frame.title=routes[page];frame.src=page+".html";
        reading.append(frame);
    } else {
        window.scrollTo(0,scrollYHome);
    }
    update();
}
document.addEventListener("click",e=>{
    const a=e.target.closest("a");
    if(!a||!current||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||e.defaultPrevented||e.button) return;
    const dest=a.getAttribute("href")?.match(/^(index|about|blog|album)\.html$/);
    if(!dest) return;
    e.preventDefault();
    if(dest[1]!=="index") location.hash=dest[1];
});
window.addEventListener("message",e=>{
    if(e.source!==reading.firstElementChild?.contentWindow) return;
    const page=e.data?.yukiiPage;
    if(page==="index") location.hash="";
    else if(Object.hasOwn(routes,page)) {
        // A cached inner page may have navigated without updating the parent hash.
        if(location.hash==="#"+page) showRoute();
        else location.hash=page;
    }
});
window.addEventListener("hashchange",showRoute);
if(location.hash) showRoute();
})();
