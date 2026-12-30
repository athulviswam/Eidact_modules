"""The web app: an API over the semantic layer and the approval workflow,
plus the screens in web/.

Local:       python -m uvicorn eidact.api:app --port 8000
Container:   see docker-compose.yml

Whose data a request sees comes only from the signed-in person's session:
their tenant, their role and (for store managers) their store.
"""
import csv
import io
from contextlib import asynccontextmanager
from datetime import date, datetime

from fastapi import Depends, FastAPI, File, HTTPException, Request as HttpRequest, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, jobs, screens, semantic, tenants, workflow
from .db import NoData, analytics, analytics_path, inbox, load_yaml, rows
from .pg import close, migrate, one, q, tx
from .settings import API_DOCS, IS_PROD, MAX_UPLOAD_MB, ROOT, SECURE_COOKIES, SEED_DEMO, SHOW_DEMO_LOGINS

@asynccontextmanager
async def lifespan(_app):
    migrate()
    if SEED_DEMO:
        tenants.ensure_demo()
    yield
    close()


app = FastAPI(title="Eidact", lifespan=lifespan, docs_url="/api/docs" if API_DOCS else None, redoc_url=None, openapi_url="/api/openapi.json" if API_DOCS else None)
app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")
app.include_router(screens.router)
from . import compassapi, crewapi  # noqa: E402
app.include_router(crewapi.router)
app.include_router(compassapi.router)


