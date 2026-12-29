"""Daily page totals. No individual event records or visitor identifiers."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

PAGES = ("home", "about", "blog", "album")
LOCAL = timezone(timedelta(hours=8))


def count_view(engine, page):
    params = {"day": datetime.now(LOCAL).date().isoformat(), "page": page}
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO page_views (day, page, views) VALUES (:day, :page, 1)
            ON CONFLICT (day, page) DO UPDATE SET views = page_views.views + 1
        """), params)


def report(engine):
    today = datetime.now(LOCAL).date()
    params = {"today": today.isoformat(), "start": (today - timedelta(days=6)).isoformat()}
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT page, SUM(CASE WHEN day = :today THEN views ELSE 0 END),
                   SUM(CASE WHEN day >= :start THEN views ELSE 0 END), SUM(views)
            FROM page_views WHERE day <= :today GROUP BY page
        """), params)
        totals = {page: (int(d), int(w), int(n)) for page, d, w, n in rows}

    def row(label, values):
        cells = "".join(f"<td>{v:,}</td>" for v in values)
        return f'<tr><th scope="row">{label}</th>{cells}</tr>'

    body = "".join(row(p.title(), totals.get(p, (0, 0, 0))) for p in PAGES)
    sums = [sum(v[i] for v in totals.values()) for i in range(3)]
    return f"""<section aria-label="访问统计">
<table><caption>访问统计 · {today:%Y.%m.%d}</caption>
<thead><tr><th>页面</th><th>今日</th><th>近 7 天</th><th>累计</th></tr></thead>
<tbody>{body}</tbody><tfoot>{row("合计", sums)}</tfoot></table>
<small>按北京时间统计浏览次数，近 7 天含今日。</small></section>"""
