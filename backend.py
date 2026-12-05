import sqlite3
import feedparser
import os
import requests
import urllib.request
import urllib.error
import urllib.parse
import json
from datetime import datetime
from contextlib import asynccontextmanager
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from apscheduler.schedulers.background import BackgroundScheduler

DB_PATH = "news_archive.db"
ARCHIVE_DIR = "archive_html"

if not os.path.exists(ARCHIVE_DIR):
    os.makedirs(ARCHIVE_DIR)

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
            fetched_at TEXT DEFAULT CURRENT_TIMESTAMP,
            is_deleted INTEGER DEFAULT 0
        )
    """)
    try:
        conn.execute("ALTER TABLE articles ADD COLUMN is_deleted INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    conn.execute("CREATE INDEX IF NOT EXISTS idx_published ON articles(published)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_category ON articles(category)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_deleted ON articles(is_deleted)")
    conn.commit()
    conn.close()

def save_article_html(article_id, url):
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code == 200:
            filepath = os.path.join(ARCHIVE_DIR, f"{article_id}.html")
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(resp.text)
            return True
    except Exception:
        pass
    return False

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
                    cursor = conn.execute(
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
                    if cursor.rowcount > 0:
                        total_new += 1
                        new_id = cursor.lastrowid
                        save_article_html(new_id, entry.get("link", ""))
                except sqlite3.Error:
                    pass
        except Exception:
            pass
    conn.commit()
    conn.close()

def check_deleted():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT id, link FROM articles WHERE is_deleted = 0"
    ).fetchall()
    for article_id, link in rows:
        try:
            req = urllib.request.Request(link, method="HEAD")
            req.add_header("User-Agent", "Mozilla/5.0")
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 404:
                    conn.execute(
                        "UPDATE articles SET is_deleted = 1 WHERE id = ?",
                        (article_id,),
                    )
        except urllib.error.HTTPError as e:
            if e.code == 404:
                conn.execute(
                    "UPDATE articles SET is_deleted = 1 WHERE id = ?",
                    (article_id,),
                )
        except Exception:
            pass
    conn.commit()
    conn.close()

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    fetch_news()
    scheduler = BackgroundScheduler()
    scheduler.add_job(fetch_news, "interval", minutes=15)
    scheduler.add_job(check_deleted, "interval", hours=6)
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
    deleted_only: bool = Query(False),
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
    if deleted_only:
        where.append("is_deleted = 1")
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
    filepath = os.path.join(ARCHIVE_DIR, f"{article_id}.html")
    if os.path.exists(filepath):
        os.remove(filepath)
    return {"status": "deleted"}

@app.get("/archive/{article_id}", response_class=HTMLResponse)
def get_archived_html(article_id: int):
    filepath = os.path.join(ARCHIVE_DIR, f"{article_id}.html")
    if os.path.exists(filepath):
        with open(filepath, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>アーカイブが見つかりません</h1>"

app.mount("/", StaticFiles(directory="static", html=True), name="static")