@app.middleware("http")
async def security_headers(request, call_next):
    resp = await call_next(request)
    h = resp.headers
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    h["Referrer-Policy"] = "same-origin"
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    h["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                                    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    if IS_PROD:
        h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.url.path.startswith("/api/"):
        h["Cache-Control"] = "no-store"
    elif request.url.path in ("/", "/crew", "/compass") or request.url.path.startswith("/static/"):
        h["Cache-Control"] = "no-cache"          # the browser checks for a newer copy, so updates show at once
    return resp


@app.exception_handler(NoData)
def no_data(_, exc):
    return JSONResponse({"detail": str(exc), "no_data": True}, status_code=409)


# --- helpers -----------------------------------------------------------------
def client_ip(req: HttpRequest) -> str | None:
    # Behind Cloudflare Tunnel the real address arrives in CF-Connecting-IP.
    return req.headers.get("cf-connecting-ip") or (req.client.host if req.client else None)


def user_any(req: HttpRequest) -> auth.User:
    u = auth.user_for_token(req.cookies.get(auth.SESSION_COOKIE))
    if not u:
        raise HTTPException(401, "Please sign in")
    return u


def current_user(u: auth.User = Depends(user_any)) -> auth.User:
    if u.must_change_password:
        raise HTTPException(403, "Choose your own password first")
    return u


def need(user: auth.User, perm: str):
    if not user.has(perm):
        raise HTTPException(403, "Your role can't see this")


def ddb(user: auth.User = Depends(current_user)):
    cur = analytics(user.tenant_slug)
    try:
        yield cur
    finally:
        cur.close()


def clean(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, float) and v != v:
        return None
    return v


def tidy(rs):
    return [{k: clean(v) for k, v in r.items()} for r in rs]


def settings_for(user) -> dict:
    with tx() as c:
        return workflow.tenant_settings(c, user.tenant_id)


def current_as_of(c, tenant_id):
    r = one(c, "SELECT max(as_of) AS d FROM play WHERE tenant_id = %s", [tenant_id])
    return r["d"] if r else None


# --- pages -------------------------------------------------------------------
@app.get("/")
@app.get("/crew")
@app.get("/compass")
def index():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/healthz")
def healthz():
    with tx() as c:
        c.execute("SELECT 1")
    return {"ok": True}


@app.get("/api/config")
def config():
    demo = []
    if SHOW_DEMO_LOGINS and SEED_DEMO:
        demo = [dict(email=e, name=n, role=r) for e, n, r, _ in tenants.DEMO_USERS if e.split("@")[0] in ("rhea", "vikram", "pooja", "meera", "admin")]
    return {"demo_logins": demo, "demo_password": tenants.DEMO_PASSWORD if demo else None, "production": IS_PROD}


# --- sign in -----------------------------------------------------------------
class Login(BaseModel):
    email: str = ""
    username: str = ""
    password: str


@app.post("/api/login")
def login(body: Login, req: HttpRequest, response: Response):
    try:
        token = auth.sign_in(body.email or body.username, body.password, client_ip(req))
    except auth.TooManyAttempts as e:
        raise HTTPException(429, str(e))
    if not token:
        raise HTTPException(401, "That email and password don't match")
    response.set_cookie(auth.SESSION_COOKIE, token, httponly=True, samesite="lax", secure=SECURE_COOKIES,
                        max_age=60 * 60 * 24 * 7, path="/")
    return auth.user_for_token(token).public()


@app.post("/api/logout")
def logout(req: HttpRequest, response: Response):
    auth.sign_out(req.cookies.get(auth.SESSION_COOKIE))
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return {"ok": True}


class NewPassword(BaseModel):
    current: str
    new: str


@app.post("/api/password")
def change_password(body: NewPassword, req: HttpRequest, user: auth.User = Depends(user_any)):
    with tx() as c:
        stored = one(c, "SELECT password_hash FROM app_user WHERE id = %s", [user.id])["password_hash"]
    if not auth.check_password(body.current, stored):
        raise HTTPException(400, "Your current password isn't right")
    problem = auth.password_problem(body.new)
    if problem:
        raise HTTPException(400, problem)
    if body.new == body.current:
        raise HTTPException(400, "Choose a password different from the temporary one")
    auth.set_password(user.id, body.new, keep_session=req.cookies.get(auth.SESSION_COOKIE))
    with tx() as c:
        workflow.audit(c, user, "password_changed", ip=client_ip(req))
    return {"ok": True}


@app.get("/api/me")
def me(user: auth.User = Depends(user_any)):
    info = user.public()
    with tx() as c:
        d = current_as_of(c, user.tenant_id)
        job = one(c, "SELECT status FROM job WHERE tenant_id = %s ORDER BY id DESC LIMIT 1", [user.tenant_id])
        built = one(c, "SELECT finished_at FROM job WHERE tenant_id = %s AND status = 'done' ORDER BY id DESC LIMIT 1", [user.tenant_id])
    info["built_at"] = clean(built["finished_at"]) if built else None
    info["as_of"] = clean(d)
    info["has_data"] = analytics_path(user.tenant_slug).exists() and d is not None
    info["building"] = bool(job and job["status"] in ("queued", "running"))
    if user.store and info["has_data"]:
        cur = analytics(user.tenant_slug)
        r = cur.execute("SELECT store_name FROM core.store WHERE store_code = ?", [user.store]).fetchone()
        cur.close()
        info["store_name"] = r[0] if r else user.store
    return info


# --- headline numbers, all through the semantic layer -------------------------
def one_metric(con, metric, scope, **kw):
    r = semantic.query(con, semantic.Request(metrics=[metric], **kw), scope)
    return {"value": clean(r["rows"][0][metric]) if r["rows"] else None, "label": r["metrics"][metric]["label"],
            "format": r["metrics"][metric]["format"], "sql": r["sql"], "as_of": r["as_of"]}


@app.get("/api/summary")
def summary(user: auth.User = Depends(current_user), con=Depends(ddb)):
    s = user.scope()
    out = {k: one_metric(con, k, s) for k in ("sales_at_risk", "excess_stock_value", "stock_value", "lines_running_out")}
    out["shelves_stocked"] = one_metric(con, "shelves_stocked", s, last_days=7)
    out["net_sales_7d"] = one_metric(con, "net_sales", s, last_days=7)
    with tx() as c:
        d = current_as_of(c, user.tenant_id)
        out["plays"] = tidy(q(c, """SELECT status, kind, count(*) AS n, sum(value) AS value FROM play
                                    WHERE tenant_id = %s AND as_of = %s GROUP BY status, kind""", [user.tenant_id, d]))
    return out


# --- plays ---------------------------------------------------------------------
def play_view(user, p, cfg):
    out = {k: clean(v) for k, v in p.items() if k not in ("tenant_id", "play_key")}
    out["actions"] = workflow.allowed_actions(user, p, cfg)
    return out


def no_store_managers(user):
    if user.role == "store_manager":
        raise HTTPException(403, "Store managers see their store's tasks instead")


@app.get("/api/plays")
def plays(view: str = "today", user: auth.User = Depends(current_user)):
    no_store_managers(user)
    need(user, "view_network")
    cfg = settings_for(user)
    with tx() as c:
        d = current_as_of(c, user.tenant_id)
        where = {"today": "as_of = %(d)s AND kind <> 'routine'",
                 "routine": "as_of = %(d)s AND kind = 'routine'",
                 "approvals": "status = 'escalated'",
                 "all": "(as_of = %(d)s OR (status IN ('approved', 'rejected', 'answered') AND decided_at > now() - interval '14 days'))"
                 }.get(view, "as_of = %(d)s")
        ps = q(c, f"SELECT * FROM play WHERE tenant_id = %(t)s AND {where} ORDER BY as_of DESC, rank",
               {"t": user.tenant_id, "d": d})
    summ = workflow.line_summary(user.tenant_id, [p["play_id"] for p in ps], d)
    return [play_view(user, p, cfg) | {"summary": summ.get(p["play_id"])} for p in ps]


@app.get("/api/plays/{play_id}")
def play_detail(play_id: str, user: auth.User = Depends(current_user)):
    no_store_managers(user)
    need(user, "view_network")
    cfg = settings_for(user)
    with tx() as c:
        try:
            p = workflow.get_play(c, user.tenant_id, play_id)
        except KeyError:
            raise HTTPException(404, "No such play")
        lines = q(c, "SELECT * FROM play_line WHERE tenant_id = %s AND play_id = %s ORDER BY line_no", [user.tenant_id, play_id])
        history = q(c, """SELECT logged_at, user_name, role, action, detail FROM audit_log
                          WHERE tenant_id = %s AND play_id = %s ORDER BY logged_at""", [user.tenant_id, play_id])
    out = play_view(user, p, cfg)
    out["lines"] = tidy([{k: v for k, v in ln.items() if k != "tenant_id"} for ln in lines])
    out["history"] = tidy(history)
    return out


class Act(BaseModel):
    text: str = ""
    exclude: list[int] = []


@app.post("/api/plays/{play_id}/{action}")
def play_action(play_id: str, action: str, body: Act, req: HttpRequest, user: auth.User = Depends(current_user)):
    if action not in ("approve", "reject", "escalate", "answer"):
        raise HTTPException(404, "Unknown action")
    try:
        p = workflow.act(user, play_id, action, body.text, client_ip(req), body.exclude)
    except KeyError:
        raise HTTPException(404, "No such play")
    except workflow.NotAllowed as e:
        raise HTTPException(403, str(e))
    return play_view(user, p, settings_for(user))


# --- store tasks --------------------------------------------------------------
@app.get("/api/tasks")
def tasks(user: auth.User = Depends(current_user)):
    with tx() as c:
        if user.role == "store_manager":
            return tidy(q(c, """SELECT * FROM task WHERE tenant_id = %s AND store_code = %s AND status <> 'expired'
                                ORDER BY status DESC, created_at DESC LIMIT 200""", [user.tenant_id, user.store]))
        need(user, "view_network")
        return tidy(q(c, """SELECT * FROM task WHERE tenant_id = %s AND status <> 'expired'
                            ORDER BY status DESC, created_at DESC LIMIT 500""", [user.tenant_id]))


class Answer(BaseModel):
    answer: str


@app.post("/api/tasks/{task_id}")
def task_done(task_id: str, body: Answer, req: HttpRequest, user: auth.User = Depends(current_user)):
    try:
        return {k: clean(v) for k, v in workflow.complete_task(user, task_id, body.answer, client_ip(req)).items()}
    except KeyError:
        raise HTTPException(404, "No such task")
    except workflow.NotAllowed as e:
        raise HTTPException(403, str(e))


# --- the semantic layer, for the Explore screen and for Eido ---------------------
@app.get("/api/metrics")
def metrics(user: auth.User = Depends(current_user)):
    m = semantic.catalog()
    return {"metrics": {k: {x: v[x] for x in ("label", "description", "source", "format")} for k, v in m["metrics"].items()},
            "dimensions": {k: v["label"] for k, v in m["dimensions"].items()},
            "sources": {k: {"description": v["description"], "links": v["links"], "time": bool(v.get("time_column"))}
                        for k, v in m["sources"].items()}}


class Query(BaseModel):
    metrics: list[str]
    by: list[str] = []
    where: dict = {}
    last_days: int | None = None
    limit: int = 200


@app.post("/api/query")
def run_query(qy: Query, user: auth.User = Depends(current_user), con=Depends(ddb)):
    if not (user.has("explore") or user.has("view_own_store")):
        raise HTTPException(403, "Your role can't run queries")
    try:
        r = semantic.query(con, semantic.Request(metrics=qy.metrics, by=qy.by, where=qy.where,
                                                 last_days=qy.last_days, limit=qy.limit), user.scope())
    except semantic.QueryError as e:
        raise HTTPException(400, str(e))
    r["rows"] = tidy(r["rows"])
    r["freshness"] = tidy(r["freshness"])
    return r


# --- data: uploads, builds, data health ----------------------------------------
def contract_files() -> list[dict]:
    return [dict(name=k, file=v["file"], columns=list(v["columns"])) for k, v in load_yaml("contracts/files.yml").items()]


@app.get("/api/data")
def data_status(user: auth.User = Depends(current_user)):
    need(user, "upload_data")
    with tx() as c:
        last = {r["file"]: r for r in q(c, """SELECT DISTINCT ON (file) file, bytes, uploaded_name, uploaded_at FROM upload
                                             WHERE tenant_id = %s ORDER BY file, uploaded_at DESC""", [user.tenant_id])}
    files = []
    for f in contract_files():
        u = last.get(f["file"])
        files.append({**f, "present": (inbox(user.tenant_slug) / f["file"]).exists(),
                      "uploaded_by": u and u["uploaded_name"], "uploaded_at": clean(u and u["uploaded_at"]), "bytes": u and u["bytes"]})
    return {"files": files, "jobs": tidy(jobs.recent(user.tenant_id)), "max_mb": MAX_UPLOAD_MB}


@app.post("/api/data/upload")
async def upload(req: HttpRequest, file: UploadFile = File(...), user: auth.User = Depends(current_user)):
    need(user, "upload_data")
    allowed = {f["file"] for f in contract_files()}
    name = (file.filename or "").strip().split("/")[-1].split("\\")[-1].lower()
    if name not in allowed:
        raise HTTPException(400, f"Expected one of: {', '.join(sorted(allowed))}")
    data = await file.read(MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"Files must be under {MAX_UPLOAD_MB} MB")
    if not data.startswith(b"PK"):
        raise HTTPException(400, "That isn't an Excel (.xlsx) file")
    dest = inbox(user.tenant_slug)
    dest.mkdir(parents=True, exist_ok=True)
    tmp = dest / f".{name}.part"
    tmp.write_bytes(data)
    tmp.replace(dest / name)
    with tx() as c:
        c.execute("INSERT INTO upload (tenant_id, file, bytes, uploaded_by, uploaded_name) VALUES (%s, %s, %s, %s, %s)",
                  [user.tenant_id, name, len(data), user.id, user.name])
        workflow.audit(c, user, "upload", detail=f"{name}, {len(data) / 1e6:.1f} MB", ip=client_ip(req))
    return {"ok": True, "file": name, "bytes": len(data)}


@app.post("/api/data/build")
def build_now(req: HttpRequest, user: auth.User = Depends(current_user)):
    need(user, "upload_data")
    j = jobs.enqueue(user.tenant_id, "manual", user)
    with tx() as c:
        workflow.audit(c, user, "build_requested", detail=f"job {j['id']}", ip=client_ip(req))
    return {k: clean(v) for k, v in j.items()}


@app.get("/api/data-health")
def data_health(user: auth.User = Depends(current_user), con=Depends(ddb)):
    need(user, "view_data_health")
    load = con.execute("SELECT max(load_id) FROM meta.loads").fetchone()[0]
    return {"load_id": load,
            "files": tidy(rows(con, "SELECT * FROM meta.loads WHERE load_id = ? ORDER BY file", [load])),
            "issues": tidy(rows(con, """SELECT * FROM meta.issues WHERE load_id = ? AND severity <> 'info'
                                       ORDER BY severity, rows_affected DESC""", [load])),
            "quarantine": tidy(rows(con, "SELECT * FROM meta.quarantine WHERE load_id = ? LIMIT 50", [load]))}


# --- audit, team, rules ---------------------------------------------------------
@app.get("/api/audit")
def audit_log(user: auth.User = Depends(current_user)):
    with tx() as c:
        if user.has("view_all_audit"):
            r = q(c, "SELECT * FROM audit_log WHERE tenant_id = %s ORDER BY logged_at DESC LIMIT 500", [user.tenant_id])
        else:
            r = q(c, "SELECT * FROM audit_log WHERE tenant_id = %s AND user_id = %s ORDER BY logged_at DESC LIMIT 500",
                  [user.tenant_id, user.id])
    return tidy([{k: v for k, v in x.items() if k not in ("tenant_id", "ip")} for x in r])


@app.get("/api/team")
def team(user: auth.User = Depends(current_user)):
    need(user, "view_team")
    cfg = settings_for(user)
    with tx() as c:
        acts = {r["user_id"]: r for r in q(c, """SELECT user_id, count(*) AS actions,
                   count(*) FILTER (WHERE action = 'approve') AS approved,
                   count(*) FILTER (WHERE action = 'escalate') AS escalated, max(logged_at) AS last_action
                   FROM audit_log WHERE tenant_id = %s AND user_id IS NOT NULL GROUP BY user_id""", [user.tenant_id])}
    out = []
    for u in auth.team(user.tenant_id):
        role = cfg["roles"].get(u["role"], {"label": u["role"], "approve_limit": 0, "can": []})
        a = acts.get(u["id"], {})
        out.append(dict(id=u["id"], username=u["email"], email=u["email"], name=u["name"], role=role["label"], role_key=u["role"],
                        approve_limit=role["approve_limit"], store=u["store_code"], active=u["active"],
                        last_login=clean(u["last_login_at"]), actions=a.get("actions", 0), approved=a.get("approved", 0),
                        escalated=a.get("escalated", 0), last_action=clean(a.get("last_action"))))
    return {"people": out, "roles": {k: v["label"] for k, v in cfg["roles"].items()}, "can_manage": user.has("manage_users")}


class NewUser(BaseModel):
    email: str
    name: str
    role: str
    store: str | None = None


@app.post("/api/team")
def add_person(body: NewUser, req: HttpRequest, user: auth.User = Depends(current_user)):
    need(user, "manage_users")
    try:
        u, temp = auth.create_user(user.tenant_id, body.email, body.name, body.role, (body.store or "").strip().upper() or None)
    except ValueError as e:
        raise HTTPException(400, str(e))
    with tx() as c:
        workflow.audit(c, user, "user_added", detail=f"{u['email']} as {u['role']}", ip=client_ip(req))
    return {"email": u["email"], "temporary_password": temp}


@app.post("/api/team/{uid}/{action}")
def manage_person(uid: int, action: str, req: HttpRequest, user: auth.User = Depends(current_user)):
    need(user, "manage_users")
    if uid == user.id:
        raise HTTPException(400, "You can't change your own account here")
    with tx() as c:
        target = one(c, "SELECT * FROM app_user WHERE id = %s AND tenant_id = %s", [uid, user.tenant_id])
        if not target:
            raise HTTPException(404, "No such person")
        if action == "deactivate":
            c.execute("UPDATE app_user SET active = FALSE WHERE id = %s", [uid])
            c.execute("DELETE FROM session WHERE user_id = %s", [uid])
            out = {"ok": True}
        elif action == "activate":
            c.execute("UPDATE app_user SET active = TRUE WHERE id = %s", [uid])
            out = {"ok": True}
        elif action == "reset":
            out = None
        else:
            raise HTTPException(404, "Unknown action")
        workflow.audit(c, user, f"user_{action}", detail=target["email"], ip=client_ip(req))
    if action == "reset":
        temp = auth.new_password()
        auth.set_password(uid, temp, must_change=True)
        out = {"email": target["email"], "temporary_password": temp}
    return out


@app.get("/api/rules")
def rules(user: auth.User = Depends(current_user)):
    need(user, "view_rules")
    cfg = settings_for(user)
    return {k: cfg[k] for k in ("planning", "finance", "auto_order", "roles", "approval_rules")}


@app.get("/api/export/approved.csv")
def export_approved(req: HttpRequest, supplier: str | None = None, user: auth.User = Depends(current_user)):
    if not user.has("approve"):
        raise HTTPException(403, "Your role can't export orders")
    with tx() as c:
        rs = q(c, """SELECT p.play_id, p.as_of, p.kind, p.status, p.decided_name AS decided_by, l.action, l.from_store,
                            l.to_store, l.sku_code, l.product_name, l.qty, round(l.value::numeric, 2) AS value, l.arrives
                     FROM play p JOIN play_line l USING (tenant_id, play_id)
                     WHERE p.tenant_id = %s AND p.status IN ('approved', 'auto_approved') AND NOT l.excluded
                       AND (%s::text IS NULL OR p.supplier_code = %s)
                       AND p.as_of = (SELECT max(as_of) FROM play WHERE tenant_id = %s)
                     ORDER BY p.play_id, l.line_no""", [user.tenant_id, supplier, supplier, user.tenant_id])
        workflow.audit(c, user, "export", None, f"{len(rs)} approved lines exported", client_ip(req))
    buf = io.StringIO()
    if rs:
        w = csv.DictWriter(buf, fieldnames=list(rs[0]))
        w.writeheader()
        for r in rs:   # a cell starting with = + - @ would run as a formula in Excel
            w.writerow({k: ("'" + v if isinstance(v, str) and v[:1] in "=+-@" else v) for k, v in r.items()})
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=approved_actions.csv"})
