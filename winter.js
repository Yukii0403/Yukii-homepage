// 飘雪只在 About 生成，雪人只在 Home 出现。
const winterMotion = matchMedia("(prefers-reduced-motion: reduce)");
const paperSnow = document.querySelector(".snowfall");
const runner = document.querySelector(".runner");

function scatterSnow() {
    paperSnow.replaceChildren();
    if (winterMotion.matches) return;

    const narrow = innerWidth < 580;
    const count = narrow ? 22 : Math.min(100, Math.max(38, Math.round(innerWidth / 16)));
    for (let i = 0; i < count; i++) {
        const dot = document.createElement("i");
        const crystal = i % 5 === 0;
        const soft = !crystal && i % 3 === 0;
        const size = crystal ? 12 + 9 * Math.random() : soft ? 5 + Math.random() * 4 : 2 + Math.random() * 3;
        const seconds = (crystal ? 15 : soft ? 10 : 20) + Math.random() * 9;
        dot.className = crystal ? "crystal" : soft ? "soft" : "";
        // 远处的小点慢一些，初始高度用负延迟错开。
        const edge = (i % 2 ? "calc(100% - 15px)" : "3px");
        dot.style.setProperty("--x", narrow ? edge : (i + Math.random()) * 100 / count + "%");
        dot.style.setProperty("--size", size + "px");
        dot.style.setProperty("--alpha", (crystal ? .55 : .35) + Math.random() * .25);
        dot.style.setProperty("--drift", (Math.random() - .5) * (narrow ? 13 : 86) + "px");
        dot.style.setProperty("--duration", seconds + "s");
        dot.style.setProperty("--delay", -Math.random() * seconds + "s");
        paperSnow.append(dot);
    }
}

if (paperSnow) {
    scatterSnow();
    winterMotion.addEventListener("change", scatterSnow);
    matchMedia("(max-width: 579px)").addEventListener("change", scatterSnow);
}
if (runner) {
    let timer;
    runner.addEventListener("animationend", event => {
        if (event.animationName !== "cross" || winterMotion.matches) return;
        runner.classList.add("resting");
        timer = setTimeout(() => {
            runner.classList.remove("resting");
        }, 30000 + Math.random() * 30000);
    });
    winterMotion.addEventListener("change", () => {
        clearTimeout(timer);
        runner.classList.remove("resting");
    });
}

// Synthesize a short chime locally on demand.
const singer = document.querySelector(".padoru");
const carol = document.querySelector("#carol");
function bellURL() {
    const rate = 22050, size = rate * 2;
    const data = new DataView(new ArrayBuffer(44 + size * 2));
    const tag = (p, text) => [...text].forEach((v,i) => data.setUint8(p+i,v.charCodeAt(0)));
    const word = (p,n) => data.setUint16(p,n,true);
    const long = (p,n) => data.setUint32(p,n,true);
    tag(0,"RIFF"); long(4,36+size*2); tag(8,"WAVEfmt "); long(16,16);
    word(20,1); word(22,1); long(24,rate); long(28,rate*2); word(32,2); word(34,16);
    tag(36,"data"); long(40,size*2);
    const tones=[659.25,987.77,880,1318.51];
    for (let i=0; i<size; i++) {
        let v=0;
        tones.forEach((hz,n) => {
            const t=i/rate-n*.225;
            if(t>0) v+=Math.min(1, t*150)*Math.exp(-4*t)*Math.sin(2*Math.PI*t*hz);
        });
        data.setInt16(44+2*i,Math.round(9000*v*Math.min(1,(size-i)/800)),true);
    }
    return URL.createObjectURL(new Blob([data.buffer],{type:"audio/wav"}));
}
if (singer && carol) {
    const label = () => singer.setAttribute("aria-label", (carol.paused ? "播放" : "停止") + " 冬日铃声");
    singer.addEventListener("click", () => {
        if (carol.paused) {
            if (!carol.src) carol.src = bellURL();
            carol.currentTime = 0;
            carol.play().catch(label);
        } else {
            carol.pause();
        }
    });
    carol.addEventListener("play", label);
    carol.addEventListener("pause", label);
    window.addEventListener("pagehide", () => carol.pause());
}
