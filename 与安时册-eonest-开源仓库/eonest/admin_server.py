#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""与安时册 · 管理后台（容器二）

独立端口、独立管理员账号表，默认只监听内网，不经过 frp，也不映射公网。

    uvicorn admin_server:app --host 0.0.0.0 --port 8001
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import secrets
import ssl
import time
import urllib.parse
import urllib.request
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import core
import apkgen
from core import (MAP_PRESETS, PAIR_CODE_TTL, all_settings, audit, bind_pair, db,
                  ensure_pair_code, get_admin_session, get_json_setting, hash_password,
                  init_db, now, one, pair_code_left, pair_id_of, partner_of, resolve_map,
                  rows, set_setting, tail_log, test_smtp, unbind_pair, verify_password)

log = core.setup_logging("admin")

BASE_DIR = Path(__file__).resolve().parent
TPL_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="Eonest Admin", docs_url=None, redoc_url=None, openapi_url=None)


@app.on_event("startup")
def _startup() -> None:
    core.init_db(log)
    core.bootstrap_admin(log)
    log.info("管理后台启动，端口 8001（仅内网）")


os.makedirs(STATIC_DIR, exist_ok=True)
app.mount("/admin/static", StaticFiles(directory=str(STATIC_DIR)), name="admin_static")

templates = Jinja2Templates(directory=str(TPL_DIR))
templates.env.filters["ts"] = lambda v: (
    time.strftime("%Y-%m-%d %H:%M", time.localtime(int(v))) if str(v).isdigit() else str(v)
)
templates.env.filters["dt"] = lambda v: (
    time.strftime("%m-%d %H:%M", time.localtime(int(v))) if str(v).isdigit() else str(v)
)


def render(request: Request, name: str, **ctx) -> HTMLResponse:
    ctx.setdefault("ver", core.VERSION)
    ctx.setdefault("build", core.VERSION_CODE)
    return templates.TemplateResponse(request=request, name=name, context=ctx)


def guarded(request: Request):
    sess = get_admin_session(request.cookies.get("eonest_admin"))
    return sess


def need(request: Request):
    sess = guarded(request)
    if not sess:
        return None, RedirectResponse("/admin/login", status_code=303)
    return sess, None


def ip_of(request: Request) -> str:
    xf = request.headers.get("x-forwarded-for")
    return xf.split(",")[0].strip() if xf else (request.client.host if request.client else "")


# =========================================================================
# 登录
# =========================================================================
@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/admin", status_code=303)


@app.get("/admin/login", response_class=HTMLResponse)
def login_page(request: Request):
    if guarded(request):
        return RedirectResponse("/admin", status_code=303)
    return render(request, "login.html", error=None)


@app.post("/admin/login", response_class=HTMLResponse)
async def login_submit(request: Request, username: str = Form(...),
                       password: str = Form(...)):
    username = username.strip()
    with db() as conn:
        a = one(conn, "SELECT * FROM admins WHERE username=?", (username,))
        ok_pw = bool(a) and verify_password(password, a["password_hash"])
        if not ok_pw or a["status"] != "active":
            audit(conn, username, "admin_login_fail", "", ip_of(request))
            log.warning("后台登录失败 user=%s ip=%s", username, ip_of(request))
            return render(request, "login.html", error="账号或密码错误，或账号已停用")
        conn.execute("UPDATE admins SET last_login_at=? WHERE id=?", (now(), a["id"]))
        audit(conn, username, "admin_login", "管理后台登录", ip_of(request))
        token = core.create_admin_session(conn, a["id"], a["username"])
    log.info("后台登录成功 user=%s", username)
    resp = RedirectResponse("/admin", status_code=303)
    resp.set_cookie("eonest_admin", token, httponly=True, samesite="lax",
                    max_age=core.ADMIN_SESSION_AGE)
    return resp


@app.get("/admin/logout")
def logout(request: Request):
    tok = request.cookies.get("eonest_admin")
    core.drop_admin_session(tok)
    resp = RedirectResponse("/admin/login", status_code=303)
    resp.delete_cookie("eonest_admin")
    return resp


# =========================================================================
# 概览（可视化）
# =========================================================================
def _series(conn, table: str, where: str = "", days: int = 14) -> list:
    base = now() - days * 86400
    sql = (f"SELECT date(created_at,'unixepoch','localtime') d, COUNT(*) c FROM {table} "
           f"WHERE created_at >= ? {where} GROUP BY d")
    got = {r["d"]: r["c"] for r in rows(conn, sql, (base,))}
    out = []
    for i in range(days - 1, -1, -1):
        d = time.strftime("%Y-%m-%d", time.localtime(now() - i * 86400))
        out.append({"d": d, "v": got.get(d, 0)})
    return out


