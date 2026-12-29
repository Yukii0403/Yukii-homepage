// A music session loads inner pages in an iframe. Only the visible page counts.
(() => {
    const page = document.currentScript.dataset.page;
    if (!/^https?:$/.test(location.protocol)) return;
    let shown = false;
    function count() {
        if (page === "home" && document.body.classList.contains("reading")) {
            shown = false;
            return;
        }
        if (shown) return;
        shown = true;
        fetch("/api/album/views/" + page, {
            method: "POST", mode: "same-origin", credentials: "omit",
            referrerPolicy: "origin", keepalive: true
        }).catch(() => {}); // Offline and static previews must remain usable.
    }
    window.addEventListener("pageshow", count);
    window.addEventListener("pagehide", () => { shown = false; });
    if (page === "home") {
        // Wait for the music controller to update the visible page.
        window.addEventListener("hashchange", () => setTimeout(count, 0));
    }
})();
