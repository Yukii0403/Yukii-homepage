// Add a text, language and credit for each entry.
const quotes = [
    { lang: "en", text: "Snow falls between the notes.", author: "Winter Plaza" },
    { lang: "zh", text: "等下一趟列车，也等第一场雪。", author: "Winter Station" }
];
const quote = document.querySelector(".quote");
const credit = document.querySelector(".quote-credit");

function showQuote() {
    if (!quote || !credit || quotes.length === 0) return;

    // 只抽一次，让引言和署名始终来自同一个条目。
    const index = Math.floor(Math.random() * quotes.length);
    const item = quotes[index];
    quote.lang = item.lang;
    quote.textContent = item.text;
    quote.toggleAttribute("data-christmas", Boolean(item.christmas));
    credit.textContent = item.author;
}

showQuote();

// 从浏览器的历史缓存回来时也重新抽取。
window.addEventListener("pageshow", (event) => {
    if (event.persisted) showQuote();
});
