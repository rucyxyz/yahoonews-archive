import sqlite3
import feedparser
from datetime import datetime
from contextlib import asynccontextmanager
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from apscheduler.schedulers.background import BackgroundScheduler

DB_PATH = "news_archive.db"

FEEDS = {
    "主要": "https://news.yahoo.co.jp/rss/topics/top-picks.xml",
    "国内": "https://news.yahoo.co.jp/rss/topics/domestic.xml",
    "国際": "https://news.yahoo.co.jp/rss/topics/world.xml",
    "ビジネス": "https://news.yahoo.co.jp/rss/topics/business.xml",
    "IT": "https://news.yahoo.co.jp/rss/topics/it.xml",
    "科学": "https://news.yahoo.co.jp/rss/topics/science.xml",
    "スポーツ": "https://news.yahoo.co.jp/rss/topics/sports.xml",
    "エンタメ": "https://news.yahoo.co.jp/rss/topics/entertainment.xml",
}

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guid TEXT UNIQUE,
            title TEXT NOT NULL,
            link TEXT NOT NULL,
            summary TEXT,
            category TEXT,
            published TEXT,
            fetched_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_published ON articles(published)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_category ON articles(category)")
    conn.commit()
    conn.close()

def fetch_news():
    conn = sqlite3.connect(DB_PATH)
    total_new = 0
    for category, url in FEEDS.items():
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries:
                guid = entry.get("id") or entry.get("link")
                if not guid:
                    continue
                try:
                    conn.execute(
                        """INSERT OR IGNORE INTO articles
                           (guid, title, link, summary, category, published)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (
                            guid,
                            entry.get("title", ""),
                            entry.get("link", ""),
                            entry.get("summary", ""),
                            category,
                            entry.get("published", datetime.now().isoformat()),
                        ),
                    )
                    if conn.total_changes:
                        total_new += 1
                except sqlite3.Error as e:
                    print(f"DB error: {e}")
        except Exception as e:
            print(f"Feed error ({category}): {e}")
    conn.commit()
    conn.close()
    print(f"[{datetime.now()}] Fetched. New: {total_new}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    fetch_news()
    scheduler = BackgroundScheduler()
    scheduler.add_job(fetch_news, "interval", minutes=15)
    scheduler.start()
    yield
    scheduler.shutdown()

app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/articles")
def get_articles(
    q: str = Query(""),
    category: str = Query(""),
    limit: int = Query(50, le=200),
    offset: int = Query(0, ge=0),
):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    where, params = [], []
    if q:
        where.append("(title LIKE ? OR summary LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    if category:
        where.append("category = ?")
        params.append(category)
    sql = "SELECT * FROM articles"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY published DESC LIMIT ? OFFSET ?"
    params += [limit, offset]
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.get("/api/categories")
def get_categories():
    return list(FEEDS.keys())

@app.post("/api/refresh")
def manual_refresh():
    fetch_news()
    return {"status": "ok"}

@app.delete("/api/articles/{article_id}")
def delete_article(article_id: int):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM articles WHERE id = ?", (article_id,))
    conn.commit()
    conn.close()
    return {"status": "deleted"}

app.mount("/", StaticFiles(directory="static", html=True), name="static")