@app.get("/admin", response_class=HTMLResponse)
def dashboard(request: Request):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        today0 = int(time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")))
        stats = {
            "users": one(conn, "SELECT COUNT(*) c FROM users")["c"],
            "paired": one(conn, "SELECT COUNT(*) c FROM pairs")["c"],
            "daemon": one(conn, "SELECT COUNT(*) c FROM users WHERE status='banned'")["c"],
            "posts": one(conn, "SELECT COUNT(*) c FROM posts WHERE deleted=0")["c"],
            "photos": one(conn, "SELECT COUNT(*) c FROM album_items WHERE deleted=0")["c"],
            "checks": one(conn, "SELECT COUNT(*) c FROM checks WHERE deleted=0")["c"],
            "anns": one(conn, "SELECT COUNT(*) c FROM anniversaries WHERE deleted=0")["c"],
            "watch": one(conn, "SELECT COUNT(*) c FROM watch_items WHERE deleted=0")["c"],
            "tracks": one(conn, "SELECT COUNT(*) c FROM tracks WHERE deleted=0")["c"],
            "today_users": one(conn, "SELECT COUNT(*) c FROM users WHERE created_at>=?",
                               (today0,))["c"],
            "today_active": one(conn, "SELECT COUNT(DISTINCT actor) c FROM audit_log "
                                      "WHERE action='login' AND created_at>=?", (today0,))["c"],
            "today_posts": one(conn, "SELECT COUNT(*) c FROM posts WHERE created_at>=? "
                                     "AND deleted=0", (today0,))["c"],
            "listen_hours": round((one(conn, "SELECT COALESCE(SUM(seconds),0) s FROM listen_stats")["s"]) / 3600, 1),
        }
        s = all_settings(conn)
        mail_ok = bool(s.get("smtp_host") and s.get("smtp_user") and s.get("smtp_password"))
        series = {
            "users": _series(conn, "users"),
            "posts": _series(conn, "posts", "AND deleted=0"),
            "photos": _series(conn, "album_items", "AND deleted=0"),
        }
        recent_users = rows(conn, "SELECT email,nickname,status,created_at FROM users "
                                  "ORDER BY id DESC LIMIT 8")
        recent_audit = rows(conn, "SELECT actor,action,created_at FROM audit_log "
                                  "ORDER BY id DESC LIMIT 10")
        admins = one(conn, "SELECT COUNT(*) c FROM admins WHERE status='active'")["c"]
        map_cfg = resolve_map(s)
    return render(request, "dashboard.html", sess=sess, stats=stats, series=series,
                  recent_users=recent_users, recent_audit=recent_audit, mail_ok=mail_ok,
                  admins=admins, map_cfg=map_cfg, active="dashboard")


# =========================================================================
# 用户
# =========================================================================
@app.get("/admin/users", response_class=HTMLResponse)
def users_page(request: Request, q: str = "", msg: str = ""):
    """1.3.17 用户按「配对组合」显示：一对他俩合成一行，单人单独一行。"""
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        all_users = {r["id"]: dict(r) for r in rows(conn, "SELECT * FROM users ORDER BY id DESC")}
        # 老账号还没码的补上；同时算出这张码还有多少秒换新
        for uid, u in all_users.items():
            u["pair_code"] = ensure_pair_code(conn, uid)
            u["code_left"] = pair_code_left(conn, uid)
        pmap = {}
        for p in rows(conn, "SELECT uid_a,uid_b FROM pairs"):
            pmap[p["uid_a"]] = p["uid_b"]
            pmap[p["uid_b"]] = p["uid_a"]
        stats = {"photos": {}, "msgs": {}, "notes": {}, "checks": {}, "anns": {}, "last": {}}
        for key, sql in (("photos", "SELECT pair_id,COUNT(*) c FROM album_items WHERE deleted=0 GROUP BY pair_id"),
                         ("notes", "SELECT pair_id,COUNT(*) c FROM posts WHERE deleted=0 GROUP BY pair_id"),
                         ("checks", "SELECT pair_id,COUNT(*) c FROM checks WHERE deleted=0 GROUP BY pair_id"),
                         ("anns", "SELECT pair_id,COUNT(*) c FROM anniversaries WHERE deleted=0 GROUP BY pair_id")):
            for r in rows(conn, sql):
                stats[key][r["pair_id"]] = r["c"]
        for r in rows(conn, "SELECT pair_id,COUNT(*) c,MAX(created_at) m FROM messages GROUP BY pair_id"):
            stats["msgs"][r["pair_id"]] = r["c"]
            stats["last"][r["pair_id"]] = r["m"]

        # 搜出来的用户优先，其余按 id 倒序
        shown = [uid for uid, u in all_users.items()
                 if (not q) or q.lower() in (u["email"] or "").lower()
                 or q in (u["nickname"] or "")]
        shown = shown[:500]

        groups, used = [], set()
        for uid in shown:
            if uid in used:
                continue
            u = all_users[uid]
            mate = pmap.get(uid)
            g = {"members": [u], "kind": "single", "data_uid": uid}
            if mate and mate in all_users:
                other = all_users[mate]
                g["members"] = [u, other]
                g["kind"] = "pair"
                g["data_uid"] = min(uid, mate)
                used.add(mate)
            used.add(uid)
            pid = f"p{min(uid, mate)}" if mate else f"u{uid}"
            g["pid"] = pid
            g["photos"] = stats["photos"].get(pid, 0)
            g["msgs"] = stats["msgs"].get(pid, 0)
            g["notes"] = stats["notes"].get(pid, 0)
            g["checks"] = stats["checks"].get(pid, 0)
            g["anns"] = stats["anns"].get(pid, 0)
            g["last"] = stats["last"].get(pid, 0)
            groups.append(g)
    return render(request, "users.html", sess=sess, groups=groups, q=q, msg=msg,
                  code_ttl=PAIR_CODE_TTL, active="users")


@app.get("/admin/users/{uid}/data", response_class=HTMLResponse)
def user_data(request: Request, uid: int):
    """1.3.17 用户的数据文件：共享相册、留言、笔记、清单、纪念日，可直接下载图片。"""
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        u = one(conn, "SELECT * FROM users WHERE id=?", (uid,))
        if not u:
            return RedirectResponse("/admin/users?msg=没找到这个用户", status_code=303)
        u = dict(u)
        u["pair_code"] = ensure_pair_code(conn, uid)
        mate = partner_of(conn, uid)
        partner = dict(one(conn, "SELECT * FROM users WHERE id=?", (mate,))) if mate else None
        pid = pair_id_of(conn, uid)
        prof = one(conn, "SELECT * FROM pair_profile WHERE pair_id=?", (pid,))
        start_date = (prof["start_date"] if prof else "") or ""
        days = 0
        if start_date:
            try:
                t0 = time.mktime(time.strptime(start_date, "%Y-%m-%d"))
                d0 = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
                days = max(1, int(round((d0 - t0) / 86400)))
            except Exception:
                days = 0
        names = {}
        try:
            names = json.loads((prof["names_json"] if prof else "") or "{}") or {}
        except Exception:
            names = {}

        album = []
        for r in rows(conn, "SELECT id,note,media_json,created_at,uploader_uid FROM album_items "
                            "WHERE pair_id=? AND deleted=0 ORDER BY created_at DESC LIMIT 80", (pid,)):
            try:
                items = json.loads(r["media_json"] or "[]")
            except Exception:
                items = []
            urls = []
            for it in items:
                v = it.get("url") if isinstance(it, dict) else it
                if isinstance(v, str) and v:
                    urls.append(v)
            if urls:
                album.append({"url": urls[0], "all": urls, "count": len(urls),
                              "note": r["note"] or "", "at": r["created_at"],
                              "who": (u["nickname"] or u["email"]) if r["uploader_uid"] == uid
                              else ((partner["nickname"] or partner["email"]) if partner else "TA")})

        msgs = [dict(r) for r in rows(
            conn, "SELECT m.id,m.content,m.created_at,m.from_uid,"
                  "COALESCE(us.nickname,us.email,'') who FROM messages m "
                  "LEFT JOIN users us ON us.id=m.from_uid WHERE m.pair_id=? "
                  "ORDER BY m.id DESC LIMIT 300", (pid,))]
        notes = [dict(r) for r in rows(
            conn, "SELECT p.id,p.content,p.created_at,p.author_uid,"
                  "COALESCE(us.nickname,us.email,'') who FROM posts p "
                  "LEFT JOIN users us ON us.id=p.author_uid WHERE p.pair_id=? AND p.deleted=0 "
                  "ORDER BY p.created_at DESC LIMIT 100", (pid,))]
        today_s = time.strftime("%Y-%m-%d")
        tick_map = {}
        for t in rows(conn, "SELECT check_id,uid FROM check_ticks WHERE day=?", (today_s,)):
            tick_map.setdefault(t["check_id"], set()).add(t["uid"])
        mate_id = partner["id"] if partner else 0
        checks = []
        for r in rows(conn, "SELECT id,title,created_at FROM checks WHERE pair_id=? AND deleted=0 "
                            "ORDER BY created_at", (pid,)):
            c = dict(r)
            hit = tick_map.get(c["id"], set())
            c["mine_done"] = uid in hit
            c["ta_done"] = bool(mate_id and mate_id in hit)
            checks.append(c)
        today_s0 = time.strftime("%Y-%m-%d")
        t_today = time.mktime(time.strptime(today_s0, "%Y-%m-%d"))
        anns = []
        for r in rows(conn, "SELECT id,title,date,plan,created_at FROM anniversaries "
                            "WHERE pair_id=? AND deleted=0 ORDER BY date", (pid,)):
            a = dict(r)
            try:
                a["left"] = int(round((time.mktime(time.strptime(a["date"], "%Y-%m-%d"))
                                       - t_today) / 86400))
            except Exception:
                a["left"] = None
            anns.append(a)
    # 留言按天结算（后台也照 App 的呈现方式分组）
    day_map = {}
    for m in msgs:
        k = time.strftime("%Y-%m-%d", time.localtime(int(m["created_at"] or 0)))
        day_map.setdefault(k, []).append(m)
    msg_days = [{"key": k, "msgs": v} for k, v in sorted(day_map.items(), reverse=True)]
    note_map = {}
    for n in notes:
        k = time.strftime("%Y-%m-%d", time.localtime(int(n["created_at"] or 0)))
        note_map.setdefault(k, []).append(n)
    note_days = [{"key": k, "list": v} for k, v in sorted(note_map.items(), reverse=True)]
    return render(request, "user_data.html", sess=sess, u=u, partner=partner, names=names,
                  start_date=start_date, days=days, album=album, msg_days=msg_days,
                  msg_total=len(msgs), notes=notes, note_days=note_days,
                  checks=checks, anns=anns, pid=pid,
                  active="users")


def _back(msg: str) -> RedirectResponse:
    return RedirectResponse("/admin/users?msg=" + urllib.parse.quote(msg), status_code=303)


@app.post("/admin/users/{uid}/pair")
def user_pair(request: Request, uid: int, code: str = Form("")):
    """管理员代办配对：填对方的 6 位配对码，双方直接绑定。"""
    sess, redir = need(request)
    if redir:
        return redir
    code = (code or "").strip().upper()
    if not code:
        return _back("请输入对方的配对码")
    with db() as conn:
        if one(conn, "SELECT id FROM pairs WHERE uid_a=? OR uid_b=?", (uid, uid)):
            return _back("这个用户已经配对了，先解除再换绑")
        target = one(conn, "SELECT id,nickname,email FROM users WHERE pair_code=?", (code,))
        if not target:
            return _back("配对码不存在，确认一下对方的码")
        if target["id"] == uid:
            return _back("不能和自己配对")
        if one(conn, "SELECT id FROM pairs WHERE uid_a=? OR uid_b=?",
               (target["id"], target["id"])):
            return _back(f"{target['nickname'] or target['email']} 已经和别人配对了")
        bind_pair(conn, int(uid), int(target["id"]), code)
        audit(conn, sess["username"], "user_pair",
              f"{uid}<->{target['id']}({code})", ip_of(request))
    log.info("后台代办配对 uid=%s 对方=%s by %s", uid, code, sess["username"])
    return _back("已配对")


@app.post("/admin/users/{uid}/unpair")
def user_unpair(request: Request, uid: int):
    """解除配对：两人回到单人空间（已合并的历史数据留在原空间，不会丢）。"""
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        if not unbind_pair(conn, int(uid)):
            return _back("这个用户本来就没有配对")
        audit(conn, sess["username"], "user_unpair", str(uid), ip_of(request))
    log.info("后台解除配对 uid=%s by %s", uid, sess["username"])
    return _back("已解除配对")


@app.post("/admin/users/{uid}/status")
def user_status(request: Request, uid: int, status: str = Form(...)):
    sess, redir = need(request)
    if redir:
        return redir
    if status not in ("active", "banned"):
        raise HTTPException(400)
    with db() as conn:
        conn.execute("UPDATE users SET status=? WHERE id=?", (status, uid))
        conn.execute("DELETE FROM sessions WHERE uid=? AND ?='banned'", (uid, status))
        audit(conn, sess["username"], "user_status", f"{uid}->{status}", ip_of(request))
    log.info("用户状态变更 uid=%s -> %s by %s", uid, status, sess["username"])
    return RedirectResponse("/admin/users", status_code=303)


@app.post("/admin/users/{uid}/clear")
def user_clear(request: Request, uid: int):
    """1.3.16 清除用户数据：账号留着，两人的共同数据全清、配对解除。"""
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        u = one(conn, "SELECT id,email,nickname FROM users WHERE id=?", (uid,))
        if not u:
            return RedirectResponse("/admin/users?msg=没找到这个用户", status_code=303)
        p = one(conn, "SELECT id FROM pairs WHERE uid_a=? OR uid_b=?", (uid, uid))
        pid = str(p["id"]) if p else ""
        killed = 0
        if pid:
            post_ids = [r["id"] for r in rows(conn, "SELECT id FROM posts WHERE pair_id=?", (pid,))]
            check_ids = [r["id"] for r in rows(conn, "SELECT id FROM checks WHERE pair_id=?", (pid,))]
            for x in post_ids:
                conn.execute("DELETE FROM post_likes WHERE post_id=?", (x,))
                conn.execute("DELETE FROM post_comments WHERE post_id=?", (x,))
            for x in check_ids:
                conn.execute("DELETE FROM check_ticks WHERE check_id=?", (x,))
            for t in ("diaries", "albums", "album_items", "anniversaries", "checks", "wishes",
                      "posts", "messages", "watch_items", "tracks", "pair_profile",
                      "locations", "listen_stats"):
                cur = conn.execute(f"DELETE FROM {t} WHERE pair_id=?", (pid,))
                killed += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
            conn.execute("DELETE FROM pairs WHERE id=?", (p["id"],))
            conn.execute("UPDATE pair_requests SET status='canceled' "
                         "WHERE status='pending' AND (from_uid=? OR to_uid=?)", (uid, uid))
        conn.execute("DELETE FROM sessions WHERE uid=?", (uid,))   # 强制该用户重新登录
        conn.execute("UPDATE users SET pair_code='' WHERE id=?", (uid,))
        audit(conn, sess["username"], "user_clear", f"{u['email']} rows={killed}", ip_of(request))
    log.info("清除用户数据 uid=%s email=%s 删除行=%s", uid, u["email"], killed)
    return RedirectResponse("/admin/users?msg=已清除该用户的全部数据（账号保留，已解除配对）",
                            status_code=303)


@app.post("/admin/users/{uid}/logout")
def user_logout(request: Request, uid: int):
    """1.3.18 下线：把这个人所有登录会话清掉，手机端下次请求就要重新登录。"""
    sess, redir = need(request)
    if redir:
        return redir
    name = ""
    with db() as conn:
        u = one(conn, "SELECT id,nickname,email FROM users WHERE id=?", (uid,))
        if not u:
            return _back("没找到这个用户")
        name = u["nickname"] or u["email"]
        n = conn.execute("DELETE FROM sessions WHERE uid=?", (uid,)).rowcount
        audit(conn, sess["username"], "user_logout", f"{u['email']} 清掉 {n} 个登录", ip_of(request))
    log.info("下线用户 %s，清掉 %s 个登录", name, n)
    return _back(f"已让 {name} 下线")


@app.post("/admin/users/{uid}/delete")
def user_delete(request: Request, uid: int):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        u = one(conn, "SELECT email FROM users WHERE id=?", (uid,))
        conn.execute("DELETE FROM users WHERE id=?", (uid,))
        conn.execute("DELETE FROM sessions WHERE uid=?", (uid,))
        conn.execute("DELETE FROM pairs WHERE uid_a=? OR uid_b=?", (uid, uid))
        audit(conn, sess["username"], "user_delete", u["email"] if u else str(uid), ip_of(request))
    log.warning("删除用户 uid=%s by %s", uid, sess["username"])
    return RedirectResponse("/admin/users", status_code=303)


# =========================================================================
# 管理员（固定 owner，可增加）
# =========================================================================
@app.get("/admin/admins", response_class=HTMLResponse)
def admins_page(request: Request, msg: str = ""):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        items = rows(conn, "SELECT * FROM admins ORDER BY role='owner' DESC, id")
    return render(request, "admins.html", sess=sess, items=items, msg=msg, active="admins")


@app.post("/admin/admins/new")
def admins_new(request: Request, username: str = Form(...), password: str = Form(...),
               role: str = Form("admin")):
    sess, redir = need(request)
    if redir:
        return redir
    username = username.strip().lower()
    if len(username) < 3 or len(password) < 8:
        return RedirectResponse("/admin/admins?msg=账号至少 3 位、密码至少 8 位", status_code=303)
    if role not in ("admin", "viewer"):
        role = "admin"
    with db() as conn:
        if one(conn, "SELECT id FROM admins WHERE username=?", (username,)):
            return RedirectResponse("/admin/admins?msg=这个账号已存在", status_code=303)
        conn.execute("INSERT INTO admins(username,password_hash,role,status,created_at) "
                     "VALUES(?,?,?,?,?)",
                     (username, hash_password(password), role, "active", now()))
        audit(conn, sess["username"], "admin_add", f"{username}/{role}", ip_of(request))
    log.info("新增管理员 %s (%s) by %s", username, role, sess["username"])
    return RedirectResponse("/admin/admins?msg=已添加", status_code=303)


@app.post("/admin/admins/{aid}/reset")
def admins_reset(request: Request, aid: int, password: str = Form(...)):
    sess, redir = need(request)
    if redir:
        return redir
    if len(password) < 8:
        return RedirectResponse("/admin/admins?msg=密码至少 8 位", status_code=303)
    with db() as conn:
        a = one(conn, "SELECT username FROM admins WHERE id=?", (aid,))
        if not a:
            return RedirectResponse("/admin/admins?msg=账号不存在", status_code=303)
        conn.execute("UPDATE admins SET password_hash=? WHERE id=?", (hash_password(password), aid))
        conn.execute("DELETE FROM admin_sessions WHERE admin_id=?", (aid,))
        audit(conn, sess["username"], "admin_reset", a["username"], ip_of(request))
    log.warning("重置管理员密码 %s by %s", aid, sess["username"])
    return RedirectResponse("/admin/admins?msg=密码已重置", status_code=303)


@app.post("/admin/admins/{aid}/toggle")
def admins_toggle(request: Request, aid: int):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        a = one(conn, "SELECT role,status FROM admins WHERE id=?", (aid,))
        if not a:
            raise HTTPException(404)
        if a["role"] == "owner":
            return RedirectResponse("/admin/admins?msg=固定管理员不能停用", status_code=303)
        new = "banned" if a["status"] == "active" else "active"
        conn.execute("UPDATE admins SET status=? WHERE id=?", (new, aid))
        conn.execute("DELETE FROM admin_sessions WHERE admin_id=?", (aid,))
        audit(conn, sess["username"], "admin_toggle", f"{aid}->{new}", ip_of(request))
    return RedirectResponse("/admin/admins", status_code=303)


@app.post("/admin/admins/{aid}/delete")
def admins_delete(request: Request, aid: int):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        a = one(conn, "SELECT role,username FROM admins WHERE id=?", (aid,))
        if not a:
            raise HTTPException(404)
        if a["role"] == "owner":
            return RedirectResponse("/admin/admins?msg=固定管理员不能删除", status_code=303)
        if aid == sess["id"]:
            return RedirectResponse("/admin/admins?msg=不能删除自己", status_code=303)
        conn.execute("DELETE FROM admins WHERE id=?", (aid,))
        conn.execute("DELETE FROM admin_sessions WHERE admin_id=?", (aid,))
        audit(conn, sess["username"], "admin_delete", a["username"], ip_of(request))
    return RedirectResponse("/admin/admins", status_code=303)


@app.post("/admin/password")
def change_own_password(request: Request, old_password: str = Form(...),
                        new_password: str = Form(...)):
    sess, redir = need(request)
    if redir:
        return redir
    if len(new_password) < 8:
        return RedirectResponse("/admin/admins?msg=新密码至少 8 位", status_code=303)
    with db() as conn:
        a = one(conn, "SELECT * FROM admins WHERE id=?", (sess["id"],))
        if not a or not verify_password(old_password, a["password_hash"]):
            return RedirectResponse("/admin/admins?msg=原密码不对", status_code=303)
        conn.execute("UPDATE admins SET password_hash=? WHERE id=?",
                     (hash_password(new_password), sess["id"]))
        audit(conn, sess["username"], "admin_password", "", ip_of(request))
    log.info("管理员修改自己的密码 %s", sess["username"])
    return RedirectResponse("/admin/admins?msg=密码已更新", status_code=303)


# =========================================================================
# 内容：公告 + 版本
# =========================================================================
@app.get("/admin/content", response_class=HTMLResponse)
def content_page(request: Request, msg: str = ""):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        anns = rows(conn, "SELECT * FROM announcements ORDER BY pinned DESC, id DESC")
        rels = rows(conn, "SELECT * FROM releases ORDER BY version_code DESC")
        formal = [r for r in rels if not int(r["is_test"] or 0)]
        tests = [r for r in rels if int(r["is_test"] or 0)]
    return render(request, "content.html", sess=sess, anns=anns, rels=rels,
                  formal=formal, tests=tests, msg=msg, active="content")


@app.post("/admin/announcements/new")
def ann_new(request: Request, title: str = Form(...), body: str = Form(...),
            pinned: str = Form("0")):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        conn.execute("INSERT INTO announcements(title,body,pinned,published,created_by,"
                     "created_at) VALUES(?,?,?,?,?,?)",
                     (title.strip(), body.strip(), 1 if pinned == "1" else 0, 1,
                      sess["username"], now()))
        audit(conn, sess["username"], "announce_new", title, ip_of(request))
    log.info("发布公告 %s", title)
    return RedirectResponse("/admin/content?msg=公告已发布，App 首页立刻能看到", status_code=303)


@app.post("/admin/announcements/{aid}/delete")
def ann_del(request: Request, aid: int):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        conn.execute("DELETE FROM announcements WHERE id=?", (aid,))
        audit(conn, sess["username"], "announce_delete", str(aid), ip_of(request))
    return RedirectResponse("/admin/content", status_code=303)


@app.post("/admin/releases/new")
def rel_new(request: Request, version: str = Form(...), version_code: int = Form(...),
            notes: str = Form(""), download_url: str = Form(""),
            force_update: str = Form("0"), publish: str = Form("0"),
            is_test: str = Form("0")):
    """默认只做预保存；勾「立即发布」推给用户；勾「测试发布」只推给测试用户。"""
    sess, redir = need(request)
    if redir:
        return redir
    pub = 1 if publish == "1" else 0
    tst = 1 if is_test == "1" else 0
    with db() as conn:
        if pub:
            conn.execute("UPDATE releases SET active=0 WHERE is_test=?", (tst,))
        conn.execute("INSERT INTO releases(version,version_code,notes,download_url,"
                     "force_update,active,published,created_at,is_test) "
                     "VALUES(?,?,?,?,?,?,?,?,?)",
                     (version.strip(), version_code, notes.strip(), download_url.strip(),
                      1 if force_update == "1" else 0, 1 if pub else 0, pub, now(), tst))
        if pub and not tst:
            _prune_releases(conn)
        audit(conn, sess["username"], "release_new",
              f"{version}({version_code}) publish={pub} test={tst}", ip_of(request))
    log.info("记录版本 %s (%s) publish=%s test=%s", version, version_code, pub, tst)
    if pub and tst:
        tip = "测试版已发布，只有测试用户会收到"
    elif pub:
        tip = "版本已发布" if download_url.strip() else "版本已发布，但没填下载地址，App 不会提示更新"
    else:
        tip = "版本已预保存，在列表里点「发布」才会推给用户"
    return RedirectResponse(f"/admin/content?msg={tip}", status_code=303)


@app.post("/admin/releases/{rid}/publish")
def rel_publish(request: Request, rid: int):
    """把预保存的版本正式发布：只有这一条 active，其它全部下线。"""
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        r = one(conn, "SELECT id,version,version_code,download_url,is_test FROM releases WHERE id=?", (rid,))
        if not r:
            return RedirectResponse("/admin/content?msg=没找到这个版本", status_code=303)
        tst = int(r["is_test"] or 0)
        conn.execute("UPDATE releases SET active=0 WHERE is_test=?", (tst,))
        conn.execute("UPDATE releases SET active=1, published=1 WHERE id=?", (rid,))
        pruned = 0 if tst else _prune_releases(conn)
        audit(conn, sess["username"], "release_publish",
              f"{r['version']}({r['version_code']}) test={tst}", ip_of(request))
    log.info("发布版本 %s (%s)", r["version"], r["version_code"])
    if tst:
        tip = f"测试版 v{r['version']} 已发布，只有测试用户会看到" \
            if (r["download_url"] or "").strip() else f"测试版 v{r['version']} 已发布，但没填下载地址"
    else:
        tip = f"已发布 v{r['version']}，App 会开始提示更新" if (r["download_url"] or "").strip() \
            else f"已发布 v{r['version']}，但这条没填下载地址，App 不会真的下载"
    if pruned:
        tip += f"；顺手清掉了 {pruned} 条更早的正式版记录"
    return RedirectResponse(f"/admin/content?msg={tip}", status_code=303)


@app.post("/admin/releases/{rid}/unpublish")
def rel_unpublish(request: Request, rid: int):
    """撤回：变回预保存状态，App 不再提示这个版本。"""
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        conn.execute("UPDATE releases SET active=0, published=0 WHERE id=?", (rid,))
        audit(conn, sess["username"], "release_unpublish", str(rid), ip_of(request))
    return RedirectResponse("/admin/content?msg=已撤回，App 不再提示这个版本", status_code=303)


@app.post("/admin/releases/{rid}/toggle")
def rel_toggle(request: Request, rid: int):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        r = one(conn, "SELECT active FROM releases WHERE id=?", (rid,))
        if r:
            conn.execute("UPDATE releases SET active=? WHERE id=?",
                         (0 if r["active"] else 1, rid))
    return RedirectResponse("/admin/content", status_code=303)


@app.post("/admin/releases/{rid}/delete")
def rel_del(request: Request, rid: int):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        conn.execute("DELETE FROM releases WHERE id=?", (rid,))
    return RedirectResponse("/admin/content", status_code=303)


# =========================================================================
# 用户反馈
# =========================================================================
@app.get("/admin/feedback", response_class=HTMLResponse)
def feedback_page(request: Request, status: str = "", msg: str = ""):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        if status in ("open", "done"):
            items = rows(conn, "SELECT * FROM feedback WHERE status=? ORDER BY id DESC LIMIT 200",
                         (status,))
        else:
            items = rows(conn, "SELECT * FROM feedback ORDER BY id DESC LIMIT 200")
        counts = {"all": one(conn, "SELECT COUNT(*) c FROM feedback")["c"],
                  "open": one(conn, "SELECT COUNT(*) c FROM feedback WHERE status='open'")["c"],
                  "done": one(conn, "SELECT COUNT(*) c FROM feedback WHERE status='done'")["c"]}
        quick = get_json_setting(all_settings(conn), "fb_quick", []) or []
    return render(request, "feedback.html", sess=sess, items=items, counts=counts,
                  quick=quick, cur=status, msg=msg, active="feedback")


@app.post("/admin/feedback/{fid}/status")
def feedback_status(request: Request, fid: int, status: str = Form("open")):
    sess, redir = need(request)
    if redir:
        return redir
    st = "done" if status == "done" else "open"
    with db() as conn:
        conn.execute("UPDATE feedback SET status=? WHERE id=?", (st, fid))
        audit(conn, sess["username"], "feedback_status", f"{fid}={st}", ip_of(request))
    return RedirectResponse("/admin/feedback", status_code=303)


@app.post("/admin/feedback/{fid}/delete")
def feedback_delete(request: Request, fid: int):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        conn.execute("DELETE FROM feedback WHERE id=?", (fid,))
        audit(conn, sess["username"], "feedback_delete", str(fid), ip_of(request))
    return RedirectResponse("/admin/feedback", status_code=303)


# =========================================================================
# 留言记录（已下线，只留兼容跳转）
# =========================================================================
@app.get("/admin/messages", response_class=HTMLResponse)
def messages_page(request: Request, q: str = "", uid: int = 0, day: str = "", msg: str = ""):
    """留言记录已从后台下线（1.3.3 起），旧链接直接回首页。"""
    sess, redir = need(request)
    if redir:
        return redir
    return RedirectResponse("/admin", status_code=303)


# =========================================================================
# 发信
# =========================================================================
def _mail_accounts(conn) -> list:
    return core.mail_accounts_of(all_settings(conn))


def _save_accounts(conn, lst: list) -> None:
    set_setting(conn, "mail_accounts", json.dumps(lst, ensure_ascii=False))
    if lst:
        a = lst[0]
        set_setting(conn, "smtp_host", a["host"])
        set_setting(conn, "smtp_port", str(a["port"]))
        set_setting(conn, "smtp_ssl", "1" if a["ssl"] else "0")
        set_setting(conn, "smtp_user", a["user"])
        set_setting(conn, "smtp_password", a["password"])
        set_setting(conn, "smtp_from_name", a["from_name"])


@app.get("/admin/mail", response_class=HTMLResponse)
def mail_page(request: Request, msg: str = ""):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        s = all_settings(conn)
        accts = core.mail_accounts_of(s)
    verify = s.get("mail_verify", "1") == "1"
    sender = s.get("mail_sender", "")
    return render(request, "mail.html", sess=sess, s=s, msg=msg, fees=[],
                  accounts=accts, verify=verify, sender=sender, active="mail")


@app.post("/admin/mail/add")
def mail_add(request: Request, name: str = Form(""), smtp_host: str = Form(""),
             smtp_port: str = Form("465"), smtp_ssl: str = Form("1"),
             smtp_user: str = Form(""), smtp_password: str = Form(""),
             smtp_from_name: str = Form("与安时册"), role: str = Form("main")):
    sess, redir = need(request)
    if redir:
        return redir
    host, user, pw = smtp_host.strip(), smtp_user.strip(), smtp_password.strip()
    if not (host and user and pw):
        return RedirectResponse("/admin/mail?msg=失败：服务器、账号、密码都要填", status_code=303)
    with db() as conn:
        lst = _mail_accounts(conn)
        if any(a["user"].lower() == user.lower() and a["host"] == host for a in lst):
            return RedirectResponse("/admin/mail?msg=失败：这个邮箱已经在列表里了", status_code=303)
        acc = {"id": user, "name": name.strip() or user, "host": host,
               "port": int(smtp_port or 465), "ssl": smtp_ssl == "1",
               "user": user, "password": pw,
               "from_name": smtp_from_name.strip() or "与安时册",
               "role": "backup" if role == "backup" else "main"}
        if acc["role"] == "backup":
            for x in lst:
                x["role"] = "main"  # 备用只留一个
        lst.append(acc)
        _save_accounts(conn, lst)
        good, m = core.test_account(acc, all_settings(conn).get("app_name", "与安时册"))
        audit(conn, sess["username"], "mail_add", user, ip_of(request))
    log.info("发信邮箱新增 %s 测试=%s", user, good)
    return RedirectResponse(f"/admin/mail?msg={'成功：已添加，' if good else '已添加但连接失败：'}{m}",
                            status_code=303)


@app.post("/admin/mail/del")
def mail_del(request: Request, acc_id: str = Form("")):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        lst = [a for a in _mail_accounts(conn) if a["id"] != acc_id]
        _save_accounts(conn, lst)
        s = all_settings(conn)
        if s.get("mail_sender") == acc_id:
            set_setting(conn, "mail_sender", "")
        audit(conn, sess["username"], "mail_del", acc_id, ip_of(request))
    return RedirectResponse("/admin/mail?msg=已删除该邮箱", status_code=303)


@app.post("/admin/mail/test")
def mail_test(request: Request, acc_id: str = Form("")):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        s = all_settings(conn)
        accts = core.mail_accounts_of(s)
    if not accts:
        return RedirectResponse("/admin/mail?msg=失败：还没有配置发信邮箱", status_code=303)
    target = [a for a in accts if a["id"] == acc_id] or accts[:1]
    good, m = core.test_account(target[0], s.get("app_name", "与安时册"))
    log.info("发信测试 %s -> %s", target[0]["user"], good)
    return RedirectResponse(f"/admin/mail?msg={'成功：' if good else '失败：'}{m}", status_code=303)


@app.post("/admin/mail/verify")
def mail_verify_toggle(request: Request, on: str = Form("1")):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        set_setting(conn, "mail_verify", "1" if on == "1" else "0")
        audit(conn, sess["username"], "mail_verify", on, ip_of(request))
    log.info("邮箱验证开关 -> %s", on)
    return RedirectResponse("/admin/mail?msg=已更新邮箱验证开关（App 重启后生效）", status_code=303)


@app.post("/admin/mail/sender")
def mail_sender_set(request: Request, acc_id: str = Form("")):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        set_setting(conn, "mail_sender", acc_id.strip())
        audit(conn, sess["username"], "mail_sender", acc_id, ip_of(request))
    return RedirectResponse("/admin/mail?msg=已切换发送邮箱", status_code=303)


# =========================================================================
# 系统设置：站点 / 地图 / 音源 / 视频源
# =========================================================================
@app.get("/admin/config", response_class=HTMLResponse)
def config_page(request: Request, msg: str = ""):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        s = all_settings(conn)
    music = get_json_setting(s, "music_sources", [])
    video = get_json_setting(s, "video_sources", [])
    vidx = get_json_setting(s, "video_index", [])
    eps = core.endpoints_of(s)
    texts = "\n".join(str(x) for x in (get_json_setting(s, "unpaired_texts", []) or []))
    return render(request, "config.html", sess=sess, s=s, music=music, video=video,
                  unpaired_texts=texts,
                  presets=MAP_PRESETS, map_cfg=resolve_map(s), msg=msg, endpoint=(eps[0] if eps else ""),
                  endpoints=eps,
                  fallback=(eps[1] if len(eps) > 1 else ""),
                  vidx=len(vidx) if isinstance(vidx, list) else 0,
                  apk_files=_gen_files(), apk_tpl=os.path.basename(_pick_template() or ""),
                  apk_key_ok=all(os.path.exists(x) for x in _apk_key_paths()),
                  apk_pub=_apk_pub_base(),
                  active="config")


# ---------------- App 直连地址：添加 / 测速 / 排序 / 删除 ----------------
_SSL_NOVERIFY = ssl._create_unverified_context()


def _endpoints(conn) -> list:
    return core.endpoints_of(all_settings(conn))


def _save_endpoints(conn, lst: list) -> None:
    if not lst:
        lst = list(core.DEFAULT_ENDPOINTS)
    set_setting(conn, "app_endpoints", json.dumps(lst, ensure_ascii=False))
    # 老字段同步成第一条，避免两套数据打架
    set_setting(conn, "app_endpoint", lst[0])


def _friendly_err(err: str) -> str:
    """把 urllib 的底层报错翻成人话。"""
    e = (err or "").lower()
    if "refused" in e:
        return "端口没开，服务器拒绝连接"
    if "unexpected_eof" in e or "unexpected eof" in e:
        return "TLS 握手被中断，这个地址多半不是 https"
    if "wrong version" in e or "record layer" in e:
        return "这个端口不是 https，像是个 http 端口"
    if "timed out" in e or "timeout" in e:
        return "超时，连不上"
    if "getaddrinfo" in e or "name or service not known" in e:
        return "域名解析失败，检查地址拼写"
    if "certificate" in e:
        return "证书有问题"
    if "502" in e:
        return "线路通了，但源站没连上（502，转发那边后端没起来）"
    if "503" in e or "service unavailable" in e:
        return "源站暂时不可用（503）"
    if " 521" in e or " 522" in e or " 523" in e or " 524" in e:
        return "Cloudflare 连不上源站，检查回源地址和端口"
    if "404" in e:
        return "连上了，但没有 /api/health 这个接口（不是本服务）"
    return (err or "")[:100]


def _probe(url: str) -> dict:
    """后台去请求目标 /api/health，返回是否通、耗时、版本、版本号。

    1.3.15：把"能连上但不是本服务"和"根本连不上"分开讲，
    https 握手被掐断时自动改用 http 再试一次，报错一律翻成人话。
    """
    t0 = time.time()
    url = core.norm_url(url)
    if not url:
        return {"ok": False, "ms": 0, "error": "地址为空"}

    def _ms():
        return int((time.time() - t0) * 1000)

    def _fetch(target):
        req = urllib.request.Request(target + "/api/health",
                                     headers={"User-Agent": "eonest-admin-probe"})
        with urllib.request.urlopen(req, timeout=5, context=_SSL_NOVERIFY) as r:
            return r.read(4096).decode("utf-8", "ignore")

    def _parse(body):
        j = json.loads(body)
        d = j.get("data") if isinstance(j, dict) else None
        if not isinstance(d, dict):
            return None
        return {"ok": True, "ms": _ms(), "version": d.get("version", ""),
                "code": d.get("version_code", 0), "service": d.get("service", "")}

    def _judge(body, extra=None):
        try:
            parsed = _parse(body)
        except Exception:  # noqa: BLE001
            parsed = None
        if parsed:
            if extra:
                parsed.update(extra)
            return parsed
        out = {"ok": False, "ms": _ms(),
               "error": "能连上，但 /api/health 回的不是本服务的数据（地址或端口指错了）"}
        if extra:
            out.update(extra)
        return out

    raw = ""
    tried_http = False
    try:
        body = _fetch(url)
    except Exception as e:  # noqa: BLE001
        raw = str(e) or e.__class__.__name__
    else:
        return _judge(body)

    # https 打不通时，可能是 http 端口，换 http 再试一次
    if url.startswith("https://"):
        tried_http = True
        try:
            body2 = _fetch("http://" + url[len("https://"):])
        except Exception as e2:  # noqa: BLE001
            raw = str(e2) or e2.__class__.__name__
        else:
            return _judge(body2, {"hint": "这个地址是 http 端口，把开头改成 http:// 才稳"})

    low = (raw or "").lower()
    tls_bad = any(k in low for k in ("ssl", "eof", "wrong version", "record layer", "tls"))
    return {"ok": False, "ms": _ms(), "error": _friendly_err(raw),
            "raw": (raw or "")[:120], "tls_bad": tls_bad, "tried_http": tried_http}


@app.post("/admin/config/endpoint/add")
async def endpoint_add(request: Request):
    sess, redir = need(request)
    if redir:
        return redir
    form = await request.form()
    url = str(form.get("url", ""))
    as_main = str(form.get("as_main", "")) in ("1", "on", "true")
    u = core.norm_url(url)
    if not re.match(r"^https?://[^/\s]+", u or ""):
        return RedirectResponse("/admin/config?msg=地址格式不对，需要 http:// 或 https:// 开头",
                                status_code=303)
    with db() as conn:
        lst = _endpoints(conn)
        if u in lst:
            return RedirectResponse("/admin/config?msg=这个地址已经在列表里了", status_code=303)
        if as_main:
            lst.insert(0, u)
        else:
            lst.append(u)
        _save_endpoints(conn, lst)
        audit(conn, sess["username"], "endpoint_add", u, ip_of(request))
    log.info("直连地址新增 %s（%s）by %s", u, "主线" if as_main else "备用", sess["username"])
    return RedirectResponse("/admin/config?msg=已添加" + ("主线" if as_main else "备用") +
                            "地址 " + urllib.parse.quote(u), status_code=303)


@app.post("/admin/config/endpoint/del")
def endpoint_del(request: Request, url: str = Form("")):
    sess, redir = need(request)
    if redir:
        return redir
    u = core.norm_url(url)
    with db() as conn:
        lst = [x for x in _endpoints(conn) if x != u]
        if len(lst) == 0:
            return RedirectResponse("/admin/config?msg=至少要留一个直连地址", status_code=303)
        _save_endpoints(conn, lst)
        audit(conn, sess["username"], "endpoint_del", u, ip_of(request))
    log.info("直连地址删除 %s by %s", u, sess["username"])
    return RedirectResponse("/admin/config?msg=已删除 " + urllib.parse.quote(u), status_code=303)


@app.post("/admin/config/endpoint/main")
def endpoint_main(request: Request, url: str = Form("")):
    """一键把某条提到第一位 = 设为主线。"""
    sess, redir = need(request)
    if redir:
        return redir
    u = core.norm_url(url)
    with db() as conn:
        lst = _endpoints(conn)
        if u in lst:
            if lst[0] != u:
                lst.remove(u)
                lst.insert(0, u)
                _save_endpoints(conn, lst)
                audit(conn, sess["username"], "endpoint_main", u, ip_of(request))
    return RedirectResponse("/admin/config?msg=已设为主线 " + urllib.parse.quote(u), status_code=303)


@app.post("/admin/config/endpoint/up")
def endpoint_up(request: Request, url: str = Form("")):
    sess, redir = need(request)
    if redir:
        return redir
    u = core.norm_url(url)
    with db() as conn:
        lst = _endpoints(conn)
        if u in lst:
            i = lst.index(u)
            if i > 0:
                lst[i - 1], lst[i] = lst[i], lst[i - 1]
                _save_endpoints(conn, lst)
                audit(conn, sess["username"], "endpoint_up", u, ip_of(request))
    return RedirectResponse("/admin/config?msg=顺序已调整", status_code=303)


@app.post("/admin/config/endpoint/test")
def endpoint_test(request: Request, url: str = Form("")):
    sess, redir = need(request)
    if redir:
        return redir
    u = core.norm_url(url)
    if not u:
        return {"ok": False, "ms": 0, "error": "地址为空"}
    r = _probe(u)
    log.info("直连测试 %s -> %s %sms", u, r.get("ok"), r.get("ms"))
    return r


# ---------------- 生成安装包：把主线地址烧进 APK 再重签 ----------------
def _apk_key_paths():
    """签名材料：/data/apk/eonest.jks（口令读环境变量或同目录 keystore.pass）。"""
    import os
    return (os.path.join(core.APK_DIR, "eonest.jks"), "")


def _ks_pass() -> str:
    import os
    v = os.environ.get("EONEST_KS_PASS", "")
    if v:
        return v
    p = os.path.join(core.APK_DIR, "keystore.pass")
    try:
        with open(p, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _pick_template():
    """模板包：优先后台选过的，否则取 dl 下版本号最高的 eonest-r*.apk。"""
    import os, re as _re
    with db() as conn:
        s = all_settings(conn)
    want = (s.get("apk_template") or "").strip()
    if want and os.path.exists(want):
        return want
    # /data/static/dl 与容器内 /app/static/dl 都找一遍，取版本号最高的
    dirs = [os.path.join(core.STATIC_DIR, "dl"), str(BASE_DIR / "static" / "dl")]
    best, best_code = "", -1
    plain = ""
    for dl in dirs:
        if not os.path.isdir(dl):
            continue
        for fn in os.listdir(dl):
            m = _re.match(r"eonest-r(\d+)\.apk$", fn)
            if m and int(m.group(1)) > best_code:
                best, best_code = os.path.join(dl, fn), int(m.group(1))
            elif fn == "eonest.apk" and not plain:
                plain = os.path.join(dl, fn)
    return best or plain


def _slug(u: str) -> str:
    import re as _re
    h = _re.sub(r"^https?://", "", u or "")
    h = h.split("/")[0].split(":")[0]
    return _re.sub(r"[^a-zA-Z0-9.\-]", "-", h) or "server"


def _apk_pub_base() -> str:
    """给下载链接用的公网基址（优先 https 那条）。"""
    with db() as conn:
        s = all_settings(conn)
    eps = core.endpoints_of(s)
    for u in eps:
        if str(u).startswith("https://"):
            return str(u).rstrip("/")
    return (str(eps[0]).rstrip("/") if eps else "")


def _gen_files():
    import os
    out = []
    for fn in sorted(os.listdir(core.APK_OUT), reverse=True) if os.path.isdir(core.APK_OUT) else []:
        if not fn.endswith(".apk"):
            continue
        p = os.path.join(core.APK_OUT, fn)
        st = os.stat(p)
        out.append({"name": fn, "size": st.st_size, "mtime": st.st_mtime})
    return out[:20]


@app.get("/admin/apk")
def apk_page(request: Request, msg: str = ""):
    return RedirectResponse("/admin/config?msg=" + urllib.parse.quote(msg), status_code=303)


@app.post("/admin/apk/gen")
async def apk_gen(request: Request):
    """用当前主线地址生成一个安装包，返回下载地址。"""
    import os, time as _time
    sess, redir = need(request)
    if redir:
        return {"ok": False, "error": "未登录"}
    form = await request.form()
    with db() as conn:
        s = all_settings(conn)
        cm = conn.cursor()
        cm.execute("SELECT value FROM settings WHERE key='apk_gen_log'")
        r0 = cm.fetchone()
    eps = core.endpoints_of(s)
    want = core.norm_url(str(form.get("url", "")))
    main = want or (eps[0] if eps else "")
    if not main:
        return {"ok": False, "error": "还没配服务器连接地址"}
    # 主线在前，其余备用；最多 3 条，避免包内字符串过长
    bases = [main] + [u for u in eps if u != main][:3]

    key, _ = _apk_key_paths()
    if not os.path.exists(key):
        return {"ok": False, "error": "签名 keystore 不在 /data/apk/eonest.jks，无法生成"}
    ksp = _ks_pass()
    if not ksp:
        return {"ok": False, "error": "缺少 keystore 口令（/data/apk/keystore.pass）"}
    tpl = _pick_template()
    if not tpl:
        return {"ok": False, "error": "没有模板包（static/dl 下要有 eonest-r*.apk）"}

    os.makedirs(core.APK_OUT, exist_ok=True)
    fn = "eonest-%s-%s.apk" % (_slug(main), _time.strftime("%m%d%H%M"))
    out = os.path.join(core.APK_OUT, fn)
    try:
        size, _, _ = apkgen.build_apk(tpl, out, bases, key, jks_password=ksp)
    except Exception as ex:                      # 生成失败要把原因原样吐出来
        log.exception("生成安装包失败")
        return {"ok": False, "error": "生成失败：%s" % ex}
    for extra in _gen_files()[10:]:              # 只留最近 10 个，别把盘塞满
        try:
            os.remove(os.path.join(core.APK_OUT, extra["name"]))
        except Exception:
            pass
    with db() as conn:
        audit(conn, sess["username"], "apk_gen", main + " -> " + fn, ip_of(request))
    log.info("生成安装包 %s（主线 %s，%d 字节，模板 %s）", fn, main, size, os.path.basename(tpl))
    return {"ok": True, "file": fn, "size": size, "main": main, "bases": bases,
            "template": os.path.basename(tpl),
            "url": _apk_pub_base() + "/static/dl/gen/" + fn}


@app.post("/admin/apk/del")
def apk_del(request: Request, file: str = Form("")):
    import os
    sess, redir = need(request)
    if redir:
        return redir
    fn = os.path.basename(file or "")
    p = os.path.join(core.APK_OUT, fn)
    if fn.endswith(".apk") and os.path.exists(p):
        try:
            os.remove(p)
        except Exception:
            pass
    return RedirectResponse("/admin/config?msg=已删除 " + urllib.parse.quote(fn), status_code=303)


@app.post("/admin/config/site")
def config_site(request: Request, app_name: str = Form("与安时册"), site_notice: str = Form(""),
                register_open: str = Form("0"), app_endpoint: str = Form(""),
                apk_url: str = Form(""), about_text: str = Form(""),
                unpaired_texts: str = Form("")):
    sess, redir = need(request)
    if redir:
        return redir
    app_endpoint = app_endpoint.strip()
    apk_url = apk_url.strip()
    if app_endpoint and not app_endpoint.startswith(("http://", "https://")):
        app_endpoint = "https://" + app_endpoint.lstrip("/")
    with db() as conn:
        set_setting(conn, "app_name", app_name.strip() or "与安时册")
        set_setting(conn, "site_notice", site_notice.strip())
        set_setting(conn, "register_open", "1" if register_open == "1" else "0")
        set_setting(conn, "apk_url", apk_url)
        set_setting(conn, "about_text", about_text.strip())
        # 未配对时首页倒计时位置的文案：一行一条，空行忽略
        lines = [x.strip() for x in (unpaired_texts or "").splitlines() if x.strip()]
        if lines:
            set_setting(conn, "unpaired_texts", json.dumps(lines[:12], ensure_ascii=False))
        if app_endpoint:  # 老表单还能用：填了就当主地址插到最前
            lst = [x for x in core.endpoints_of(all_settings(conn)) if x != app_endpoint]
            lst.insert(0, app_endpoint)
            _save_endpoints(conn, lst)
        audit(conn, sess["username"], "config_site", app_name, ip_of(request))
    log.info("站点配置更新 endpoint=%s apk_url=%s", app_endpoint or "(默认)", apk_url or "(空)")
    return RedirectResponse("/admin/config?msg=站点设置已保存", status_code=303)


@app.post("/admin/config/map")
def config_map(request: Request, map_provider: str = Form("amap"), map_key: str = Form(""),
               map_tile: str = Form(""), map_zoom: str = Form("15")):
    sess, redir = need(request)
    if redir:
        return redir
    if map_provider not in MAP_PRESETS:
        map_provider = "amap"
    with db() as conn:
        set_setting(conn, "map_provider", map_provider)
        set_setting(conn, "map_key", map_key.strip())
        set_setting(conn, "map_tile", map_tile.strip())
        set_setting(conn, "map_zoom", str(max(3, min(19, int(map_zoom or 15)))))
        audit(conn, sess["username"], "config_map", map_provider, ip_of(request))
    log.info("地图配置更新 provider=%s by %s", map_provider, sess["username"])
    return RedirectResponse("/admin/config?msg=地图配置已保存", status_code=303)


@app.post("/admin/config/sources/add")
def source_add(request: Request, kind: str = Form(...), name: str = Form(...),
               url: str = Form(...), stype: str = Form("dir")):
    sess, redir = need(request)
    if redir:
        return redir
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        return RedirectResponse("/admin/config?msg=地址要以 http:// 或 https:// 开头",
                                status_code=303)
    if kind == "music":
        key, allow = "music_sources", ("dir", "m3u", "js")
        if stype not in allow:
            stype = "dir"
    else:
        kind = "video"
        key, allow = "video_sources", ("embed", "m3u", "js")
        if stype not in allow:
            stype = "embed"
    with db() as conn:
        s = all_settings(conn)
        items = get_json_setting(s, key, [])
        items.append({"id": secrets.token_hex(4), "name": name.strip()[:60],
                      "url": url, "type": stype,
                      "enabled": True, "created_at": now()})
        set_setting(conn, key, json.dumps(items, ensure_ascii=False))
        audit(conn, sess["username"], f"source_add_{kind}", f"{name} {url}", ip_of(request))
    log.info("新增%s源 %s %s (%s)", "音" if kind == "music" else "视频", name, url, stype)
    return RedirectResponse("/admin/config?msg=已添加", status_code=303)


@app.post("/admin/config/sources/upload")
async def source_upload(request: Request, kind: str = Form(...), name: str = Form(...),
                        stype: str = Form("js"), file: UploadFile = File(...)):
    """直接上传 .js / .m3u 文件：内容存进设置里，不再依赖外部 URL。"""
    sess, redir = need(request)
    if redir:
        return redir
    raw = await file.read()
    if not raw or len(raw) > 4_000_000:
        return RedirectResponse("/admin/config?msg=文件为空或超过 4MB", status_code=303)
    text = ""
    for enc in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except Exception:
            continue
    if not text.strip():
        return RedirectResponse("/admin/config?msg=看不懂这个文件的内容", status_code=303)
    if kind == "music":
        key, allow = "music_sources", ("js", "m3u")
    else:
        kind = "video"
        key, allow = "video_sources", ("js", "m3u")
    if stype not in allow:
        stype = allow[0]
    with db() as conn:
        s = all_settings(conn)
        items = get_json_setting(s, key, [])
        items.append({"id": secrets.token_hex(4), "name": (name.strip() or file.filename)[:60],
                      "url": "", "type": stype, "inline": text[:2_000_000],
                      "enabled": True, "created_at": now()})
        set_setting(conn, key, json.dumps(items, ensure_ascii=False))
        audit(conn, sess["username"], f"source_upload_{kind}",
              f"{name} {file.filename} {len(text)}", ip_of(request))
    log.info("上传%s源文件 %s (%s, %s 字符)", "音" if kind == "music" else "视频",
             name, file.filename, len(text))
    return RedirectResponse("/admin/config?msg=文件已上传，点右侧「导入片名 / 导入曲目」就能用",
                            status_code=303)


def _fetch(url: str, limit: int = 4_000_000) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Eonest/1.3"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read(limit).decode("utf-8", "ignore")


def _parse_video_list(text: str, base: str) -> list:
    """把 m3u / js / json / HTML 目录解析成 [(片名, 地址)]。"""
    out, seen = [], set()

    def add(title: str, link: str) -> None:
        link = (link or "").strip()
        if not link:
            return
        if not link.startswith(("http://", "https://")):
            link = base.rstrip("/") + "/" + link.lstrip("/")
        if link in seen:
            return
        seen.add(link)
        out.append(((title or link.rsplit("/", 1)[-1])[:160], link))

    # m3u：#EXTINF:-1 tvg-name="x",片名
    if "#EXTINF" in text or "#EXTM3U" in text:
        title = ""
        for line in text.splitlines():
            line = line.strip()
            if line.upper().startswith("#EXTINF"):
                meta = line.split(",", 1)[-1].strip() if "," in line else ""
                if not meta:
                    m = re.search(r'tvg-name="([^"]+)"', line)
                    meta = m.group(1) if m else ""
                title = meta
            elif line and not line.startswith("#"):
                add(title, line)
                title = ""
    # {title:'x', url:'y'} / {"name":"x","url":"y"}（键可带引号）
    KEY = r"['\"]?(?:title|name)['\"]?"
    URLK = r"['\"]?url['\"]?"
    for a, b in re.findall(r"\{[^{}]*?" + KEY + r"\s*:\s*['\"]([^'\"]+)['\"][^{}]*?" +
                           URLK + r"\s*:\s*['\"]([^'\"]+)['\"]", text, re.S):
        add(a, b)
    for a, b in re.findall(r"\{[^{}]*?" + URLK + r"\s*:\s*['\"]([^'\"]+)['\"][^{}]*?" +
                           KEY + r"\s*:\s*['\"]([^'\"]+)['\"]", text, re.S):
        add(b, a)
    # HTML 目录里的视频文件
    for href, label in re.findall(r'<a[^>]+href="([^"]+\.(?:mp4|m3u8|webm|mov|mkv))"[^>]*>([^<]*)</a>',
                                  text, re.I):
        add(label.strip(), href)
    if not out:
        for m in re.finditer(r'https?://[^\s\'"<>]+?\.(?:mp4|m3u8|webm|mov|mkv)(?:\?[^\s\'"<>]*)?',
                             text, re.I):
            add("", m.group(0))
    return out


@app.post("/admin/config/video/import")
def video_import(request: Request, sid: str = Form(...)):
    """后台把一个视频源里的片名抓进索引，App 里就能按片名搜。"""
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        s = all_settings(conn)
        src = next((x for x in get_json_setting(s, "video_sources", [])
                    if str(x.get("id")) == sid), None)
        if not src:
            return RedirectResponse("/admin/config?msg=视频源不存在", status_code=303)
        index = get_json_setting(s, "video_index", [])
        if not isinstance(index, list):
            index = []
        if (src.get("type") or "embed") == "embed":
            items = [(src.get("name") or "视频源", src.get("url") or "")]
        else:
            try:
                text = src.get("inline") or _fetch(src["url"])
                items = _parse_video_list(text, src.get("url") or "")
            except Exception as e:
                log.warning("视频源抓取失败 %s: %s", src.get("url"), e)
                return RedirectResponse(f"/admin/config?msg=抓取失败：{e}", status_code=303)
        have = {str(x.get("url")) for x in index if isinstance(x, dict)}
        added = 0
        for title, link in items:
            if link in have:
                continue
            have.add(link)
            index.append({"title": title, "url": link, "source": src.get("name") or "",
                          "added_at": now()})
            added += 1
        set_setting(conn, "video_index", json.dumps(index[-3000:], ensure_ascii=False))
        audit(conn, sess["username"], "video_import", f"{src.get('name')} +{added}",
              ip_of(request))
    log.info("视频源导入 %s 新增 %s 条", src.get("name"), added)
    return RedirectResponse(f"/admin/config?msg=已导入 {added} 个片子，App 里可以按片名搜",
                            status_code=303)


@app.post("/admin/config/video/clear")
def video_clear(request: Request):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        set_setting(conn, "video_index", "[]")
        audit(conn, sess["username"], "video_clear", "", ip_of(request))
    return RedirectResponse("/admin/config?msg=片名索引已清空", status_code=303)


@app.post("/admin/config/sources/{kind}/{sid}/delete")
def source_del(request: Request, kind: str, sid: str):
    sess, redir = need(request)
    if redir:
        return redir
    key = "music_sources" if kind == "music" else "video_sources"
    with db() as conn:
        s = all_settings(conn)
        items = [x for x in get_json_setting(s, key, []) if str(x.get("id")) != sid]
        set_setting(conn, key, json.dumps(items, ensure_ascii=False))
        audit(conn, sess["username"], f"source_del_{kind}", sid, ip_of(request))
    return RedirectResponse("/admin/config", status_code=303)


@app.post("/admin/config/sources/{kind}/{sid}/toggle")
def source_toggle(request: Request, kind: str, sid: str):
    sess, redir = need(request)
    if redir:
        return redir
    key = "music_sources" if kind == "music" else "video_sources"
    with db() as conn:
        s = all_settings(conn)
        items = get_json_setting(s, key, [])
        for x in items:
            if str(x.get("id")) == sid:
                x["enabled"] = not x.get("enabled", True)
        set_setting(conn, key, json.dumps(items, ensure_ascii=False))
    return RedirectResponse("/admin/config", status_code=303)


# =========================================================================
# 日志
# =========================================================================
@app.get("/admin/logs", response_class=HTMLResponse)
def logs_page(request: Request, which: str = "api", level: str = "", q: str = "",
              lines: int = 300):
    sess, redir = need(request)
    if redir:
        return redir
    which = "admin" if which == "admin" else "api"
    path = os.path.join(core.LOG_DIR, f"{which}.log")
    content = tail_log(path, limit=max(50, min(lines, 1000)), level=level, q=q)
    files = []
    if os.path.isdir(core.LOG_DIR):
        files = sorted(os.listdir(core.LOG_DIR))[-8:]
    with db() as conn:
        audits = rows(conn, "SELECT * FROM audit_log ORDER BY id DESC LIMIT 60")
    return render(request, "logs.html", sess=sess, which=which, level=level, q=q,
                  lines=content, files=files, audits=audits, active="logs")


@app.get("/admin/logs/download")
def logs_download(request: Request, which: str = "api"):
    sess, redir = need(request)
    if redir:
        return redir
    which = "admin" if which == "admin" else "api"
    path = os.path.join(core.LOG_DIR, f"{which}.log")
    if not os.path.isfile(path):
        raise HTTPException(404)
    log.info("下载日志 %s by %s", which, sess["username"])
    with open(path, "rb") as f:
        data = f.read()
    return Response(data, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{which}.log"'})


@app.get("/admin/export/users.csv")
def export_users(request: Request):
    sess, redir = need(request)
    if redir:
        return redir
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "email", "nickname", "status", "created_at", "last_login_at"])
    with db() as conn:
        for r in rows(conn, "SELECT * FROM users ORDER BY id"):
            w.writerow([r["id"], r["email"], r["nickname"], r["status"],
                        r["created_at"], r["last_login_at"]])
    log.info("导出用户表 by %s", sess["username"])
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="users.csv"'})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8001")))

# =========================================================================
# 版本 / 反馈 / 测试用户（1.3.21 新增）
# =========================================================================
def _prune_releases(conn, keep_old: int = 2) -> int:
    """正式版只留「最新 1 条 + keep_old 条历史」，更早的自动清掉；测试版不参与。"""
    pubs = rows(conn, "SELECT id FROM releases WHERE published=1 AND is_test=0 "
                      "ORDER BY version_code DESC")
    drop = [r["id"] for r in pubs[1 + max(0, keep_old):]]
    for rid in drop:
        conn.execute("DELETE FROM releases WHERE id=?", (rid,))
    return len(drop)


@app.post("/admin/releases/{rid}/edit")
def rel_edit(request: Request, rid: int, version: str = Form(...), version_code: int = Form(...),
             notes: str = Form(""), download_url: str = Form(""),
             force_update: str = Form("0"), is_test: str = Form("0")):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        if not one(conn, "SELECT id FROM releases WHERE id=?", (rid,)):
            return RedirectResponse("/admin/content?msg=没找到这个版本", status_code=303)
        conn.execute("UPDATE releases SET version=?,version_code=?,notes=?,download_url=?,"
                     "force_update=?,is_test=? WHERE id=?",
                     (version.strip(), version_code, notes.strip(), download_url.strip(),
                      1 if force_update == "1" else 0, 1 if is_test == "1" else 0, rid))
        audit(conn, sess["username"], "release_edit",
              f"{rid}:{version}({version_code})", ip_of(request))
    return RedirectResponse(f"/admin/content?msg=已更新 v{version.strip()}", status_code=303)


@app.post("/admin/releases/bulk")
async def rel_bulk(request: Request, action: str = Form("delete")):
    """批量删除版本记录。"""
    sess, redir = need(request)
    if redir:
        return redir
    form = await request.form()
    ids = [int(x) for x in form.getlist("rid") if str(x).isdigit()]
    if not ids:
        return RedirectResponse("/admin/content?msg=没选中任何版本", status_code=303)
    done = 0
    with db() as conn:
        for rid in ids:
            conn.execute("DELETE FROM releases WHERE id=?", (rid,))
            done += 1
        audit(conn, sess["username"], "release_bulk_delete", ",".join(map(str, ids)), ip_of(request))
    return RedirectResponse(f"/admin/content?msg=已删除 {done} 条版本记录", status_code=303)


@app.post("/admin/releases/prune")
def rel_prune(request: Request):
    """手动整理：只留最新正式版 + 2 条历史。"""
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        n = _prune_releases(conn)
    return RedirectResponse(f"/admin/content?msg=已清理 {n} 条旧版本记录", status_code=303)


@app.post("/admin/feedback/{fid}/reply")
def feedback_reply(request: Request, fid: int, reply: str = Form("")):
    """回复用户反馈：写进 feedback.reply，App 里能直接看到。"""
    sess, redir = need(request)
    if redir:
        return redir
    text = (reply or "").strip()[:2000]
    with db() as conn:
        f = one(conn, "SELECT id,uid,nickname,email FROM feedback WHERE id=?", (fid,))
        if not f:
            return RedirectResponse("/admin/feedback?msg=没找到这条反馈", status_code=303)
        conn.execute("UPDATE feedback SET reply=?, replied_at=?, status='done' WHERE id=?",
                     (text, now(), fid))
        audit(conn, sess["username"], "feedback_reply", f"{fid}", ip_of(request))
    if text:
        return RedirectResponse("/admin/feedback?msg=回复已保存，用户那边能看到", status_code=303)
    return RedirectResponse("/admin/feedback?msg=已清空回复内容", status_code=303)


@app.post("/admin/feedback/quick/add")
def feedback_quick_add(request: Request, text: str = Form(...)):
    sess, redir = need(request)
    if redir:
        return redir
    t = (text or "").strip()[:120]
    if t:
        with db() as conn:
            s = all_settings(conn)
            qs = get_json_setting(s, "fb_quick", []) or []
            if t not in qs:
                qs.append(t)
            set_setting(conn, "fb_quick", json.dumps(qs, ensure_ascii=False))
    return RedirectResponse("/admin/feedback?msg=快捷回复已添加", status_code=303)


@app.post("/admin/feedback/quick/del")
def feedback_quick_del(request: Request, text: str = Form(...)):
    sess, redir = need(request)
    if redir:
        return redir
    with db() as conn:
        s = all_settings(conn)
        qs = [x for x in (get_json_setting(s, "fb_quick", []) or []) if x != text.strip()]
        set_setting(conn, "fb_quick", json.dumps(qs, ensure_ascii=False))
    return RedirectResponse("/admin/feedback?msg=已删除这条快捷回复", status_code=303)


@app.post("/admin/users/{uid}/tester")
def user_tester(request: Request, uid: int, is_tester: str = Form("0")):
    """把某个用户设为测试用户：只有他们能收到测试版本。"""
    sess, redir = need(request)
    if redir:
        return redir
    v = 1 if is_tester == "1" else 0
    with db() as conn:
        conn.execute("UPDATE users SET is_tester=? WHERE id=?", (v, uid))
        audit(conn, sess["username"], "user_tester", f"{uid}={v}", ip_of(request))
    return RedirectResponse("/admin/users?msg=" + urllib.parse.quote(
        "已设为测试用户" if v else "已取消测试用户"), status_code=303)
