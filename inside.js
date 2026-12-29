// 只有首页播放器正在承载本站内页时才接管普通导航。
if (parent !== window && window.name === "yukii-reading") {
    document.addEventListener("click", e => {
        const link = e.target.closest("a");
        if (!link || e.defaultPrevented || e.button || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
        const page = link.getAttribute("href").match(/^(index|about|blog|album)\.html$/);
        if (!page) return;
        e.preventDefault();
        parent.postMessage({ yukiiPage: page[1] }, "*");
    });
}
