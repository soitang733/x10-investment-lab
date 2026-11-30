"""Durable, account-scoped research conversations; never triggers a provider call."""
import json
from urllib.parse import urlsplit
from .store import symbol, timestamp

MAX_ENTRIES = 50


def prepare(store):
    with store.db() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS research_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,
            ticker TEXT NOT NULL,question TEXT NOT NULL,answer TEXT NOT NULL,
            sources TEXT NOT NULL,created_at TEXT NOT NULL,grounding TEXT)''')
        if not _has_grounding(db):
            db.execute("BEGIN IMMEDIATE")
            if not _has_grounding(db):
                db.execute("ALTER TABLE research_history ADD COLUMN grounding TEXT")
        db.execute('CREATE INDEX IF NOT EXISTS research_history_user ON research_history(user_id,id DESC)')


def _has_grounding(db):
    return any(column["name"] == "grounding" for column in db.execute("PRAGMA table_info(research_history)"))


def safe_sources(sources):
    result=[]
    for index,source in enumerate(sources or []):
        if not isinstance(source,dict):continue
        url=str(source.get('url') or '').strip()
        try:
            parts=urlsplit(url)
            if parts.scheme not in {'http','https'} or not parts.hostname or parts.username or parts.password:
                continue
            source_id=int(source.get('id') or index+1)
        except (ValueError,TypeError):
            continue
        if source_id<=0 or len(url)>4000:continue
        result.append({'id':source_id,'title':str(source.get('title') or parts.hostname)[:500], 'url':url})
        if len(result)>=30:break
    return result


def save_result(store,user_id,ticker,question,answer,sources,*,grounding=None):
    ticker=symbol(ticker)
    question=str(question).strip();answer=str(answer).strip()
    if not 1<=len(question)<=1000:
        raise ValueError('Câu hỏi phải có 1–1000 ký tự.')
    if not 1<=len(answer)<=30000:
        raise ValueError('Nội dung trả lời không hợp lệ để lưu lịch sử.')
    prepare(store)
    with store.db() as db:
        entry_id=db.execute('INSERT INTO research_history(user_id,ticker,question,answer,sources,created_at,grounding) VALUES(?,?,?,?,?,?,?)',
            (user_id,ticker,question,answer,json.dumps(safe_sources(sources),ensure_ascii=False),timestamp(),
             json.dumps(grounding,ensure_ascii=False) if grounding is not None else None)).lastrowid
        db.execute('''DELETE FROM research_history WHERE user_id=? AND id NOT IN(
            SELECT id FROM research_history WHERE user_id=? ORDER BY id DESC LIMIT ?)''',(user_id,user_id,MAX_ENTRIES))
        return entry_id


def list_history(store,user_id,*,limit=20):
    limit=max(1,min(MAX_ENTRIES,int(limit)))
    prepare(store)
    with store.db() as db:
        rows=db.execute('''SELECT id,ticker,question,answer,sources,created_at,grounding FROM research_history
            WHERE user_id=? ORDER BY id DESC LIMIT ?''',(user_id,limit))
        return [{**dict(row),'sources':safe_sources(json.loads(row['sources'])),
                 'grounding':json.loads(row['grounding']) if row['grounding'] else None} for row in rows]


def clear_history(store,user_id):
    prepare(store)
    with store.db() as db:
        return db.execute('DELETE FROM research_history WHERE user_id=?',(user_id,)).rowcount
