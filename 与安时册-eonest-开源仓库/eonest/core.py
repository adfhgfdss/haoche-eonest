#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""与安时册 · 公共层

两个服务共用这一份：SQLite 结构、密码、会话、邮件、日志。
- api_server.py   App 接口（/api/*），不做任何网页
- admin_server.py 管理后台（/admin/*），独立管理员账号表

两个进程同时读写同一个 SQLite 文件，靠 WAL + busy_timeout 保证不锁死。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import logging.handlers
import os
import secrets
import smtplib
import sqlite3
import ssl
import time
from contextlib import contextmanager
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr
from pathlib import Path

# =========================================================================
# 配置
# =========================================================================
BASE_DIR = Path(__file__).resolve().parent

# 版本号：后台页脚、App 关于页、/api/health 都用它，方便确认容器跑的是哪一版
VERSION="1.3.24"
VERSION_CODE=154

DB_PATH = os.environ.get("EONEST_DB", "/data/eonest.db")
# 没显式给目录时，跟着数据库放，避免只设了 EONEST_DB 却写不进 /data
_DATA_HOME = os.path.dirname(DB_PATH) or "."
STATIC_DIR = os.environ.get("EONEST_STATIC", os.path.join(_DATA_HOME, "static"))
LOG_DIR = os.environ.get("EONEST_LOG_DIR", os.path.join(_DATA_HOME, "logs"))
# 生成安装包用：模板包、签名证书、产出目录（都不对外，只有 /data/static 是公开的）
APK_DIR = os.environ.get("EONEST_APKDIR", os.path.join(_DATA_HOME, "apk"))
APK_OUT = os.path.join(STATIC_DIR, "dl", "gen")

ADMIN_USER = os.environ.get("EONEST_ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("EONEST_ADMIN_PASSWORD", "")

CODE_TTL = 600
CODE_COOLDOWN = 60
USER_SESSION_AGE = 8 * 3600
ADMIN_SESSION_AGE = 8 * 3600
# 1.3.17 流动配对码：每 2 小时自动换一次（已发出的配对请求不受影响）
PAIR_CODE_TTL = 2 * 3600

# App 端直连地址：后台可增删、可测速，列表顺序即优先级（界面不显示端口）
# 开源版不预置任何服务器：默认空列表，地址只能由后台「App 直连地址」添加
PRIMARY_ENDPOINT = os.environ.get("EONEST_ENDPOINT", "")
BACKUP_ENDPOINT = os.environ.get("EONEST_BACKUP",
                                 os.environ.get("EONEST_FALLBACK", ""))

# 兼容旧名
APP_ENDPOINT = PRIMARY_ENDPOINT
FALLBACK_ENDPOINT = BACKUP_ENDPOINT

# 默认顺序：主地址在前，备用在后；两个都没配就是空列表
DEFAULT_ENDPOINTS = [u for u in (PRIMARY_ENDPOINT.strip(), BACKUP_ENDPOINT.strip()) if u]


def norm_url(u: str) -> str:
    """补协议、去尾斜杠、只留 scheme://host[:port][/path]"""
    u = (u or "").strip()
    if not u:
        return ""
    if not u.startswith(("http://", "https://")):
        u = "https://" + u.lstrip("/")
    return u.rstrip("/")


def endpoints_of(s: dict) -> list[str]:
    """读取 App 直连地址列表；后台改的优先，空则用默认。"""
    raw = get_json_setting(s, "app_endpoints", None)
    out = []
    if isinstance(raw, list):
        for x in raw:
            if isinstance(x, dict):
                x = x.get("url", "")
            u = norm_url(str(x))
            if u and u not in out:
                out.append(u)
    # 老字段兼容：单独配过 app_endpoint 就放到最前
    legacy = norm_url(s.get("app_endpoint", ""))
    if legacy and legacy not in out:
        out.insert(0, legacy)
    return out or list(DEFAULT_ENDPOINTS)

# =========================================================================
# 日志
# =========================================================================
_LOG_FORMAT = "%(asctime)s %(levelname)-7s [%(name)s] %(message)s"


def setup_logging(name: str) -> logging.Logger:
    """文件 + 控制台双写，按天切分，保留 14 天。"""
    os.makedirs(LOG_DIR, exist_ok=True)
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fh = logging.handlers.TimedRotatingFileHandler(
        os.path.join(LOG_DIR, f"{name}.log"),
        when="midnight", backupCount=14, encoding="utf-8",
    )
    fh.setFormatter(logging.Formatter(_LOG_FORMAT))
    sh = logging.StreamHandler()
    sh.setFormatter(logging.Formatter(_LOG_FORMAT))
    logger.addHandler(fh)
    logger.addHandler(sh)
    logger.propagate = False
    return logger


def tail_log(path: str, limit: int = 300, level: str = "", q: str = "") -> list:
    """读日志尾部，按级别和关键字过滤。"""
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()[-4000:]
    except Exception:
        return []
    out = []
    for ln in reversed(lines):
        if level and f" {level:<7} " not in ln:
            continue
        if q and q.lower() not in ln.lower():
            continue
        out.append(ln.rstrip("\n"))
        if len(out) >= limit:
            break
    return out


# =========================================================================
# 数据库
# =========================================================================
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  nickname TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT 'user',
  status TEXT NOT NULL DEFAULT 'active',
  email_verified INTEGER NOT NULL DEFAULT 0,
  avatar TEXT NOT NULL DEFAULT '',
  pair_code TEXT NOT NULL DEFAULT '',
  pair_code_at INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  last_login_at INTEGER NOT NULL DEFAULT 0
);

-- 1.3.17 应用设置云端：换设备也保持外观（玻璃/主题/背景）
CREATE TABLE IF NOT EXISTS user_settings (
  uid INTEGER PRIMARY KEY,
  glass TEXT NOT NULL DEFAULT '',
  theme TEXT NOT NULL DEFAULT '',
  bg TEXT NOT NULL DEFAULT '',
  updated_at INTEGER NOT NULL DEFAULT 0
);

-- 管理员独立一张表，和 App 用户完全隔离
CREATE TABLE IF NOT EXISTS admins (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'admin',       -- owner 固定账号，不可删
  status TEXT NOT NULL DEFAULT 'active',
  created_at INTEGER NOT NULL,
  last_login_at INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS admin_sessions (
  token TEXT PRIMARY KEY,
  admin_id INTEGER NOT NULL,
  username TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_admin_sessions ON admin_sessions(admin_id);

CREATE TABLE IF NOT EXISTS verify_codes (
  email TEXT NOT NULL, code TEXT NOT NULL, purpose TEXT NOT NULL,
  expires_at INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_codes_email ON verify_codes(email);

CREATE TABLE IF NOT EXISTS announcements (
  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL,
  pinned INTEGER NOT NULL DEFAULT 0, published INTEGER NOT NULL DEFAULT 1,
  created_by TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS releases (
  id INTEGER PRIMARY KEY AUTOINCREMENT, version TEXT NOT NULL, version_code INTEGER NOT NULL,
  notes TEXT NOT NULL DEFAULT '', download_url TEXT NOT NULL DEFAULT '',
  force_update INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL, action TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT '', ip TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_log(created_at DESC);

CREATE TABLE IF NOT EXISTS diaries (
  id TEXT PRIMARY KEY, pair_id TEXT NOT NULL, author TEXT NOT NULL, content TEXT NOT NULL,
  tags TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS albums (
  id TEXT PRIMARY KEY, pair_id TEXT NOT NULL, uploader TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS anniversaries (
  id TEXT PRIMARY KEY, pair_id TEXT NOT NULL, title TEXT NOT NULL, date TEXT NOT NULL,
  plan TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY, uid INTEGER NOT NULL, email TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'user', created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_uid ON sessions(uid);

CREATE TABLE IF NOT EXISTS checks (
  id TEXT PRIMARY KEY, pair_id TEXT NOT NULL, title TEXT NOT NULL,
  streak INTEGER NOT NULL DEFAULT 0, done_on TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS wishes (
  id TEXT PRIMARY KEY, pair_id TEXT NOT NULL, content TEXT NOT NULL,
  status INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '',
  done_date TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS pairs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL UNIQUE,
  uid_a INTEGER NOT NULL, uid_b INTEGER NOT NULL, created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pairs_a ON pairs(uid_a);
CREATE INDEX IF NOT EXISTS idx_pairs_b ON pairs(uid_b);

-- 配对要双方确认：一方发起，另一方点「确认」才真正绑定
CREATE TABLE IF NOT EXISTS pair_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  from_uid INTEGER NOT NULL,
  to_uid INTEGER NOT NULL,
  pair_code TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending',   -- pending / accepted / rejected / canceled
  created_at INTEGER NOT NULL,
  decided_at INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_pair_req_to ON pair_requests(to_uid, status);
CREATE INDEX IF NOT EXISTS idx_pair_req_from ON pair_requests(from_uid, status);

CREATE TABLE IF NOT EXISTS posts (
  id TEXT PRIMARY KEY, pair_id TEXT NOT NULL, author_uid INTEGER NOT NULL,
  content TEXT NOT NULL DEFAULT '', media_json TEXT NOT NULL DEFAULT '[]',
  created_at INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_posts_pair ON posts(pair_id, created_at DESC);

CREATE TABLE IF NOT EXISTS post_likes (
  post_id TEXT NOT NULL, uid INTEGER NOT NULL, created_at INTEGER NOT NULL,
  PRIMARY KEY (post_id, uid)
);
CREATE TABLE IF NOT EXISTS post_comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT, post_id TEXT NOT NULL, uid INTEGER NOT NULL,
  content TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comments_post ON post_comments(post_id);

CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, pair_id TEXT NOT NULL, from_uid INTEGER NOT NULL,
  content TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_msg_pair ON messages(pair_id, id);

CREATE TABLE IF NOT EXISTS album_items (
  id TEXT PRIMARY KEY, pair_id TEXT NOT NULL, uploader_uid INTEGER NOT NULL,
  note TEXT NOT NULL DEFAULT '', media_json TEXT NOT NULL DEFAULT '[]',
  created_at INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_album_pair ON album_items(pair_id, created_at DESC);

CREATE TABLE IF NOT EXISTS pair_profile (
  pair_id TEXT PRIMARY KEY,
  start_date TEXT NOT NULL DEFAULT '',
  names_json TEXT NOT NULL DEFAULT '{}',
  nas_url TEXT NOT NULL DEFAULT '',
  prefs_json TEXT NOT NULL DEFAULT '{}',
  listen_goal_min INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS usage_stats (
  uid INTEGER NOT NULL, day TEXT NOT NULL, pkg TEXT NOT NULL,
  label TEXT NOT NULL DEFAULT '', ms INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL, PRIMARY KEY (uid, day, pkg)
);

CREATE TABLE IF NOT EXISTS check_ticks (
  check_id TEXT NOT NULL, uid INTEGER NOT NULL, day TEXT NOT NULL,
  created_at INTEGER NOT NULL, PRIMARY KEY (check_id, uid, day)
);
CREATE INDEX IF NOT EXISTS idx_check_ticks_day ON check_ticks(day);

CREATE TABLE IF NOT EXISTS watch_items (
  id TEXT PRIMARY KEY, pair_id TEXT NOT NULL, url TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '', site TEXT NOT NULL DEFAULT '',
  duration TEXT NOT NULL DEFAULT '--:--', created_by INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_watch_pair ON watch_items(pair_id, created_at DESC);

CREATE TABLE IF NOT EXISTS tracks (
  id TEXT PRIMARY KEY, pair_id TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
  artist TEXT NOT NULL DEFAULT '', duration INTEGER NOT NULL DEFAULT 0,
  url TEXT NOT NULL DEFAULT '', sort_index INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_tracks_pair ON tracks(pair_id, sort_index);

CREATE TABLE IF NOT EXISTS locations (
  pair_id TEXT NOT NULL, uid INTEGER NOT NULL,
  lat REAL NOT NULL DEFAULT 0, lng REAL NOT NULL DEFAULT 0,
  accuracy REAL NOT NULL DEFAULT 0, label TEXT NOT NULL DEFAULT '',
  updated_at INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (pair_id, uid)
);

-- 用户反馈（App 里提交，后台列表处理）
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER NOT NULL DEFAULT 0,
  email TEXT NOT NULL DEFAULT '', nickname TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT 'other', content TEXT NOT NULL,
  contact TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'open',
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_feedback_time ON feedback(created_at DESC);

-- 一起听的累计时长（双方共用）
CREATE TABLE IF NOT EXISTS listen_stats (
  pair_id TEXT PRIMARY KEY,
  seconds INTEGER NOT NULL DEFAULT 0,
  goal_min INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL DEFAULT 0
);
"""

DEFAULT_SETTINGS = {
    # 1.3.16 关于页文案，后台可改
    "about_text": "",
    "smtp_host": "", "smtp_port": "465", "smtp_ssl": "1", "smtp_user": "",
    "smtp_password": "", "smtp_from_name": "与安时册",
    "app_name": "与安时册",
    "site_notice": "", "register_open": "1",
    # 地图：provider = amap / osm / tianditu / custom
    "map_provider": "amap",
    "map_key": "",
    "map_tile": "",
    "map_zoom": "15",
    # 音源 / 视频源（JSON 数组）
    "music_sources": "[]",
    "video_sources": "[]",
    # 视频源里导入的片名索引（一起看前端按片名搜索）
    "video_index": "[]",
    # 只允许内网访问的标记（仅用于后台展示，实际由 docker 端口绑定控制）
    "intranet_only": "1",
    # 1.3.17 未配对时首页倒计时位置显示的文案（JSON 数组，后台可改，前台随机取一条）
    "unpaired_texts": '["TA还没有来到你的世界中哦(Ｔ▽Ｔ)", "你还没有被坚定的选择哦(Ｔ▽Ｔ)"]',
}

# 地图瓦片模板（免 key 的优先，天地图和自定义走 key）
MAP_PRESETS = {
    "amap": {
        "name": "高德地图",
        "tile": "https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}",
        "sub": ["1", "2", "3", "4"],
        "gcj": True,
        "attr": "© 高德地图",
    },
    "osm": {
        "name": "OpenStreetMap",
        "tile": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "sub": [],
        "gcj": False,
        "attr": "© OpenStreetMap",
    },
    "tianditu": {
        "name": "天地图",
        "tile": "https://t{s}.tianditu.gov.cn/vec_w/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0"
                "&LAYER=vec&STYLE=default&TILEMATRIXSET=w&FORMAT=tiles"
                "&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&tk={key}",
        "sub": ["0", "1", "2", "3", "4", "5", "6", "7"],
        "gcj": False,
        "attr": "© 天地图",
    },
    "custom": {
        "name": "自定义瓦片",
        "tile": "",
        "sub": [],
        "gcj": False,
        "attr": "",
    },
}


def resolve_map(settings: dict) -> dict:
    """把设置解析成前端能直接用的瓦片地址。"""
    provider = (settings.get("map_provider") or "amap").strip()
    preset = MAP_PRESETS.get(provider, MAP_PRESETS["amap"])
    tile = (settings.get("map_tile") or "").strip() or preset["tile"]
    key = (settings.get("map_key") or "").strip()
    tile = tile.replace("{key}", key)
    return {
        "provider": provider,
        "name": preset["name"],
        "tile": tile,
        "sub": preset["sub"],
        "gcj": preset["gcj"],
        "attr": preset["attr"],
        "zoom": int(settings.get("map_zoom") or 15),
        "enabled": bool(tile),
    }


def now() -> int:
    return int(time.time())


@contextmanager
def db():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 15000")
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def rows(conn, sql: str, args=()) -> list:
    return conn.execute(sql, tuple(args)).fetchall()


def one(conn, sql: str, args=()):
    return conn.execute(sql, tuple(args)).fetchone()


def all_settings(conn) -> dict:
    return {r["key"]: r["value"] for r in rows(conn, "SELECT key, value FROM settings")}


def set_setting(conn, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings(key,value,updated_at) VALUES(?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
        (key, value, now()),
    )


def get_json_setting(settings: dict, key: str, default=None):
    try:
        v = json.loads(settings.get(key) or "")
    except Exception:
        return default
    if default is None:
        return v
    return v if isinstance(v, type(default)) else default


def audit(conn, actor: str, action: str, detail: str = "", ip: str = "") -> None:
    conn.execute(
        "INSERT INTO audit_log(actor,action,detail,ip,created_at) VALUES(?,?,?,?,?)",
        (actor, action, detail, ip, now()),
    )


def _ensure_wal(conn) -> None:
    """两个容器同时启动时，切 WAL 需要排他锁，失败就等一会儿再试。"""
    for _ in range(40):
        try:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            if str(mode).lower() == "wal":
                return
            conn.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError:
            time.sleep(0.25)


def init_db(log: logging.Logger | None = None) -> None:
    last = None
    for _ in range(40):
        try:
            with db() as conn:
                _init_db_once(conn)
            break
        except sqlite3.OperationalError as e:
            if "locked" not in str(e) and "busy" not in str(e):
                raise
            last = e
            time.sleep(0.25)
    else:
        raise last
    if log:
        log.info("数据库就绪：%s", DB_PATH)


def _col_exists(conn, table: str, col: str) -> bool:
    try:
        return any(r[1] == col for r in conn.execute("PRAGMA table_info(%s)" % table))
    except Exception:
        return False


def _migrate(conn) -> None:
    """老库平滑升级：缺列就补，不动已有数据。"""
    adds = [("releases", "is_test", "INTEGER NOT NULL DEFAULT 0"),
            ("users", "is_tester", "INTEGER NOT NULL DEFAULT 0"),
            ("feedback", "reply", "TEXT NOT NULL DEFAULT ''"),
            ("feedback", "replied_at", "INTEGER NOT NULL DEFAULT 0")]
    for t, c, d in adds:
        if not _col_exists(conn, t, c):
            conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (t, c, d))
    conn.execute("CREATE TABLE IF NOT EXISTS usage_stats ("
                 "uid INTEGER NOT NULL, day TEXT NOT NULL, pkg TEXT NOT NULL,"
                 "label TEXT NOT NULL DEFAULT '', ms INTEGER NOT NULL DEFAULT 0,"
                 "updated_at INTEGER NOT NULL, PRIMARY KEY (uid, day, pkg))")


def _init_db_once(conn) -> None:
    _ensure_wal(conn)
    conn.executescript(SCHEMA)
    _migrate(conn)
    # 老库补列
    migrations = {
        "users": {"avatar": "TEXT NOT NULL DEFAULT ''",
                  "pair_code": "TEXT NOT NULL DEFAULT ''",
                  "pair_code_at": "INTEGER NOT NULL DEFAULT 0"},
        "locations": {"accuracy": "REAL NOT NULL DEFAULT 0"},
        "pair_profile": {"listen_goal_min": "INTEGER NOT NULL DEFAULT 0"},
        # 1.3.16：版本先预保存（published=0），后台点发布才推给用户
        "releases": {"published": "INTEGER NOT NULL DEFAULT 1"},
    }
    for table, cols in migrations.items():
        have = {r["name"] for r in rows(conn, f"PRAGMA table_info({table})")}
        for col, ddl in cols.items():
            if col not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
    for k, v in DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key,value,updated_at) VALUES(?,?,?)",
                     (k, v, now()))
    # 老库里 role=admin 的用户不再具备后台权限，统一降级
    conn.execute("UPDATE users SET role='user' WHERE role='admin'")


def bootstrap_admin(log: logging.Logger) -> None:
    """固定管理员：只创建一次，之后改 env 不会改密码。"""
    with db() as conn:
        if one(conn, "SELECT id FROM admins WHERE role='owner'"):
            return
        pw = ADMIN_PASSWORD or secrets.token_urlsafe(14)
        conn.execute(
            "INSERT INTO admins(username,password_hash,role,status,created_at) VALUES(?,?,?,?,?)",
            (ADMIN_USER, hash_password(pw), "owner", "active", now()))
        audit(conn, ADMIN_USER, "admin_bootstrap", "创建固定管理员", "")
        if not ADMIN_PASSWORD:
            log.warning("未设置 EONEST_ADMIN_PASSWORD，临时管理员密码：%s", pw)
        log.info("管理员已创建：%s", ADMIN_USER)


# =========================================================================
# 密码 / 会话
# =========================================================================
_ITER = 240_000
_PREFIX = "pbkdf2_sha256"


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITER)
    return "{}${}${}${}".format(_PREFIX, _ITER,
                                base64.b64encode(salt).decode(),
                                base64.b64encode(dk).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        prefix, iters, salt_b64, hash_b64 = stored.split("$")
        if prefix != _PREFIX:
            return False
        salt = base64.b64decode(salt_b64)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(iters))
        return hmac.compare_digest(dk, base64.b64decode(hash_b64))
    except Exception:
        return False


def new_code(n: int = 6) -> str:
    return "".join(secrets.choice("0123456789") for _ in range(n))


def create_session(conn, uid: int, email: str, role: str = "user") -> str:
    """在已有事务里写会话，避免同进程再开一个写连接把库锁住。"""
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions(token,uid,email,role,created_at,expires_at) VALUES(?,?,?,?,?,?)",
        (token, uid, email, role, now(), now() + USER_SESSION_AGE))
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now(),))
    return token


def make_session(uid: int, email: str, role: str = "user") -> str:
    with db() as conn:
        return create_session(conn, uid, email, role)


def get_session(token: str | None) -> dict | None:
    if not token:
        return None
    with db() as conn:
        r = one(conn, "SELECT * FROM sessions WHERE token=? AND expires_at > ?", (token, now()))
    return {"uid": r["uid"], "email": r["email"], "role": r["role"]} if r else None


def drop_session(token: str | None) -> None:
    if not token:
        return
    with db() as conn:
        conn.execute("DELETE FROM sessions WHERE token=?", (token,))


def create_admin_session(conn, admin_id: int, username: str) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO admin_sessions(token,admin_id,username,created_at,expires_at) "
        "VALUES(?,?,?,?,?)",
        (token, admin_id, username, now(), now() + ADMIN_SESSION_AGE))
    conn.execute("DELETE FROM admin_sessions WHERE expires_at < ?", (now(),))
    return token


def make_admin_session(admin_id: int, username: str) -> str:
    with db() as conn:
        return create_admin_session(conn, admin_id, username)


def get_admin_session(token: str | None) -> dict | None:
    if not token:
        return None
    with db() as conn:
        r = one(conn, "SELECT s.*, a.role, a.status FROM admin_sessions s "
                      "JOIN admins a ON a.id=s.admin_id "
                      "WHERE s.token=? AND s.expires_at > ?", (token, now()))
    if not r or r["status"] != "active":
        return None
    return {"id": r["admin_id"], "username": r["username"], "role": r["role"]}


def drop_admin_session(token: str | None) -> None:
    if not token:
        return
    with db() as conn:
        conn.execute("DELETE FROM admin_sessions WHERE token=?", (token,))


# =========================================================================
# 配对空间
# =========================================================================
def pair_id_of(conn, uid: int) -> str:
    p = one(conn, "SELECT * FROM pairs WHERE uid_a=? OR uid_b=?", (uid, uid))
    if p:
        return f"p{min(p['uid_a'], p['uid_b'])}"
    return f"u{uid}"


def partner_of(conn, uid: int) -> int | None:
    p = one(conn, "SELECT * FROM pairs WHERE uid_a=? OR uid_b=?", (uid, uid))
    if not p:
        return None
    return p["uid_b"] if p["uid_a"] == uid else p["uid_a"]


def new_pair_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(6))


def _gen_pair_code(conn, uid: int) -> str:
    while True:
        code = new_pair_code()
        if not one(conn, "SELECT id FROM pairs WHERE code=?", (code,)) and \
           not one(conn, "SELECT id FROM users WHERE pair_code=? AND id<>?", (code, uid)):
            return code


def ensure_pair_code(conn, uid: int) -> str:
    """当前有效配对码：超过 2 小时就换一张新的（旧码随即作废）。"""
    r = one(conn, "SELECT pair_code, pair_code_at FROM users WHERE id=?", (uid,))
    if not r:
        return ""
    code = r["pair_code"] or ""
    at = int(r["pair_code_at"] or 0)
    if (not code) or at <= 0 or (now() - at) >= PAIR_CODE_TTL:
        code = _gen_pair_code(conn, uid)
        conn.execute("UPDATE users SET pair_code=?, pair_code_at=? WHERE id=?",
                     (code, now(), uid))
    return code


def pair_code_left(conn, uid: int) -> int:
    """这张码还能用多少秒（后台用来显示「还有 xx 分钟更新」）。"""
    r = one(conn, "SELECT pair_code, pair_code_at FROM users WHERE id=?", (uid,))
    if not r or not (r["pair_code"] or ""):
        return PAIR_CODE_TTL
    at = int(r["pair_code_at"] or 0)
    if not at:
        return PAIR_CODE_TTL
    return max(0, PAIR_CODE_TTL - (now() - at))


def rotate_pair_codes(conn) -> int:
    """把所有过期的码统一换新；配对校验前调用，保证「报码」总是对齐当前有效码。"""
    cutoff = now() - PAIR_CODE_TTL
    n = 0
    for r in rows(conn, "SELECT id FROM users WHERE pair_code_at <= ?", (cutoff,)):
        ensure_pair_code(conn, r["id"])
        n += 1
    return n


def apply_settings_snapshot(conn, uid: int) -> dict:
    """取云端应用设置（没存过就返回空，前台沿用本地）。"""
    r = one(conn, "SELECT glass, theme, bg, updated_at FROM user_settings WHERE uid=?", (uid,))
    if not r:
        return {"glass": "", "theme": "", "bg": "", "updated_at": 0}
    return {"glass": r["glass"] or "", "theme": r["theme"] or "",
            "bg": r["bg"] or "", "updated_at": int(r["updated_at"] or 0)}


def save_settings_snapshot(conn, uid: int, glass: str, theme: str, bg: str) -> None:
    conn.execute(
        "INSERT INTO user_settings(uid,glass,theme,bg,updated_at) VALUES(?,?,?,?,?) "
        "ON CONFLICT(uid) DO UPDATE SET glass=excluded.glass, theme=excluded.theme, "
        "bg=excluded.bg, updated_at=excluded.updated_at",
        (uid, glass or "", theme or "", bg or "", now()))


# =========================================================================
# 配对落库（App 接口与后台管理共用一套逻辑）
# =========================================================================
DEFAULT_PREFS = {
    "daily_remind": True,
    "anniversary_remind": True,
    "share_location": False,
    "arrive_alert": False,
}
PAIR_TABLES = ("diaries", "albums", "anniversaries", "checks", "wishes", "posts",
               "messages", "album_items", "watch_items", "tracks", "locations")


def merge_pair_data(conn, pid_new: str, pids_old) -> None:
    """把两个人的单人空间并到新配对空间，资料取非空值合并。"""
    olds = [p for p in dict.fromkeys(pids_old) if p and p != pid_new]
    for t in PAIR_TABLES:
        for old in olds:
            try:
                conn.execute("UPDATE %s SET pair_id=? WHERE pair_id=?" % t, (pid_new, old))
            except Exception:
                pass
    rows_old = [one(conn, "SELECT * FROM pair_profile WHERE pair_id=?", (o,)) for o in olds]
    rows_old = [r for r in rows_old if r]
    if not rows_old:
        return
    cur = one(conn, "SELECT * FROM pair_profile WHERE pair_id=?", (pid_new,))
    if cur is None:
        conn.execute("INSERT INTO pair_profile(pair_id,updated_at) VALUES(?,?)", (pid_new, now()))
        cur = one(conn, "SELECT * FROM pair_profile WHERE pair_id=?", (pid_new,))
    names, prefs = {}, dict(DEFAULT_PREFS)
    start_date, nas = cur["start_date"] or "", cur["nas_url"] or ""
    goal = int(cur["listen_goal_min"] or 0)
    for r in [cur] + rows_old:
        try:
            d = json.loads(r["names_json"] or "{}")
            if isinstance(d, dict):
                names.update({str(k): str(v) for k, v in d.items() if v})
        except Exception:
            pass
        try:
            d = json.loads(r["prefs_json"] or "{}")
            if isinstance(d, dict):
                for k, v in d.items():
                    if k in DEFAULT_PREFS:
                        prefs[k] = prefs[k] or bool(v)
        except Exception:
            pass
        if not start_date and r["start_date"]:
            start_date = r["start_date"]
        if not nas and r["nas_url"]:
            nas = r["nas_url"]
        if not goal and r["listen_goal_min"]:
            goal = int(r["listen_goal_min"] or 0)
    conn.execute("UPDATE pair_profile SET names_json=?,prefs_json=?,start_date=?,nas_url=?,"
                 "listen_goal_min=?,updated_at=? WHERE pair_id=?",
                 (json.dumps(names, ensure_ascii=False), json.dumps(prefs, ensure_ascii=False),
                  start_date, nas, goal, now(), pid_new))


def bind_pair(conn, uid_a: int, uid_b: int, code: str) -> None:
    """真正落库：建 pairs、并数据、合并听歌时长、清掉待处理邀请。"""
    try:
        conn.execute("INSERT INTO pairs(code,uid_a,uid_b,created_at) VALUES(?,?,?,?)",
                     (code, uid_a, uid_b, now()))
    except Exception:
        conn.execute("UPDATE pairs SET uid_a=?,uid_b=? WHERE code=?", (uid_a, uid_b, code))
    pid_new = f"p{min(uid_a, uid_b)}"
    merge_pair_data(conn, pid_new, [f"u{uid_a}", f"u{uid_b}"])
    for old in (f"u{uid_a}", f"u{uid_b}"):
        r = one(conn, "SELECT * FROM listen_stats WHERE pair_id=?", (old,))
        if r:
            conn.execute("INSERT INTO listen_stats(pair_id,seconds,goal_min,updated_at) "
                         "VALUES(?,0,0,?) ON CONFLICT(pair_id) DO NOTHING", (pid_new, now()))
            conn.execute("UPDATE listen_stats SET seconds=seconds+? WHERE pair_id=?",
                         (r["seconds"], pid_new))
            conn.execute("DELETE FROM listen_stats WHERE pair_id=?", (old,))
    conn.execute("UPDATE pair_requests SET status='canceled' WHERE (from_uid=? OR to_uid=?) "
                 "AND status='pending'", (uid_a, uid_b))


def unbind_pair(conn, uid: int) -> bool:
    """解除配对：删掉 pairs 行，两人回到单人空间（历史数据留在合并后的空间里）。"""
    p = one(conn, "SELECT id FROM pairs WHERE uid_a=? OR uid_b=?", (uid, uid))
    if not p:
        return False
    conn.execute("DELETE FROM pairs WHERE id=?", (p["id"],))
    conn.execute("DELETE FROM pair_requests WHERE from_uid=? OR to_uid=?", (uid, uid))
    return True


# =========================================================================
# 邮件
# =========================================================================
class MailError(RuntimeError):
    pass


def _smtp_cfg(conn) -> dict:
    s = all_settings(conn)
    return {
        "host": s.get("smtp_host", "").strip(),
        "port": int(s.get("smtp_port") or 465),
        "ssl": s.get("smtp_ssl", "1") == "1",
        "user": s.get("smtp_user", "").strip(),
        "password": s.get("smtp_password", ""),
        "from_name": s.get("smtp_from_name") or "与安时册",
        "app_name": s.get("app_name") or "与安时册",
    }


def _cfg_ok(cfg: dict) -> bool:
    return bool(cfg["host"] and cfg["user"] and cfg["password"])


def _connect(cfg: dict, timeout: int = 20):
    if cfg["ssl"]:
        return smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=timeout,
                                context=ssl.create_default_context())
    s = smtplib.SMTP(cfg["host"], cfg["port"], timeout=timeout)
    s.ehlo()
    s.starttls(context=ssl.create_default_context())
    s.ehlo()
    return s


def mail_accounts_of(s: dict) -> list:
    """发信邮箱列表：后台可加多个主邮箱 + 一个备用；空则从老配置迁移。"""
    raw = get_json_setting(s, "mail_accounts", None)
    out = []
    if isinstance(raw, list):
        for a in raw:
            if not isinstance(a, dict):
                continue
            if not (a.get("host") and a.get("user") and a.get("password")):
                continue
            out.append({
                "id": str(a.get("id") or a.get("user")),
                "name": a.get("name") or a.get("user"),
                "host": str(a.get("host", "")).strip(),
                "port": int(a.get("port") or 465),
                "ssl": bool(a.get("ssl", True)),
                "user": str(a.get("user", "")).strip(),
                "password": a.get("password", ""),
                "from_name": a.get("from_name") or s.get("smtp_from_name") or s.get("app_name") or "与安时册",
                "role": "backup" if a.get("role") == "backup" else "main",
            })
    if out:
        return out
    # 老 smtp_* 字段兜底
    if s.get("smtp_host") and s.get("smtp_user") and s.get("smtp_password"):
        out.append({
            "id": str(s.get("smtp_user")),
            "name": str(s.get("smtp_user")),
            "host": str(s.get("smtp_host")).strip(),
            "port": int(s.get("smtp_port") or 465),
            "ssl": s.get("smtp_ssl", "1") == "1",
            "user": str(s.get("smtp_user")).strip(),
            "password": s.get("smtp_password", ""),
            "from_name": s.get("smtp_from_name") or s.get("app_name") or "与安时册",
            "role": "main",
        })
    return out


def mail_order(s: dict) -> list:
    """按「当前选用的发送邮箱」→ 其余主邮箱 → 备用邮箱 的顺序排出候选。"""
    accts = mail_accounts_of(s)
    if not accts:
        return []
    chosen = (s.get("mail_sender") or "").strip()
    main = [a for a in accts if a["role"] != "backup"]
    backup = [a for a in accts if a["role"] == "backup"]
    first = [a for a in accts if a["id"] == chosen or a["user"] == chosen] if chosen else []
    rest = [a for a in main if a not in first]
    return first + rest + backup


def _account_cfg(s: dict, a: dict) -> dict:
    return {
        "host": a["host"], "port": a["port"], "ssl": a["ssl"], "user": a["user"],
        "password": a["password"], "from_name": a["from_name"],
        "app_name": s.get("app_name") or "与安时册",
    }


def send_code(to_email: str, code: str, purpose: str) -> None:
    with db() as conn:
        s = all_settings(conn)
        cands = mail_order(s)
    if not cands:
        raise MailError("服务器尚未配置发信邮箱，请联系管理员")

    title = "注册验证" if purpose == "register" else "重置密码"
    last_err = ""
    for a in cands:
        cfg = _account_cfg(s, a)
        body = f"你好：\n\n你正在{title}「{cfg['app_name']}」，验证码为：\n\n    {code}\n\n" \
               f"10 分钟内有效。如非本人操作，请忽略本邮件。\n\n—— {cfg['app_name']}\n"
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = Header(f"【{cfg['app_name']}】{title}验证码", "utf-8")
        msg["From"] = formataddr((str(Header(cfg["from_name"], "utf-8")), cfg["user"]))
        msg["To"] = to_email
        try:
            with _connect(cfg) as smtp:
                smtp.login(cfg["user"], cfg["password"])
                smtp.sendmail(cfg["user"], [to_email], msg.as_string())
            return
        except Exception as e:  # noqa: BLE001
            last_err = str(e)
            continue
    raise MailError(f"发信失败：{last_err}")


def test_account(a: dict, app_name: str = "与安时册") -> tuple[bool, str]:
    cfg = _account_cfg({"app_name": app_name}, a)
    if not _cfg_ok(cfg):
        return False, "请先填写 SMTP 服务器、账号和密码"
    try:
        with _connect(cfg, timeout=15) as smtp:
            smtp.login(cfg["user"], cfg["password"])
        return True, f"连接与登录成功（{a['host']}:{a['port']}）"
    except Exception as e:  # noqa: BLE001
        return False, f"连接失败：{e}"


def test_smtp(conn) -> tuple[bool, str]:
    cfg = _smtp_cfg(conn)
    if not _cfg_ok(cfg):
        return False, "请先填写 SMTP 服务器、账号和授权码"
    try:
        with _connect(cfg, timeout=15) as s:
            s.login(cfg["user"], cfg["password"])
        return True, "SMTP 连接与登录成功"
    except Exception as e:
        return False, f"连接失败：{e}"
