#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""与安时册 · App 数据服务（容器一）

只提供 /api/* 和 /static/*（版本包下载），不挂任何网页。
用户端只能通过 APK 访问；以前浏览器打开的 /app 网页版已彻底关闭。

启动：
    uvicorn api_server:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from math import asin, cos, radians, sin, sqrt

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (FileResponse, HTMLResponse, JSONResponse, RedirectResponse,
                               Response)
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

import core
from core import (CODE_COOLDOWN, CODE_TTL, PAIR_CODE_TTL, MailError, all_settings,
                  apply_settings_snapshot, audit, db, ensure_pair_code, get_session,
                  get_json_setting, hash_password, bind_pair, merge_pair_data,
                  save_settings_snapshot, unbind_pair, DEFAULT_PREFS, new_code, now,
                  one, pair_code_left, pair_id_of, partner_of, resolve_map,
                  rotate_pair_codes, rows, send_code, set_setting, test_smtp,
                  verify_password)

_bind_pair = bind_pair

log = core.setup_logging("api")

app = FastAPI(title="Eonest API", docs_url=None, redoc_url=None,
              openapi_url=None, lifespan=None)


@app.on_event("startup")
def _startup() -> None:
    core.init_db(log)
    log.info("App 数据服务启动，DB=%s", core.DB_PATH)


# -------------------------------------------------------------------------
# 中间件：跨域 + 访问日志
# -------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],           # WebView 以 file:// 加载，Origin 为 null
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)


class AccessLog(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        t0 = time.time()
        try:
            resp = await call_next(request)
        except Exception:
            log.exception("未处理异常 %s %s", request.method, request.url.path)
            raise
        ms = (time.time() - t0) * 1000
        # 图片和静态资源不刷屏
        if not request.url.path.startswith(("/static", "/api/ui/photo")):
            ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
                  or (request.client.host if request.client else "-"))
            log.info("%s %s %s %.0fms ip=%s", request.method, request.url.path,
                     resp.status_code, ms, ip)
        return resp


app.add_middleware(AccessLog)

os.makedirs(core.STATIC_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory=core.STATIC_DIR), name="static")

MAX_MEDIA = 9
MAX_DATA_URL = 4_000_000     # 单张 base64 上限，前端压到 1280px 一般 200KB


def ok(data=None, **extra) -> JSONResponse:
    body = {"ok": True}
    if data is not None:
        body["data"] = data
    body.update(extra)
    return JSONResponse(body)


def fail(msg: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": msg}, status_code=status)


def require_user(request: Request) -> dict:
    tok = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    u = get_session(tok)
    if not u:
        raise HTTPException(status_code=401, detail="未登录或登录已过期")
    return u


def client_ip(request: Request) -> str:
    xf = request.headers.get("x-forwarded-for")
    return xf.split(",")[0].strip() if xf else (request.client.host if request.client else "")


def media_urls(media_json: str) -> list:
    try:
        items = json.loads(media_json or "[]")
    except Exception:
        return []
    if not isinstance(items, list):
        return []
    out = []
    for it in items:
        if isinstance(it, str):
            out.append(it)
        elif isinstance(it, dict):
            for k in ("url", "src", "data", "path"):
                v = it.get(k)
                if isinstance(v, str) and v:
                    out.append(v)
                    break
    return out


def clean_media(items, limit: int = MAX_MEDIA) -> list:
    """只收 data:image / http(s) 的地址，超长的丢掉。"""
    out = []
    for it in (items or [])[:limit]:
        u = it.get("url") if isinstance(it, dict) else it
        if not isinstance(u, str):
            continue
        u = u.strip()
        if not u.startswith(("data:image/", "http://", "https://")):
            continue
        if len(u) > MAX_DATA_URL:
            continue
        out.append({"url": u})
    return out


# =========================================================================
# 基础
# =========================================================================
@app.get("/", include_in_schema=False)
def root():
    # 1.3.16 首页改成官网
    return RedirectResponse("/site", status_code=303)


SITE_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,"PingFang SC","Microsoft YaHei",system-ui,sans-serif;
  color:#3f2f33;background:#fff6f2;line-height:1.65;-webkit-font-smoothing:antialiased}
.wrap{max-width:980px;margin:0 auto;padding:0 20px 64px}
.hero{padding:56px 0 28px;text-align:center}
.mark{width:112px;height:112px;margin:0 auto 18px;display:block}
.mark img{width:100%;height:100%;display:block;border-radius:26px;
  box-shadow:0 18px 40px rgba(200,116,138,.26)}
h1{font-size:30px;letter-spacing:2px;font-weight:700}
.tag{margin-top:8px;font-size:14px;color:#9b7f85}
.desc{max-width:620px;margin:18px auto 0;font-size:14.5px;color:#6f565b;white-space:pre-line}
.cta{margin-top:26px;display:flex;gap:12px;justify-content:center;flex-wrap:wrap}
.btn{display:inline-block;padding:13px 26px;border-radius:999px;font-size:15px;font-weight:600;
  text-decoration:none;color:#fff;background:linear-gradient(135deg,#e58a9a,#b35d78);
  box-shadow:0 10px 24px rgba(179,93,120,.26)}
.btn.ghost{background:#fff;color:#8a4b5d;border:1px solid #f0d6dc;box-shadow:none}
.ver{margin-top:12px;font-size:12.5px;color:#a98e94}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;margin-top:36px}
.card{background:rgba(255,255,255,.86);border:1px solid #f6e2e0;border-radius:18px;padding:18px 18px 16px;
  box-shadow:0 12px 28px rgba(190,140,150,.10)}
.card h3{font-size:15px;font-weight:650;margin-bottom:6px}
.card p{font-size:13px;color:#7c6266}
.notice{margin-top:30px;background:#fff;border:1px solid #f6e2e0;border-radius:18px;padding:18px}
.notice h2{font-size:15px;margin-bottom:10px}
.notice .item{padding:10px 0;border-top:1px dashed #f1dcdc;font-size:13.5px}
.notice .item b{display:block;font-size:14px;margin-bottom:3px}
.notice .item span{color:#83706f;white-space:pre-line}
footer{margin-top:36px;text-align:center;font-size:12px;color:#a98e94;line-height:2}
"""


DL_DIR = os.environ.get("EONEST_DL", os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "dl"))


def _published_code() -> int:
    """线上已发布（用户手动发布过）的最高版本号，预保存的草稿不参与分发。"""
    try:
        with db() as conn:
            r = one(conn, "SELECT version_code FROM releases "
                          "WHERE active=1 AND published=1 AND is_test=0 "
                          "ORDER BY version_code DESC LIMIT 1")
        return int(r["version_code"]) if r else 0
    except Exception:
        return 0


def _dl_path(code: int):
    """按版本号找包：有 eonest-<code>.apk 就用它，否则退回 eonest.apk。"""
    if code:
        p = os.path.join(DL_DIR, "eonest-r%d.apk" % int(code))
        if os.path.exists(p):
            return p
    for cand in ("eonest.apk", "eonest-latest.apk"):
        p = os.path.join(DL_DIR, cand)
        if os.path.exists(p):
            return p
    return ""


def apk_local_url() -> str:
    """本地安装包地址：只给「已发布」的最高版本，草稿留在后台不下发。"""
    code = _published_code()
    if code and os.path.exists(os.path.join(DL_DIR, "eonest-r%d.apk" % code)):
        return "/download/eonest-r%d.apk" % code
    if os.path.exists(os.path.join(DL_DIR, "eonest.apk")):
        return "/download/eonest.apk"
    if os.path.exists(os.path.join(DL_DIR, "eonest-latest.apk")):
        return "/download/eonest-latest.apk"
    return "/download/eonest.apk"


def apk_public_url(s=None) -> str:
    """安装包的公开地址：一律走自家 NAS，不出现第三方 CDN。"""
    if s is None:
        with db() as conn:
            s = all_settings(conn)
    eps = endpoints_of(s)
    base = ""
    for e in eps:
        if str(e).startswith("https://"):
            base = str(e).rstrip("/")
            break
    if not base and eps:
        base = str(eps[0]).rstrip("/")
    return base + apk_local_url()


def _with_ver(url: str, code: int) -> str:
    """给下载地址带上版本号，避免 CDN/边缘节点把旧 APK 缓存着发出去。"""
    if not url:
        return url
    if "doubaocdn" in url:
        return url
    url = url.split("?")[0]
    return "%s?v=%d" % (url, int(code or 0))


@app.get("/download/{fname}")
def download_apk(fname: str):
    import re as _re
    if fname in ("eonest.apk", "eonest-latest.apk"):
        path = _dl_path(_published_code())
    elif _re.fullmatch(r"eonest-r\d+\.apk", fname):
        path = os.path.join(DL_DIR, fname)
    else:
        raise HTTPException(status_code=404, detail="没有这个文件")
    if path and os.path.exists(path):
        try:
            with db() as conn:
                cur = one(conn, "SELECT value FROM settings WHERE key='dl_count'")
                if cur:
                    conn.execute("UPDATE settings SET value=CAST(value AS INTEGER)+1, "
                                 "updated_at=? WHERE key='dl_count'", (int(time.time()),))
                else:
                    conn.execute("INSERT INTO settings(key,value,updated_at) "
                                 "VALUES('dl_count','1',?)", (int(time.time()),))
        except Exception:
            pass
        return FileResponse(path, media_type="application/vnd.android.package-archive",
                            filename="eonest-%s.apk" % core.VERSION,
                            headers={"Cache-Control": "no-store, no-cache, must-revalidate",
                                     "Pragma": "no-cache"})
    raise HTTPException(status_code=404, detail="安装包还没放上来")


@app.get("/site", response_class=HTMLResponse)
def site_page():
    """1.3.16 官网：对外介绍 + 下载入口 + 公告。"""
    from html import escape as _esc
    with db() as conn:
        s = all_settings(conn)
        rel = one(conn, "SELECT version,version_code FROM releases "
                        "WHERE active=1 AND published=1 AND is_test=0 "
                        "ORDER BY version_code DESC LIMIT 1")
        anns = rows(conn, "SELECT title,body,created_at FROM announcements "
                          "WHERE published=1 ORDER BY pinned DESC, created_at DESC LIMIT 3")
        dls = one(conn, "SELECT value FROM settings WHERE key='dl_count'")
    name = _esc(s.get("app_name") or "与安时册")
    desc = _esc(s.get("about_text") or "").strip()
    if not desc:
        desc = _esc("一个只属于两个人的小册子。\n留言、共享相册、一起听、一起看、彼此的位置和纪念日，"
                    "都放在自己家的服务器上，只彼此可见。")
    # 下载入口只指向「已发布」的最高版本，并把版本号带进地址，避免缓存到旧包
    ver = rel["version"] if rel else core.VERSION
    pkg = ver
    apk = _with_ver(apk_public_url(s), (_published_code() or core.VERSION_CODE))
    dl = ('<a class="btn" href="%s">下载安卓版 v%s</a>' % (_esc(apk), _esc(pkg))) if apk \
        else '<span class="btn ghost">安装包暂未提供</span>'
    ver_txt = "当前版本 v" + _esc(pkg)
    if str(core.VERSION) != str(pkg):
        ver_txt += " · 新版 v" + _esc(core.VERSION) + " 待发布"
    try:
        dl_cnt = int(dls["value"]) if dls else 0
    except Exception:
        dl_cnt = 0
    dl_txt = "下载 " + _esc("{:,}".format(dl_cnt)) + " 次"
    ann_html = ""
    if anns:
        items = "".join(
            '<div class="item"><b>%s</b><span>%s</span></div>' % (_esc(r["title"]), _esc(r["body"]))
            for r in anns)
        ann_html = '<div class="notice"><h2>公告</h2>%s</div>' % items
    cards = [
        ("留言记录", "按天结算，翻回去看某一天说过的话。"),
        ("共享相册", "照片只彼此可见，按时间排成卡片。"),
        ("一起听 / 一起看", "同一个歌单、同一部片子，进度一起走。"),
        ("位置与倒计时", "彼此的位置、在一起多少天，一眼看到。"),
    ]
    grid = "".join('<div class="card"><h3>%s</h3><p>%s</p></div>' % (a, b) for a, b in cards)
    html = ("<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>" + name + " · 官网</title><style>" + SITE_CSS + "</style></head><body>"
            "<div class='wrap'><div class='hero'><div class='mark'>"
            "<img src='/static/img/logo.png' alt='" + name + "'></div>"
            "<h1>" + name + "</h1><div class='tag'>两个人的小册子 · 只彼此可见</div>"
            "<div class='desc'>" + desc + "</div>"
            "<div class='cta'>" + dl + "</div>"
            "<div class='ver'>" + ver_txt + "</div>"
            "<div class='ver dl'>" + dl_txt + "</div></div>"
            "<div class='grid'>" + grid + "</div>" + ann_html +
            "<footer>EONEST · " + name + "</footer></div></body></html>")
    return HTMLResponse(html)


def endpoint_of(s) -> str:
    """对外访问地址：取后台配置列表的第一条；没配就是空串。"""
    eps = core.endpoints_of(s)
    return eps[0] if eps else ""


def endpoints_of(s) -> list:
    return core.endpoints_of(s)


@app.get("/api/health")
def health():
    with db() as conn:
        eps = endpoints_of(all_settings(conn))
    return ok({"service": "eonest-api", "time": now(),
               "version": core.VERSION, "version_code": core.VERSION_CODE,
               "web": "disabled", "endpoint": (eps[0] if eps else ""), "endpoints": eps,
               "fallback": eps[1] if len(eps) > 1 else ""})


@app.get("/api/app/update")
def app_update(code: int = 0, uid: int = 0):
    """一次给出最高版本：老版本也能直接升到最新，不必一版一版升。
    skipped = 当前版本与最新之间被一起跳过的版本数
    draft  = 后台存着但还没发布的最高版本（用来解释「为什么还看不到更新」）"""
    with db() as conn:
        rel = one(conn, "SELECT version,version_code,notes,download_url,force_update,is_test "
                        "FROM releases WHERE active=1 AND published=1 AND is_test=0 "
                        "ORDER BY version_code DESC LIMIT 1")
        draft = one(conn, "SELECT version,version_code FROM releases "
                          "WHERE published=0 AND is_test=0 ORDER BY version_code DESC LIMIT 1")
        tester = False
        if uid:
            ur = one(conn, "SELECT is_tester FROM users WHERE id=?", (int(uid),))
            tester = bool(ur and int(ur["is_tester"] or 0) == 1)
        if tester:
            tv = one(conn, "SELECT version,version_code,notes,download_url,force_update,is_test "
                           "FROM releases WHERE active=1 AND is_test=1 "
                           "ORDER BY version_code DESC LIMIT 1")
            if tv and (not rel or int(tv["version_code"]) > int(rel["version_code"])):
                rel = tv
        if not rel:
            return ok({"need": False, "version": core.VERSION,
                       "version_code": core.VERSION_CODE, "skipped": 0,
                       "draft": dict(draft) if draft else None})
        cur = int(code or 0)
        target = int(rel["version_code"])
        skipped = len(rows(conn, "SELECT id FROM releases "
                                 "WHERE version_code > ? AND version_code < ?", (cur, target)))
    d = dict(rel)
    rec_url = ((rel["download_url"] or "").strip() if "download_url" in rel.keys() else "")
    d["download_url"] = _with_ver(rec_url or apk_public_url(), target)
    d.update({"need": cur < target, "from": cur, "skipped": skipped,
              "draft": dict(draft) if draft else None,
              "server": core.VERSION, "tester": tester})
    return ok(d)


@app.get("/api/app/releases")
def app_releases(limit: int = 40):
    """版本说明历史：关于页里可翻看每一版改了什么"""
    n = max(1, min(100, int(limit or 40)))
    with db() as conn:
        rs = rows(conn, "SELECT version,version_code,notes,created_at,active "
                        "FROM releases WHERE published=1 AND is_test=0 "
                        "ORDER BY version_code DESC LIMIT ?", (n,))
    return ok([dict(r) for r in rs])


@app.get("/api/app/config")
def app_config():
    with db() as conn:
        s = all_settings(conn)
        anns = rows(conn, "SELECT id,title,body,pinned,created_at FROM announcements "
                          "WHERE published=1 ORDER BY pinned DESC, created_at DESC LIMIT 20")
        rel = one(conn, "SELECT version,version_code,notes,download_url,force_update "
                        "FROM releases WHERE active=1 AND published=1 AND is_test=0 "
                        "ORDER BY version_code DESC LIMIT 1")
        music = get_json_setting(s, "music_sources", [])
        video = get_json_setting(s, "video_sources", [])
    return ok({
        "app_name": s.get("app_name", "与安时册"),
        "register_open": s.get("register_open", "1") == "1",
        "mail_verify": s.get("mail_verify", "1") == "1",
        "notice": s.get("site_notice", ""),
        "announcements": [dict(r) for r in anns],
        "latest_release": dict(rel) if rel else None,
        "endpoint": endpoint_of(s),
        "endpoints": endpoints_of(s),
        "fallback": (endpoints_of(s)[1] if len(endpoints_of(s)) > 1 else ""),
        "apk_url": _with_ver(apk_public_url(s),
                    (_published_code() or core.VERSION_CODE)),
        "about_text": (s.get("about_text") or "").strip(),
        "unpaired_texts": [str(x).strip() for x in
                           (get_json_setting(s, "unpaired_texts", []) or []) if str(x).strip()],
        "map": resolve_map(s),
        "music_sources": [_pub_src(x) for x in music if x.get("enabled", True)],
        "video_sources": [_pub_src(x) for x in video if x.get("enabled", True)],
    })


# =========================================================================
# 账号
# =========================================================================
@app.post("/api/auth/send_code")
async def send_code_api(request: Request):
    form = await request.form()
    email = str(form.get("email", "")).strip().lower()
    purpose = str(form.get("purpose", "register"))
    if "@" not in email or "." not in email.split("@")[-1]:
        return fail("邮箱格式不正确")
    if purpose not in ("register", "reset"):
        return fail("未知用途")
    with db() as conn:
        exists = one(conn, "SELECT id FROM users WHERE email=?", (email,))
        if purpose == "register" and exists:
            return fail("该邮箱已注册，请直接登录")
        if purpose == "reset" and not exists:
            return fail("该邮箱尚未注册")
        if purpose == "register" and all_settings(conn).get("mail_verify", "1") != "1":
            # 后台关了邮箱验证：不用发码，直接注册
            return ok({"ttl": 0, "skip": True})
        last = one(conn, "SELECT created_at FROM verify_codes WHERE email=? "
                         "ORDER BY created_at DESC LIMIT 1", (email,))
        if last and now() - last["created_at"] < CODE_COOLDOWN:
            return fail(f"发送太频繁，请 {CODE_COOLDOWN - (now() - last['created_at'])} 秒后再试")
        code = new_code()
        conn.execute("INSERT INTO verify_codes(email,code,purpose,expires_at,created_at) "
                     "VALUES(?,?,?,?,?)", (email, code, purpose, now() + CODE_TTL, now()))
    try:
        send_code(email, code, purpose)
        log.info("验证码已发送 %s purpose=%s", email, purpose)
    except MailError as e:
        log.error("发信失败 %s: %s", email, e)
        return fail(str(e), 502)
    return ok({"ttl": CODE_TTL})


@app.post("/api/auth/register")
async def register_api(request: Request):
    form = await request.form()
    email = str(form.get("email", "")).strip().lower()
    code = str(form.get("code", "")).strip()
    password = str(form.get("password", ""))
    nickname = str(form.get("nickname", "")).strip()
    if len(password) < 8:
        return fail("密码至少 8 位")
    with db() as conn:
        if all_settings(conn).get("register_open", "1") != "1":
            return fail("当前已关闭注册")
        if one(conn, "SELECT id FROM users WHERE email=?", (email,)):
            return fail("该邮箱已注册")
        if all_settings(conn).get("mail_verify", "1") == "1":
            row = one(conn, "SELECT * FROM verify_codes WHERE email=? AND purpose='register' "
                            "AND used=0 ORDER BY created_at DESC LIMIT 1", (email,))
            if not row:
                return fail("请先获取验证码")
            if row["expires_at"] < now():
                return fail("验证码已过期，请重新获取")
            if row["code"] != code:
                return fail("验证码不正确")
        conn.execute("INSERT INTO users(email,password_hash,nickname,role,status,"
                     "email_verified,created_at) VALUES(?,?,?,?,?,?,?)",
                     (email, hash_password(password), nickname or email.split("@")[0],
                      "user", "active", 1, now()))
        conn.execute("UPDATE verify_codes SET used=1 WHERE email=? AND purpose='register'", (email,))
        u = one(conn, "SELECT id,email,nickname FROM users WHERE email=?", (email,))
        audit(conn, email, "register", "App 注册", client_ip(request))
        token = core.create_session(conn, u["id"], u["email"], "user")
    log.info("新用户注册 %s", email)
    return ok({"token": token, "user": dict(u)})


@app.post("/api/auth/login")
async def login_api(request: Request):
    form = await request.form()
    email = str(form.get("email", "")).strip().lower()
    password = str(form.get("password", ""))
    with db() as conn:
        u = one(conn, "SELECT * FROM users WHERE email=?", (email,))
        if not u or not verify_password(password, u["password_hash"]):
            log.warning("登录失败 %s ip=%s", email, client_ip(request))
            return fail("邮箱或密码错误", 401)
        if u["status"] == "banned":
            return fail("账号已被停用，请联系管理员", 403)
        conn.execute("UPDATE users SET last_login_at=? WHERE id=?", (now(), u["id"]))
        audit(conn, email, "login", "App 登录", client_ip(request))
        token = core.create_session(conn, u["id"], u["email"], "user")
    log.info("登录 %s", email)
    return ok({"token": token,
               "user": {"id": u["id"], "email": u["email"],
                        "nickname": u["nickname"], "role": "user"}})


@app.post("/api/auth/reset_password")
async def reset_api(request: Request):
    form = await request.form()
    email = str(form.get("email", "")).strip().lower()
    code = str(form.get("code", "")).strip()
    password = str(form.get("password", ""))
    if len(password) < 8:
        return fail("密码至少 8 位")
    with db() as conn:
        row = one(conn, "SELECT * FROM verify_codes WHERE email=? AND purpose='reset' "
                        "AND used=0 ORDER BY created_at DESC LIMIT 1", (email,))
        if not row or row["expires_at"] < now() or row["code"] != code:
            return fail("验证码无效或已过期")
        conn.execute("UPDATE users SET password_hash=? WHERE email=?",
                     (hash_password(password), email))
        conn.execute("UPDATE verify_codes SET used=1 WHERE email=? AND purpose='reset'", (email,))
        conn.execute("DELETE FROM sessions WHERE email=?", (email,))
        audit(conn, email, "reset_password", "", client_ip(request))
    log.info("重置密码 %s", email)
    return ok()


@app.post("/api/auth/logout")
def logout(request: Request):
    tok = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    core.drop_session(tok)
    return ok()


# =========================================================================
# 首屏聚合
# =========================================================================
def _profile(conn, pid: str) -> dict:
    r = one(conn, "SELECT * FROM pair_profile WHERE pair_id=?", (pid,))
    if r is None:
        conn.execute("INSERT INTO pair_profile(pair_id,updated_at) VALUES(?,?)", (pid, now()))
        r = one(conn, "SELECT * FROM pair_profile WHERE pair_id=?", (pid,))
    try:
        names = json.loads(r["names_json"] or "{}")
        if not isinstance(names, dict):
            names = {}
    except Exception:
        names = {}
    prefs = dict(DEFAULT_PREFS)
    try:
        saved = json.loads(r["prefs_json"] or "{}")
        if isinstance(saved, dict):
            prefs.update({k: bool(v) for k, v in saved.items() if k in DEFAULT_PREFS})
    except Exception:
        pass
    return {"start_date": r["start_date"] or "",
            "names": {str(k): str(v) for k, v in names.items()},
            "nas_url": r["nas_url"] or "",
            "prefs": prefs,
            "listen_goal_min": int(r["listen_goal_min"] or 0)}


def _save_profile(conn, pid: str, **fields) -> None:
    sets, args = [], []
    for k in ("start_date", "names_json", "nas_url", "prefs_json", "listen_goal_min"):
        if k in fields:
            sets.append(f"{k}=?")
            args.append(fields[k])
    if not sets:
        return
    sets.append("updated_at=?")
    args.append(now())
    args.append(pid)
    conn.execute(f"UPDATE pair_profile SET {','.join(sets)} WHERE pair_id=?", tuple(args))


def _listen(conn, pid: str) -> dict:
    r = one(conn, "SELECT * FROM listen_stats WHERE pair_id=?", (pid,))
    if r is None:
        conn.execute("INSERT INTO listen_stats(pair_id,seconds,goal_min,updated_at) "
                     "VALUES(?,?,?,?)", (pid, 0, 0, now()))
        return {"seconds": 0, "goal_min": 0}
    return {"seconds": int(r["seconds"]), "goal_min": int(r["goal_min"])}


# ---- 留言：评论区 + 按周记录 ----
def _week_start(ts: int | None = None) -> int:
    """本周一 00:00 的时间戳（按服务器本地时区）。"""
    t = time.localtime(ts if ts else now())
    base = int(time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1)))
    return base - t.tm_wday * 86400


def _week_label(start: int) -> str:
    a = time.strftime("%m月%d日", time.localtime(start))
    b = time.strftime("%m月%d日", time.localtime(start + 6 * 86400))
    return f"{a} – {b}"


def _msg_rows(conn, pid: str, uid: int, q: str = "", limit: int = 200) -> list:
    sql = ("SELECT m.id,m.from_uid,m.content,m.created_at,us.nickname "
           "FROM messages m LEFT JOIN users us ON us.id=m.from_uid "
           "WHERE m.pair_id=?")
    args = [pid]
    if q:
        sql += " AND m.content LIKE ?"
        args.append(f"%{q}%")
    sql += " ORDER BY m.id DESC LIMIT ?"
    args.append(max(1, min(int(limit), 500)))
    out = []
    for r in rows(conn, sql, tuple(args)):
        out.append({"id": r["id"], "mine": r["from_uid"] == uid,
                    "from": r["nickname"] or ("我" if r["from_uid"] == uid else "TA"),
                    "content": r["content"], "at": r["created_at"],
                    "week": _week_start(r["created_at"])})
    return out


_WEEK_CN = "一二三四五六日"


def _day_key(ts: int) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts))


def _day_label(ts: int) -> str:
    t = time.localtime(ts)
    return "%d月%d日 周%s" % (t.tm_mon, t.tm_mday, _WEEK_CN[t.tm_wday])


def _today_label() -> str:
    now_ts = now()
    return "今天 · " + _day_label(now_ts)


def _msg_days(items: list) -> list:
    """把留言按天结算，最新的天在前；每天内部按时间正序。"""
    groups, meta = {}, {}
    for it in items:
        k = _day_key(it["at"])
        if k not in groups:
            groups[k] = []
            meta[k] = _day_label(it["at"])
        groups[k].append(it)
    out = []
    for k in sorted(groups, reverse=True):
        lst = sorted(groups[k], key=lambda x: x["at"])
        out.append({"date": k, "label": meta[k], "count": len(lst),
                    "first": lst[0]["at"], "last": lst[-1]["at"], "items": lst})
    return out


def _msg_dates(days: list) -> list:
    """给前端的日期筛选项：有记录的每一天，带条数。"""
    return [{"date": d["date"], "label": d["label"], "count": d["count"]} for d in days]


def _msg_weeks(items: list) -> list:
    """把留言按周分组，最新的周在前。"""
    groups = {}
    for it in items:
        groups.setdefault(it["week"], []).append(it)
    out = []
    for start in sorted(groups, reverse=True):
        lst = sorted(groups[start], key=lambda x: x["at"])
        out.append({"start": start, "label": _week_label(start),
                    "count": len(lst), "items": lst})
    return out


@app.get("/api/ui/pair/inbox")
def ui_pair_inbox(request: Request):
    """配对信箱：App 每 12 秒轻量拉一次，有新邀请就在首页弹窗。"""
    u = require_user(request)
    uid = u["uid"]
    with db() as conn:
        paired = one(conn, "SELECT id FROM pairs WHERE uid_a=? OR uid_b=?", (uid, uid)) is not None
        inc = rows(conn, "SELECT r.id,r.from_uid,r.created_at,u.nickname,u.email "
                         "FROM pair_requests r JOIN users u ON u.id=r.from_uid "
                         "WHERE r.to_uid=? AND r.status='pending' ORDER BY r.id DESC", (uid,))
        out = rows(conn, "SELECT r.id,r.to_uid,r.created_at,u.nickname,u.email "
                         "FROM pair_requests r JOIN users u ON u.id=r.to_uid "
                         "WHERE r.from_uid=? AND r.status='pending' ORDER BY r.id DESC", (uid,))
        code = ensure_pair_code(conn, uid)
        left = pair_code_left(conn, uid)
    return ok({
        "paired": paired,
        "pair_code": code,
        "pair_code_left": left,
        "incoming": [{"id": r["id"], "uid": r["from_uid"],
                      "name": r["nickname"] or r["email"], "at": r["created_at"]}
                     for r in inc],
        "outgoing": [{"id": r["id"], "uid": r["to_uid"],
                      "name": r["nickname"] or r["email"], "at": r["created_at"]}
                     for r in out],
    })


@app.get("/api/ui/bootstrap")
def ui_bootstrap(request: Request):
    u = require_user(request)
    uid = u["uid"]
    today = time.strftime("%Y-%m-%d")

    with db() as conn:
        me = one(conn, "SELECT id,nickname,email,avatar,pair_code FROM users WHERE id=?", (uid,))
        if me and not me["pair_code"]:
            ensure_pair_code(conn, uid)
            me = one(conn, "SELECT id,nickname,email,avatar,pair_code FROM users WHERE id=?", (uid,))
        pid = pair_id_of(conn, uid)
        partner_id = partner_of(conn, uid)
        partner = one(conn, "SELECT id,nickname,avatar,pair_code FROM users WHERE id=?",
                      (partner_id,)) if partner_id else None

        prof = _profile(conn, pid)
        names = prof["names"]
        my_name = names.get(str(uid)) or (me["nickname"] if me else "") or "我"
        ta_name = names.get(str(partner_id)) or ((partner["nickname"] if partner else "") or "TA")

        days = None
        if prof["start_date"]:
            try:
                t0 = time.mktime(time.strptime(prof["start_date"], "%Y-%m-%d"))
                d0 = time.mktime(time.strptime(today, "%Y-%m-%d"))
                days = max(1, int(round((d0 - t0) / 86400)))
            except Exception:
                days = None

        checks_rows = rows(conn, "SELECT id,title FROM checks "
                                 "WHERE pair_id=? AND deleted=0 ORDER BY created_at", (pid,))
        ticked = {r["check_id"] for r in rows(
            conn, "SELECT check_id FROM check_ticks WHERE day=? AND uid=?", (today, uid))}
        partner_ticks = 0
        if partner_id:
            partner_ticks = len(rows(
                conn, "SELECT check_id FROM check_ticks t JOIN checks c ON c.id=t.check_id "
                      "WHERE c.pair_id=? AND c.deleted=0 AND t.day=? AND t.uid=?",
                (pid, today, partner_id)))
        ta_ticked = set()
        if partner_id:
            ta_ticked = {r["check_id"] for r in rows(
                conn, "SELECT check_id FROM check_ticks WHERE day=? AND uid=?", (today, partner_id))}
        checks_out = [{"id": r["id"], "text": r["title"], "done": r["id"] in ticked,
                       "ta": r["id"] in ta_ticked}
                      for r in checks_rows]
        total = len(checks_out)
        mine_ticks = len([c for c in checks_out if c["done"]])

        # 留言：评论区的最近 60 条（本周条数给首页角标）
        recent_msgs = _msg_rows(conn, pid, uid, "", 60)
        for m in recent_msgs:
            m["from"] = my_name if m["mine"] else ta_name
        messages = list(reversed(recent_msgs))          # 老的在前，好按顺序排
        week0 = _week_start()
        day0 = int(time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")))
        msg_week = {
            "label": _week_label(week0),
            "count": len([m for m in recent_msgs if m["at"] >= week0]),
            "today": len([m for m in recent_msgs if m["at"] >= day0]),
            "total": one(conn, "SELECT COUNT(*) c FROM messages WHERE pair_id=?", (pid,))["c"],
        }
        message = None
        if messages:
            last = messages[-1]
            message = {"content": last["content"], "at": last["at"], "from": last["from"]}

        # 待确认的配对请求
        req_in = rows(conn, "SELECT r.id,r.from_uid,r.created_at,u.nickname,u.email "
                            "FROM pair_requests r JOIN users u ON u.id=r.from_uid "
                            "WHERE r.to_uid=? AND r.status='pending' ORDER BY r.id DESC",
                      (uid,))
        req_out = rows(conn, "SELECT r.id,r.to_uid,r.created_at,u.nickname,u.email "
                             "FROM pair_requests r JOIN users u ON u.id=r.to_uid "
                             "WHERE r.from_uid=? AND r.status='pending' ORDER BY r.id DESC",
                       (uid,))

        anns = []
        for r in rows(conn, "SELECT id,title,date FROM anniversaries "
                            "WHERE pair_id=? AND deleted=0 ORDER BY date", (pid,)):
            left = None
            try:
                t = time.mktime(time.strptime(r["date"], "%Y-%m-%d"))
                d0 = time.mktime(time.strptime(today, "%Y-%m-%d"))
                left = int(round((t - d0) / 86400))
            except Exception:
                pass
            anns.append({"id": r["id"], "title": r["title"], "date": r["date"], "days_left": left})
        anns.sort(key=lambda x: (x["days_left"] is None,
                                 x["days_left"] if x["days_left"] is not None else 0))

        # 相册：只给 id 和封面索引，图片走 /api/ui/photo
        album = []
        for r in rows(conn, "SELECT id,note,media_json,created_at,uploader_uid FROM album_items "
                            "WHERE pair_id=? AND deleted=0 ORDER BY created_at DESC LIMIT 60", (pid,)):
            urls = media_urls(r["media_json"])
            if not urls:
                continue
            album.append({"id": r["id"], "note": r["note"], "count": len(urls),
                          "at": r["created_at"], "cover": 0})
        photos = [{"id": a["id"], "url": f"/api/ui/photo/{a['id']}", "note": a["note"]}
                  for a in album[:12]]

        tracks = [{"id": r["id"], "title": r["title"], "artist": r["artist"],
                   "duration": r["duration"], "url": r["url"]}
                  for r in rows(conn, "SELECT id,title,artist,duration,url FROM tracks "
                                      "WHERE pair_id=? AND deleted=0 ORDER BY sort_index, created_at",
                                (pid,))]
        watch = [{"id": r["id"], "url": r["url"], "title": r["title"], "site": r["site"],
                  "duration": r["duration"]}
                 for r in rows(conn, "SELECT id,url,title,site,duration FROM watch_items "
                                     "WHERE pair_id=? AND deleted=0 ORDER BY created_at DESC", (pid,))]

        loc = {"mine": None, "partner": None, "distance_km": None,
               "share": prof["prefs"].get("share_location", False),
               "arrive": prof["prefs"].get("arrive_alert", False)}
        mine_loc = one(conn, "SELECT lat,lng,accuracy,label,updated_at FROM locations "
                             "WHERE pair_id=? AND uid=?", (pid, uid))
        if mine_loc and mine_loc["updated_at"]:
            loc["mine"] = {"lat": mine_loc["lat"], "lng": mine_loc["lng"],
                           "acc": mine_loc["accuracy"], "label": mine_loc["label"],
                           "at": mine_loc["updated_at"]}
        if partner_id:
            other = one(conn, "SELECT lat,lng,accuracy,label,updated_at FROM locations "
                              "WHERE pair_id=? AND uid=?", (pid, partner_id))
            if other and other["updated_at"]:
                loc["partner"] = {"lat": other["lat"], "lng": other["lng"],
                                  "acc": other["accuracy"], "label": other["label"],
                                  "at": other["updated_at"]}
        if loc["mine"] and loc["partner"]:
            loc["distance_km"] = _distance(loc["mine"]["lat"], loc["mine"]["lng"],
                                           loc["partner"]["lat"], loc["partner"]["lng"])

        stats = {
            "records": one(conn, "SELECT COUNT(*) c FROM posts WHERE pair_id=? AND deleted=0", (pid,))["c"],
            "photos": one(conn, "SELECT COUNT(*) c FROM album_items WHERE pair_id=? AND deleted=0", (pid,))["c"],
            "anniversaries": one(conn, "SELECT COUNT(*) c FROM anniversaries WHERE pair_id=? AND deleted=0", (pid,))["c"],
        }
        listen = _listen(conn, pid)
        listen["goal_min"] = listen["goal_min"] or prof["listen_goal_min"]

        s = all_settings(conn)
        music = [_pub_src(x) for x in get_json_setting(s, "music_sources", [])
                 if x.get("enabled", True)]
        video = [_pub_src(x) for x in get_json_setting(s, "video_sources", [])
                 if x.get("enabled", True)]
        map_cfg = resolve_map(s)
        code_left = pair_code_left(conn, uid)
        ui_set = apply_settings_snapshot(conn, uid)

    return ok({
        "user": {"uid": uid, "nickname": me["nickname"] if me else "",
                 "email": me["email"] if me else "", "avatar": me["avatar"] if me else ""},
        "partner": {"nickname": partner["nickname"] if partner else "",
                    "avatar": partner["avatar"] if partner else ""} if partner else None,
        "paired": partner is not None,
        "pair_code": (me["pair_code"] if me else "") or "",
        "pair_code_left": code_left,
        "app_settings": ui_set,
        "start_date": prof["start_date"] or None,
        "days": days,
        "names": {"me": my_name, "ta": ta_name},
        "message": message,
        "messages": messages,
        "msg_week": msg_week,
        "pair_requests": {
            "incoming": [{"id": r["id"], "uid": r["from_uid"],
                          "name": r["nickname"] or r["email"],
                          "at": r["created_at"]} for r in req_in],
            "outgoing": [{"id": r["id"], "uid": r["to_uid"],
                          "name": r["nickname"] or r["email"],
                          "at": r["created_at"]} for r in req_out],
        },
        "checks": checks_out,
        "progress": {"mine": mine_ticks, "partner": partner_ticks, "total": total},
        "anniversaries": anns,
        "photos": photos,
        "album": album,
        "tracks": tracks,
        "nas_url": prof["nas_url"],
        "watch": watch,
        "location": loc,
        "listen": listen,
        "map": map_cfg,
        "music_sources": music,
        "video_sources": video,
        "stats": stats,
        "prefs": prof["prefs"],
    })


def _distance(lat1, lng1, lat2, lng2) -> float:
    a1, o1, a2, o2 = radians(lat1), radians(lng1), radians(lat2), radians(lng2)
    h = sin((a2 - a1) / 2) ** 2 + cos(a1) * cos(a2) * sin((o2 - o1) / 2) ** 2
    return round(6371 * 2 * asin(sqrt(min(1.0, h))), 1)


# =========================================================================
# 相册
# =========================================================================
@app.get("/api/ui/album")
def album_list(request: Request):
    u = require_user(request)
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        rs = rows(conn, "SELECT a.id,a.note,a.media_json,a.created_at,us.nickname "
                        "FROM album_items a JOIN users us ON us.id=a.uploader_uid "
                        "WHERE a.pair_id=? AND a.deleted=0 ORDER BY a.created_at DESC", (pid,))
    out = []
    for r in rs:
        n = len(media_urls(r["media_json"]))
        if n:
            out.append({"id": r["id"], "note": r["note"], "count": n,
                        "at": r["created_at"], "author": r["nickname"], "cover": 0})
    return ok(out)


@app.post("/api/ui/album")
async def album_add(request: Request):
    """一次最多 9 张，body 为 JSON：{note, media:[dataURL...]}"""
    u = require_user(request)
    try:
        body = await request.json()
    except Exception:
        return fail("提交格式不对")
    media = clean_media(body.get("media"))
    note = str(body.get("note") or "").strip()[:200]
    if not media:
        return fail("没有可保存的图片")
    aid = os.urandom(8).hex()
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        conn.execute("INSERT INTO album_items(id,pair_id,uploader_uid,note,media_json,created_at) "
                     "VALUES(?,?,?,?,?,?)",
                     (aid, pid, u["uid"], note,
                      json.dumps(media, ensure_ascii=False), now()))
    log.info("相册上传 uid=%s 张数=%s", u["uid"], len(media))
    return ok({"id": aid, "count": len(media)})


@app.post("/api/ui/album/{aid}/delete")
def album_delete(request: Request, aid: str):
    u = require_user(request)
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        r = one(conn, "SELECT uploader_uid FROM album_items WHERE id=? AND pair_id=? AND deleted=0",
                (aid, pid))
        if not r:
            return fail("照片不存在", 404)
        conn.execute("UPDATE album_items SET deleted=1 WHERE id=?", (aid,))
    return ok()


@app.get("/api/ui/photo/{item_id}")
def ui_photo(item_id: str, request: Request, i: int = 0, dl: int = 0):
    u = require_user(request)
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        r = one(conn, "SELECT media_json FROM album_items "
                      "WHERE id=? AND pair_id=? AND deleted=0", (item_id, pid))
    if not r:
        raise HTTPException(404, "图片不存在")
    urls = media_urls(r["media_json"])
    if not urls or i >= len(urls) or i < 0:
        raise HTTPException(404, "图片不存在")
    src = urls[i]
    if src.startswith("data:"):
        head, _, b64 = src.partition(",")
        mime = head[5:].split(";")[0] or "image/jpeg"
        try:
            import base64
            raw = base64.b64decode(b64)
        except Exception:
            raise HTTPException(500, "图片数据损坏")
        hdrs = {"Cache-Control": "private, max-age=86400"}
        if dl:
            ext = "png" if "png" in mime else ("webp" if "webp" in mime else "jpg")
            hdrs["Content-Disposition"] = (
                f'attachment; filename="eonest-{item_id}-{i}.{ext}"')
        return Response(content=raw, media_type=mime, headers=hdrs)
    return RedirectResponse(src, status_code=302)


# =========================================================================
# 头像 / 应用设置（云端保存，换手机也保持）
# =========================================================================
MAX_AVATAR = 1_200_000
MAX_BG = 1_600_000


@app.post("/api/ui/avatar")
async def ui_avatar(request: Request):
    """App 里换头像：传压缩后的 dataURL，后台用户列表同步能看到。"""
    u = require_user(request)
    try:
        body = await request.json()
    except Exception:
        return fail("提交格式不对")
    img = str(body.get("avatar") or "").strip()
    if img and not img.startswith("data:image/"):
        return fail("头像格式不对")
    if len(img) > MAX_AVATAR:
        return fail("头像太大了，换一张小一点的")
    with db() as conn:
        conn.execute("UPDATE users SET avatar=? WHERE id=?", (img, u["uid"]))
    return ok({"avatar": img})


@app.get("/api/ui/appsettings")
def ui_appsettings_get(request: Request):
    u = require_user(request)
    with db() as conn:
        return ok(apply_settings_snapshot(conn, u["uid"]))


@app.post("/api/ui/appsettings")
async def ui_appsettings_save(request: Request):
    """外观设置（玻璃质感 / 深浅色 / 背景图）存到云端。"""
    u = require_user(request)
    try:
        body = await request.json()
    except Exception:
        return fail("提交格式不对")
    glass = str(body.get("glass") or "")[:20]
    theme = str(body.get("theme") or "")[:20]
    bg = str(body.get("bg") or "")
    if bg and not bg.startswith("data:image/"):
        return fail("背景格式不对")
    if len(bg) > MAX_BG:
        return fail("背景图太大了，换一张小一点的")
    with db() as conn:
        save_settings_snapshot(conn, u["uid"], glass, theme, bg)
    return ok({"saved": 1})


# =========================================================================
# 资料 / 清单 / 留言 / 纪念日
# =========================================================================
@app.post("/api/ui/profile")
async def ui_profile_save(request: Request):
    form = await request.form()
    name_me = str(form.get("name_me", "")).strip()
    name_ta = str(form.get("name_ta", "")).strip()
    start_date = str(form.get("start_date", "")).strip()
    u = require_user(request)
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        prof = _profile(conn, pid)
        names = prof["names"]
        if name_me:
            names[str(u["uid"])] = name_me
            conn.execute("UPDATE users SET nickname=? WHERE id=?", (name_me, u["uid"]))
        partner_id = partner_of(conn, u["uid"])
        if name_ta and partner_id:
            names[str(partner_id)] = name_ta
        fields = {"names_json": json.dumps(names, ensure_ascii=False)}
        if start_date:
            try:
                time.strptime(start_date, "%Y-%m-%d")
                fields["start_date"] = start_date
            except Exception:
                return fail("日期格式要是 YYYY-MM-DD")
        _save_profile(conn, pid, **fields)
    return ok()


@app.post("/api/ui/checks")
async def ui_check_add(request: Request):
    u = require_user(request)
    form = await request.form()
    title = str(form.get("title", "")).strip()
    if not title:
        return fail("标题不能为空")
    cid = os.urandom(8).hex()
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        conn.execute("INSERT INTO checks(id,pair_id,title,streak,created_at) VALUES(?,?,?,?,?)",
                     (cid, pid, title[:120], 0, now()))
    return ok({"id": cid})


@app.post("/api/ui/checks/{cid}/toggle")
async def ui_check_toggle(request: Request, cid: str):
    """on=1 强制勾上、on=0 强制取消、不带就取反（幂等，前端乐观更新用）。"""
    u = require_user(request)
    on = -1
    try:
        body = await request.json()
        if isinstance(body, dict) and body.get("on") in (0, 1, True, False):
            on = 1 if body.get("on") else 0
    except Exception:
        pass
    today = time.strftime("%Y-%m-%d")
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        partner_id = partner_of(conn, u["uid"])
        if not one(conn, "SELECT id FROM checks WHERE id=? AND pair_id=? AND deleted=0", (cid, pid)):
            return fail("清单项不存在", 404)
        hit = one(conn, "SELECT 1 FROM check_ticks WHERE check_id=? AND uid=? AND day=?",
                  (cid, u["uid"], today))
        want = bool(hit)
        if on in (0, 1):
            want = bool(on)
        else:
            want = not want
        if want and not hit:
            conn.execute("INSERT INTO check_ticks(check_id,uid,day,created_at) VALUES(?,?,?,?)",
                         (cid, u["uid"], today, now()))
        if (not want) and hit:
            conn.execute("DELETE FROM check_ticks WHERE check_id=? AND uid=? AND day=?",
                         (cid, u["uid"], today))
        done = want
        ta_done = bool(partner_id and one(
            conn, "SELECT 1 FROM check_ticks WHERE check_id=? AND uid=? AND day=?",
            (cid, partner_id, today)))
    return ok({"done": done, "ta": ta_done})


@app.post("/api/ui/checks/{cid}/delete")
def ui_check_delete(request: Request, cid: str):
    u = require_user(request)
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        conn.execute("UPDATE checks SET deleted=1 WHERE id=? AND pair_id=?", (cid, pid))
        conn.execute("DELETE FROM check_ticks WHERE check_id=?", (cid,))
    return ok()


@app.post("/api/ui/feedback")
async def ui_feedback(request: Request):
    """App 里的用户反馈：内容写进 feedback 表，后台列表看。"""
    u = require_user(request)
    form = await request.form()
    kind = str(form.get("kind", "other")).strip()[:20] or "other"
    content = str(form.get("content", "")).strip()
    contact = str(form.get("contact", "")).strip()[:120]
    if len(content) < 5:
        return fail("再多写几句吧，至少 5 个字")
    with db() as conn:
        recent = one(conn, "SELECT COUNT(*) c FROM feedback WHERE uid=? AND created_at>?",
                     (u["uid"], now() - 86400))["c"]
        if recent >= 5:
            return fail("今天已经提交过 5 条了，明天再来吧")
        conn.execute("INSERT INTO feedback(uid,email,nickname,kind,content,contact,status,created_at) "
                     "VALUES(?,?,?,?,?,?,?,?)",
                     (u["uid"], u.get("email", ""), u.get("nickname", ""), kind,
                      content[:2000], contact, "open", now()))
    log.info("收到反馈 uid=%s kind=%s len=%s", u["uid"], kind, len(content))
    return ok({"received": True})


@app.post("/api/ui/message")
async def ui_message(request: Request):
    u = require_user(request)
    form = await request.form()
    content = str(form.get("content", "")).strip()
    if not content:
        return fail("留言不能为空")
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        conn.execute("INSERT INTO messages(pair_id,from_uid,content,created_at) VALUES(?,?,?,?)",
                     (pid, u["uid"], content[:500], now()))
    return ok()


@app.get("/api/ui/feedback/mine")
def ui_feedback_mine(request: Request, limit: int = 30):
    """自己的反馈记录 + 官方回复，App 里「关于 → 反馈记录」看。"""
    u = require_user(request)
    n = max(1, min(60, int(limit or 30)))
    with db() as conn:
        recs = rows(conn, "SELECT id,kind,content,status,reply,replied_at,created_at "
                          "FROM feedback WHERE uid=? ORDER BY id DESC LIMIT ?", (u["uid"], n))
    return ok([dict(r) for r in rs_iter(recs)])


@app.get("/api/ui/feedback/quick")
def ui_feedback_quick():
    """提交反馈时可以点的常见问题标签（后台可编辑）。"""
    with db() as conn:
        s = all_settings(conn)
    return ok(get_json_setting(s, "fb_quick", []) or [])


def rs_iter(recs):
    return recs

@app.post("/api/ui/usage")
async def ui_usage_report(request: Request):
    """App 把今天各应用的前台时长报上来（Android UsageStats），只给配对双方看。"""
    u = require_user(request)
    form = await request.form()
    day = (str(form.get("day", "")) or time.strftime("%Y-%m-%d"))[:10]
    raw = str(form.get("items", "") or "[]")
    try:
        items = json.loads(raw) if raw.strip().startswith("[") else []
    except Exception:
        items = []
    if not isinstance(items, list):
        items = []
    rows_in = []
    for it in items[:60]:
        if not isinstance(it, dict):
            continue
        pkg = str(it.get("pkg", "")).strip()[:120]
        label = str(it.get("label", "") or "").strip()[:60]
        try:
            ms = int(it.get("ms") or 0)
        except Exception:
            ms = 0
        if not pkg or ms <= 0 or pkg == "com.eonest.app":
            continue
        rows_in.append((u["uid"], day, pkg, label, ms, now()))
    with db() as conn:
        conn.execute("DELETE FROM usage_stats WHERE uid=? AND day=?", (u["uid"], day))
        for r in rows_in:
            conn.execute("INSERT OR REPLACE INTO usage_stats(uid,day,pkg,label,ms,updated_at) "
                         "VALUES(?,?,?,?,?,?)", r)
    return ok({"saved": len(rows_in), "day": day})


@app.get("/api/ui/usage")
def ui_usage_get(request: Request, day: str = ""):
    """今天我和 TA 的应用使用排行（各取前 30）。"""
    u = require_user(request)
    day = (day or time.strftime("%Y-%m-%d"))[:10]
    with db() as conn:
        mate = partner_of(conn, u["uid"])
        mine = [dict(r) for r in rows(
            conn, "SELECT pkg,label,ms,updated_at FROM usage_stats "
                  "WHERE uid=? AND day=? ORDER BY ms DESC LIMIT 40", (u["uid"], day))]
        ta = []
        if mate:
            ta = [dict(r) for r in rows(
                conn, "SELECT pkg,label,ms,updated_at FROM usage_stats "
                      "WHERE uid=? AND day=? ORDER BY ms DESC LIMIT 40", (mate, day))]
        last = one(conn, "SELECT MAX(updated_at) m FROM usage_stats WHERE uid=?", (u["uid"],))
    return ok({"day": day, "paired": bool(mate), "mine": mine, "ta": ta,
               "updated_at": (last or {}).get("m") if isinstance(last, dict) else None})
@app.get("/api/ui/messages")
def ui_messages(request: Request, q: str = "", date: str = "", limit: int = 400):
    """留言记录：按天结算返回，可带 q 搜内容、带 date=YYYY-MM-DD 只看某一天。"""
    u = require_user(request)
    date = (date or "").strip()
    if date:
        try:
            time.strptime(date, "%Y-%m-%d")
        except Exception:
            return fail("日期格式要是 YYYY-MM-DD")
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        partner_id = partner_of(conn, u["uid"])
        prof = _profile(conn, pid)
        me_row = one(conn, "SELECT nickname FROM users WHERE id=?", (u["uid"],))
        my_name = prof["names"].get(str(u["uid"])) or (me_row["nickname"] if me_row else "") or "我"
        ta_name = ""
        if partner_id:
            ta_row = one(conn, "SELECT nickname FROM users WHERE id=?", (partner_id,))
            ta_name = prof["names"].get(str(partner_id)) or (ta_row["nickname"] if ta_row else "")
        ta_name = ta_name or "TA"
        items = _msg_rows(conn, pid, u["uid"], q.strip(), limit)
        for m in items:
            m["from"] = my_name if m["mine"] else ta_name
        days_all = _msg_days(items)
        dates = _msg_dates(days_all)
        if date:
            items = [m for m in items if _day_key(m["at"]) == date]
        days = _msg_days(items)
    return ok({"days": days, "dates": dates, "count": len(items), "q": q.strip(),
               "date": date, "today": _today_label()})


@app.post("/api/ui/anniversaries")
async def ui_ann_add(request: Request):
    u = require_user(request)
    form = await request.form()
    title = str(form.get("title", "")).strip()
    date = str(form.get("date", "")).strip()
    if not title:
        return fail("名称不能为空")
    try:
        time.strptime(date, "%Y-%m-%d")
    except Exception:
        return fail("日期格式要是 YYYY-MM-DD")
    aid = os.urandom(8).hex()
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        conn.execute("INSERT INTO anniversaries(id,pair_id,title,date,plan,created_at) "
                     "VALUES(?,?,?,?,?,?)", (aid, pid, title[:80], date, "", now()))
    return ok({"id": aid})


@app.post("/api/ui/anniversaries/{aid}/delete")
def ui_ann_delete(request: Request, aid: str):
    u = require_user(request)
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        conn.execute("UPDATE anniversaries SET deleted=1 WHERE id=? AND pair_id=?", (aid, pid))
    return ok()


# =========================================================================
# 一起听
# =========================================================================
@app.post("/api/ui/nas")
async def ui_nas_save(request: Request):
    u = require_user(request)
    form = await request.form()
    url = str(form.get("url", "")).strip()
    if url and not url.startswith(("http://", "https://")):
        return fail("地址要以 http:// 或 https:// 开头")
    fetched = _import_dir(url) if url else []
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        _save_profile(conn, pid, nas_url=url)
        if fetched:
            conn.execute("UPDATE tracks SET deleted=1 WHERE pair_id=?", (pid,))
            for i, (title, full) in enumerate(fetched):
                conn.execute("INSERT INTO tracks(id,pair_id,title,artist,duration,url,"
                             "sort_index,created_at) VALUES(?,?,?,?,?,?,?,?)",
                             (os.urandom(8).hex(), pid, title, "NAS 音乐库", 0, full, i, now()))
    return ok({"nas_url": url, "tracks": len(fetched)})


def _pub_src(x: dict) -> dict:
    """给 App 的源：去掉 inline 全文，只留标识字段。"""
    return {k: v for k, v in x.items() if k != "inline"}


def _import_dir(url: str, text: str = "") -> list:
    """抓 HTTP 目录下的音频文件；text 不为空时直接用（后台直接传的 js/m3u）。"""
    if text:
        html = text
    elif url:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Eonest/1.1"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                html = resp.read(300_000).decode("utf-8", "ignore")
        except Exception as e:
            log.warning("音乐目录抓取失败 %s: %s", url, e)
            return []
    else:
        return []
    out = []
    base = url.rsplit("/", 1)[0] if url else ""
    for href, name in re.findall(
            r'<a[^>]+href="([^"]+\.(?:mp3|m4a|flac|aac|ogg|wav))"[^>]*>([^<]*)</a>', html, re.I):
        title = (name or href.rsplit("/", 1)[-1]).strip() or href.rsplit("/", 1)[-1]
        full = href if href.startswith("http") else (base.rstrip("/") + "/" + href.lstrip("/") if base else href)
        out.append((title[:120], full))
        if len(out) >= 200:
            break
    return out


def _import_m3u(url: str, text: str = "") -> list:
    if not text:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Eonest/1.1"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                text = resp.read(500_000).decode("utf-8", "ignore")
        except Exception as e:
            log.warning("m3u 抓取失败 %s: %s", url, e)
            return []
    out, title, artist = [], "", ""
    for line in text.splitlines():
        line = line.strip()
        if line.upper().startswith("#EXTINF"):
            meta = line.split(",", 1)[-1].strip()
            if " - " in meta:
                artist, title = [x.strip() for x in meta.split(" - ", 1)]
            else:
                title, artist = meta, ""
        elif line and not line.startswith("#"):
            base = url.rsplit("/", 1)[0] if url else ""
            full = line if line.startswith("http") else (base + "/" + line if base else line)
            out.append(((title or full.rsplit("/", 1)[-1])[:120], full))
            title, artist = "", ""
            if len(out) >= 500:
                break
    return out


@app.post("/api/ui/music/import")
async def music_import(request: Request):
    """从前端选的音源导入曲目（后端抓取，App 不用直接访问 NAS）。"""
    u = require_user(request)
    form = await request.form()
    sid = str(form.get("source_id", "")).strip()
    with db() as conn:
        s = all_settings(conn)
        sources = get_json_setting(s, "music_sources", [])
    src = next((x for x in sources if str(x.get("id")) == sid), None)
    if not src:
        return fail("音源不存在", 404)
    kind = (src.get("type") or "dir").lower()
    text = src.get("inline") or ""
    if kind == "m3u":
        items = _import_m3u(src["url"], text)
    elif kind == "js":
        items = _import_js(src["url"], text)
    else:
        items = _import_dir(src["url"], text)
    if not items:
        return fail("这个音源没有抓到曲目，检查地址或格式")
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        conn.execute("UPDATE tracks SET deleted=1 WHERE pair_id=?", (pid,))
        for i, (title, full) in enumerate(items):
            conn.execute("INSERT INTO tracks(id,pair_id,title,artist,duration,url,"
                         "sort_index,created_at) VALUES(?,?,?,?,?,?,?,?)",
                         (os.urandom(8).hex(), pid, title,
                          src.get("name") or "音源", 0, full, i, now()))
    log.info("导入音源 uid=%s source=%s 曲目=%s", u["uid"], sid, len(items))
    return ok({"count": len(items), "source": src.get("name")})


def _fetch_text(url: str, limit: int = 4_000_000) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Eonest/1.3"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read(limit).decode("utf-8", "ignore")


def _import_js(url: str, text: str = "") -> list:
    """JS 音源：常见写法是 [{name/title, url}]，也兼容直接写一堆音频链接。"""
    if not text:
        try:
            text = _fetch_text(url)
        except Exception as e:
            log.warning("js 音源抓取失败 %s: %s", url, e)
            return []
    out, seen = [], set()

    def add(title: str, link: str) -> None:
        title = (title or link.rsplit("/", 1)[-1])[:120] or "未命名曲目"
        link = link.strip()
        if not link.startswith(("http://", "https://")) or link in seen:
            return
        seen.add(link)
        out.append((title, link))

    # {title: 'x', url: 'y'} / {"name": "x", "url": "y"}（键可带引号，顺序可能颠倒）
    KEY = r"['\"]?(?:title|name)['\"]?"
    URLK = r"['\"]?url['\"]?"
    pairs = re.findall(
        r"\{[^{}]*?" + KEY + r"\s*:\s*['\"]([^'\"]+)['\"][^{}]*?" + URLK +
        r"\s*:\s*['\"]([^'\"]+)['\"]", text, re.S)
    pairs += [(b, a) for a, b in re.findall(
        r"\{[^{}]*?" + URLK + r"\s*:\s*['\"]([^'\"]+)['\"][^{}]*?" + KEY +
        r"\s*:\s*['\"]([^'\"]+)['\"]", text, re.S)]
    for title, link in pairs:
        add(title, link)
    if not out:
        for m in re.finditer(
                r"https?://[^\s'\"<>]+?\.(?:mp3|m4a|flac|aac|ogg|wav)(?:\?[^\s'\"<>]*)?",
                text, re.I):
            add("", m.group(0))
    return out[:500]


@app.get("/api/ui/video/search")
def video_search(request: Request, q: str = ""):
    """一起看：按片名搜后端导入的视频源索引 + 已一起看的记录。"""
    u = require_user(request)
    q = q.strip()
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        s = all_settings(conn)
        index = get_json_setting(s, "video_index", [])
        mine = rows(conn, "SELECT id,title,url,site FROM watch_items "
                          "WHERE pair_id=? AND deleted=0 ORDER BY created_at DESC", (pid,))
    out, seen = [], set()

    def hit(text: str) -> bool:
        return (not q) or (q.lower() in (text or "").lower())

    for it in index if isinstance(index, list) else []:
        if not isinstance(it, dict):
            continue
        title, url = str(it.get("title") or ""), str(it.get("url") or "")
        if not url or url in seen or not hit(title + " " + url):
            continue
        seen.add(url)
        out.append({"title": title or url.rsplit("/", 1)[-1], "url": url,
                    "source": it.get("source") or "视频源", "saved": False})
    for r in mine:
        if not hit(r["title"]):
            continue
        if r["url"] in seen:
            for o in out:
                if o["url"] == r["url"]:
                    o["saved"] = True
            continue
        seen.add(r["url"])
        out.append({"title": r["title"], "url": r["url"], "source": r["site"] or "已添加",
                    "saved": True})
    return ok({"items": out[:60], "q": q, "total": len(out)})


@app.post("/api/ui/tracks")
async def ui_tracks_set(request: Request):
    u = require_user(request)
    form = await request.form()
    try:
        items = json.loads(str(form.get("tracks", "[]")))
        if not isinstance(items, list):
            raise ValueError
    except Exception:
        return fail("曲目格式不对")
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        conn.execute("UPDATE tracks SET deleted=1 WHERE pair_id=?", (pid,))
        for i, it in enumerate(items[:500]):
            if not isinstance(it, dict):
                continue
            try:
                dur = int(float(it.get("duration") or 0))
            except Exception:
                dur = 0
            conn.execute("INSERT INTO tracks(id,pair_id,title,artist,duration,url,"
                         "sort_index,created_at) VALUES(?,?,?,?,?,?,?,?)",
                         (os.urandom(8).hex(), pid,
                          str(it.get("title") or "未命名曲目")[:120],
                          str(it.get("artist") or "")[:80], dur,
                          str(it.get("url") or "")[:600], i, now()))
    return ok({"count": len(items)})


@app.post("/api/ui/listen/tick")
async def listen_tick(request: Request):
    """前端每播 30 秒报一次，累计总听歌时长。"""
    u = require_user(request)
    form = await request.form()
    try:
        sec = int(float(form.get("seconds", 0)))
    except Exception:
        sec = 0
    sec = max(0, min(sec, 600))
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        _listen(conn, pid)
        conn.execute("UPDATE listen_stats SET seconds=seconds+?, updated_at=? WHERE pair_id=?",
                     (sec, now(), pid))
        st = _listen(conn, pid)
    return ok(st)


@app.post("/api/ui/listen/goal")
async def listen_goal(request: Request):
    """设置总听歌时长目标（小时）。0 表示不设目标。"""
    u = require_user(request)
    form = await request.form()
    try:
        hours = float(form.get("hours", 0))
    except Exception:
        return fail("时长格式不对")
    hours = max(0, min(hours, 100000))
    minutes = int(round(hours * 60))
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        _listen(conn, pid)
        conn.execute("UPDATE listen_stats SET goal_min=?, updated_at=? WHERE pair_id=?",
                     (minutes, now(), pid))
        _save_profile(conn, pid, listen_goal_min=minutes)
    return ok({"goal_min": minutes})


# =========================================================================
# 一起看
# =========================================================================
@app.post("/api/ui/watch")
async def ui_watch_add(request: Request):
    u = require_user(request)
    form = await request.form()
    url = str(form.get("url", "")).strip()
    sid = str(form.get("source_id", "")).strip()
    title = str(form.get("title", "")).strip()
    if sid:
        with db() as conn:
            s = all_settings(conn)
            src = next((x for x in get_json_setting(s, "video_sources", [])
                        if str(x.get("id")) == sid), None)
        if not src:
            return fail("视频源不存在", 404)
        url = src.get("url", "")
        title = title or src.get("name", "")
    if not url.startswith(("http://", "https://")):
        return fail("链接要以 http:// 或 https:// 开头")
    host = url.split("//", 1)[-1].split("/", 1)[0].replace("www.", "")
    wid = os.urandom(8).hex()
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        conn.execute("INSERT INTO watch_items(id,pair_id,url,title,site,duration,"
                     "created_by,created_at) VALUES(?,?,?,?,?,?,?,?)",
                     (wid, pid, url[:1000], (title or f"来自 {host} 的视频")[:140],
                      host[:60], "--:--", u["uid"], now()))
    return ok({"id": wid})


@app.post("/api/ui/watch/{wid}/delete")
def ui_watch_delete(request: Request, wid: str):
    u = require_user(request)
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        conn.execute("UPDATE watch_items SET deleted=1 WHERE id=? AND pair_id=?", (wid, pid))
    return ok()


# =========================================================================
# 位置
# =========================================================================
@app.post("/api/ui/location")
async def ui_location(request: Request):
    u = require_user(request)
    form = await request.form()
    lat = str(form.get("lat", ""))
    lng = str(form.get("lng", ""))
    acc = str(form.get("acc", "0"))
    label = str(form.get("label", ""))
    share = str(form.get("share", ""))
    arrive = str(form.get("arrive", ""))
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        prof = _profile(conn, pid)
        prefs = dict(prof["prefs"])
        if share != "":
            prefs["share_location"] = share in ("1", "true", "True", "on")
        if arrive != "":
            prefs["arrive_alert"] = arrive in ("1", "true", "True", "on")
        if share != "" or arrive != "":
            _save_profile(conn, pid, prefs_json=json.dumps(prefs, ensure_ascii=False))
        if lat and lng:
            try:
                flat, flng = float(lat), float(lng)
                facc = float(acc or 0)
            except Exception:
                return fail("坐标不对")
            if not (-90 <= flat <= 90 and -180 <= flng <= 180):
                return fail("坐标超出范围")
            conn.execute(
                "INSERT INTO locations(pair_id,uid,lat,lng,accuracy,label,updated_at) "
                "VALUES(?,?,?,?,?,?,?) ON CONFLICT(pair_id,uid) DO UPDATE SET "
                "lat=excluded.lat,lng=excluded.lng,accuracy=excluded.accuracy,"
                "label=excluded.label,updated_at=excluded.updated_at",
                (pid, u["uid"], flat, flng, facc, (label or "当前位置")[:60], now()))
    return ok({"prefs": prefs})


@app.get("/api/ui/location/now")
def ui_location_now(request: Request):
    """位置页 10 秒轮询：只看位置，不拉整份 bootstrap。"""
    u = require_user(request)
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        partner_id = partner_of(conn, u["uid"])
        prof = _profile(conn, pid)
        mine = one(conn, "SELECT lat,lng,accuracy,label,updated_at FROM locations "
                         "WHERE pair_id=? AND uid=?", (pid, u["uid"]))
        other = one(conn, "SELECT lat,lng,accuracy,label,updated_at FROM locations "
                          "WHERE pair_id=? AND uid=?", (pid, partner_id)) if partner_id else None
        out = {"mine": None, "partner": None, "distance_km": None,
               "share": prof["prefs"]["share_location"],
               "arrive": prof["prefs"]["arrive_alert"], "server_time": now()}
        if mine and mine["updated_at"]:
            out["mine"] = {"lat": mine["lat"], "lng": mine["lng"], "acc": mine["accuracy"],
                           "label": mine["label"], "at": mine["updated_at"]}
        if other and other["updated_at"] and prof["prefs"]["share_location"]:
            out["partner"] = {"lat": other["lat"], "lng": other["lng"], "acc": other["accuracy"],
                              "label": other["label"], "at": other["updated_at"]}
        if out["mine"] and out["partner"]:
            out["distance_km"] = _distance(out["mine"]["lat"], out["mine"]["lng"],
                                           out["partner"]["lat"], out["partner"]["lng"])
    return ok(out)


# =========================================================================
# 偏好 / 记录
# =========================================================================
@app.post("/api/ui/prefs")
async def ui_prefs(request: Request):
    u = require_user(request)
    form = await request.form()
    try:
        patch = json.loads(str(form.get("prefs", "{}")))
        if not isinstance(patch, dict):
            raise ValueError
    except Exception:
        return fail("参数格式不对")
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        prof = _profile(conn, pid)
        merged = dict(prof["prefs"])
        for k, v in patch.items():
            if k in DEFAULT_PREFS:
                merged[k] = bool(v)
        _save_profile(conn, pid, prefs_json=json.dumps(merged, ensure_ascii=False))
    return ok(merged)


@app.post("/api/ui/record")
async def ui_record(request: Request):
    """记录：一段话 + 最多 9 张图，图和文都落到动态与相册。"""
    u = require_user(request)
    try:
        body = await request.json()
    except Exception:
        return fail("提交格式不对")
    content = str(body.get("content") or "").strip()[:2000]
    media = clean_media(body.get("media"))
    if not content and not media:
        return fail("内容不能为空")
    post_id = os.urandom(8).hex()
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        conn.execute("INSERT INTO posts(id,pair_id,author_uid,content,media_json,created_at) "
                     "VALUES(?,?,?,?,?,?)",
                     (post_id, pid, u["uid"], content,
                      json.dumps(media, ensure_ascii=False), now()))
        if media:
            conn.execute("INSERT INTO album_items(id,pair_id,uploader_uid,note,media_json,"
                         "created_at) VALUES(?,?,?,?,?,?)",
                         (os.urandom(8).hex(), pid, u["uid"], content[:120],
                          json.dumps(media, ensure_ascii=False), now()))
    return ok({"id": post_id})


@app.post("/api/ui/posts")
async def ui_post_add(request: Request):
    return await ui_record(request)



@app.get("/api/ui/notes")
def notes_list(request: Request, limit: int = 300):
    """笔记记录：按时间倒序，一张卡一条。"""
    u = require_user(request)
    limit = max(1, min(500, int(limit or 300)))
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        rs = rows(conn, "SELECT p.id,p.content,p.media_json,p.created_at,p.author_uid,"
                        "COALESCE(us.nickname,us.email,'') who "
                        "FROM posts p LEFT JOIN users us ON us.id=p.author_uid "
                        "WHERE p.pair_id=? AND p.deleted=0 "
                        "ORDER BY p.created_at DESC LIMIT ?", (pid, limit))
    out = []
    for r in rs:
        out.append({
            "id": r["id"],
            "content": r["content"] or "",
            "media": media_urls(r["media_json"]),
            "at": r["created_at"],
            "author": r["who"] or "",
            "mine": r["author_uid"] == u["uid"],
        })
    return ok({"items": out, "count": len(out)})


@app.post("/api/ui/notes/{nid}/delete")
def note_del(request: Request, nid: str):
    u = require_user(request)
    with db() as conn:
        pid = pair_id_of(conn, u["uid"])
        r = one(conn, "SELECT id FROM posts WHERE id=? AND pair_id=? AND deleted=0", (nid, pid))
        if not r:
            return fail("笔记不存在", 404)
        conn.execute("UPDATE posts SET deleted=1 WHERE id=?", (nid,))
    return ok({"deleted": 1})


# =========================================================================
# 配对
# =========================================================================
@app.post("/api/pair/bind")
async def pair_bind(request: Request):
    """旧入口：填对方配对码 → 现在只发起请求，等对方在 App 里点确认。"""
    return await pair_request(request)


@app.post("/api/pair/request")
async def pair_request(request: Request):
    u = require_user(request)
    form = await request.form()
    code = str(form.get("code", "")).strip().upper()
    if not code:
        return fail("请输入配对码")
    with db() as conn:
        if one(conn, "SELECT id FROM pairs WHERE uid_a=? OR uid_b=?", (u["uid"], u["uid"])):
            return fail("你已经绑定过了")
        # 先把过期的码换新，再按当前有效码找人（旧码作废，已发出的请求不受影响）
        rotate_pair_codes(conn)
        target = one(conn, "SELECT id,nickname FROM users WHERE pair_code=?", (code,))
        if not target:
            return fail("配对码无效")
        if target["id"] == u["uid"]:
            return fail("不能和自己配对")
        if one(conn, "SELECT id FROM pairs WHERE uid_a=? OR uid_b=?",
               (target["id"], target["id"])):
            return fail("对方已经和别人配对了")
        # 对方之前已经申请过我 → 直接算双方同意
        back = one(conn, "SELECT id FROM pair_requests WHERE from_uid=? AND to_uid=? "
                         "AND status='pending'", (target["id"], u["uid"]))
        if back:
            conn.execute("UPDATE pair_requests SET status='accepted',decided_at=? WHERE id=?",
                         (now(), back["id"]))
            _bind_pair(conn, u["uid"], target["id"], code)
            return ok({"paired": True, "partner": target["nickname"]})
        conn.execute("DELETE FROM pair_requests WHERE from_uid=? AND to_uid=? AND status='rejected'",
                     (u["uid"], target["id"]))
        conn.execute("INSERT INTO pair_requests(from_uid,to_uid,pair_code,status,created_at) "
                     "VALUES(?,?,?,'pending',?)", (u["uid"], target["id"], code, now()))
    return ok({"paired": False, "pending": True, "partner": target["nickname"]})


@app.post("/api/pair/confirm")
async def pair_confirm(request: Request):
    u = require_user(request)
    form = await request.form()
    rid = str(form.get("id", "")).strip()
    with db() as conn:
        r = one(conn, "SELECT * FROM pair_requests WHERE id=? AND to_uid=? AND status='pending'",
                (rid, u["uid"]))
        if not r:
            return fail("这条请求已经不在了", 404)
        if one(conn, "SELECT id FROM pairs WHERE uid_a=? OR uid_b=?", (u["uid"], u["uid"])):
            return fail("你已经绑定过了")
        conn.execute("UPDATE pair_requests SET status='accepted',decided_at=? WHERE id=?",
                     (now(), rid))
        _bind_pair(conn, r["from_uid"], u["uid"], r["pair_code"])
    return ok()


@app.post("/api/pair/reject")
async def pair_reject(request: Request):
    u = require_user(request)
    form = await request.form()
    rid = str(form.get("id", "")).strip()
    with db() as conn:
        r = one(conn, "SELECT id FROM pair_requests WHERE id=? AND to_uid=? AND status='pending'",
                (rid, u["uid"]))
        if not r:
            return fail("这条请求已经不在了", 404)
        conn.execute("UPDATE pair_requests SET status='rejected',decided_at=? WHERE id=?",
                     (now(), rid))
    return ok()


@app.post("/api/pair/cancel")
async def pair_cancel(request: Request):
    u = require_user(request)
    form = await request.form()
    rid = str(form.get("id", "")).strip()
    with db() as conn:
        conn.execute("UPDATE pair_requests SET status='canceled',decided_at=? "
                     "WHERE id=? AND from_uid=? AND status='pending'", (now(), rid, u["uid"]))
    return ok()


@app.post("/api/pair/unbind")
def pair_unbind(request: Request):
    u = require_user(request)
    with db() as conn:
        conn.execute("DELETE FROM pairs WHERE uid_a=? OR uid_b=?", (u["uid"], u["uid"]))
    return ok()


@app.get("/api/pair/qr")
def pair_qr(request: Request):
    u = require_user(request)
    with db() as conn:
        code = ensure_pair_code(conn, u["uid"])
    try:
        import io
        import segno
        buf = io.BytesIO()
        segno.make(f"eonest://pair?code={code}", error="m").save(
            buf, kind="png", scale=8, border=2, dark="#1C1C1E", light="#FFFFFF")
        buf.seek(0)
        return Response(content=buf.getvalue(), media_type="image/png",
                        headers={"Cache-Control": "no-store"})
    except ImportError:
        return fail("服务器未安装二维码组件", 501)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
