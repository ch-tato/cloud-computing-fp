"""Linkwize: multi-tenant link shortener.

Every customer (tenant) gets a workspace. All reads and writes of links
are scoped by tenant_id taken from the signed session, never from the
request. State lives in the database, so any number of replicas can run
behind the PaaS router.
"""
import os
import re
import secrets
import socket
import time
from datetime import date, datetime, timezone
from urllib.parse import urlparse

from flask import (Flask, abort, flash, g, jsonify, redirect,
                   render_template, request, session, url_for)
from sqlalchemy import (Column, Date, DateTime, ForeignKey, Integer, MetaData,
                        String, Table, create_engine, func, select, text)
from sqlalchemy.exc import IntegrityError, OperationalError
from werkzeug.security import check_password_hash, generate_password_hash

RESERVED = {"app", "login", "signup", "logout", "health", "metrics",
            "static", "api", "admin", "usage", "favicon.ico"}
SLUG_RE = re.compile(r"^[a-zA-Z0-9_-]{3,32}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def utcnow():
    return datetime.now(timezone.utc)


md = MetaData()
tenants = Table(
    "tenants", md,
    Column("id", Integer, primary_key=True),
    Column("name", String(80), nullable=False),
    Column("created_at", DateTime(timezone=True), default=utcnow))
users = Table(
    "users", md,
    Column("id", Integer, primary_key=True),
    Column("tenant_id", Integer, ForeignKey("tenants.id"), nullable=False),
    Column("email", String(200), nullable=False, unique=True),
    Column("pw_hash", String(300), nullable=False))
links = Table(
    "links", md,
    Column("id", Integer, primary_key=True),
    Column("tenant_id", Integer, ForeignKey("tenants.id"), nullable=False,
           index=True),
    Column("slug", String(32), nullable=False, unique=True),
    Column("url", String(2000), nullable=False),
    Column("clicks", Integer, nullable=False, default=0),
    Column("created_at", DateTime(timezone=True), default=utcnow))
usage = Table(
    "usage", md,
    Column("tenant_id", Integer, ForeignKey("tenants.id"), primary_key=True),
    Column("day", Date, primary_key=True),
    Column("requests", Integer, nullable=False, default=0),
    Column("redirects", Integer, nullable=False, default=0))


def customer_id(tenant_id, name):
    """Stable id without spaces: the meter reads it as one column."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "customer"
    return f"{slug}-{tenant_id}"


def init_schema(engine, tries=30):
    """Create tables. Safe when many workers or replicas start at once, and
    when the database is still starting (retries for about a minute)."""
    for attempt in range(tries):
        try:
            with engine.begin() as c:
                if engine.dialect.name == "postgresql":
                    # one starter at a time; the others wait, then find tables ready
                    c.execute(text("SELECT pg_advisory_xact_lock(727274)"))
                md.create_all(c)
            return
        except OperationalError:
            if attempt == tries - 1:
                raise
            time.sleep(2)


def create_app(database_url=None):
    app = Flask(__name__)
    db_url = database_url or os.environ.get(
        "DATABASE_URL", "sqlite:///linkwize.db")
    # Replicas must share one SECRET_KEY, or a login on one is
    # rejected by the next.
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-change-me")
    app.config["METRICS_TOKEN"] = os.environ.get("METRICS_TOKEN", "")
    app.config["USAGE_TOKEN"] = os.environ.get("USAGE_TOKEN", "")
    app.config["APP_NAME"] = os.environ.get("APP_NAME", "saas")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
    engine = create_engine(db_url, pool_pre_ping=True, future=True)
    init_schema(engine)
    app.engine = engine
    app.replica = socket.gethostname()

    # ---------- helpers ----------
    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(24)
        return session["csrf"]

    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.globals["replica"] = app.replica

    def check_csrf():
        sent = request.form.get("csrf", "")
        if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
            abort(400, "Invalid form token. Reload the page and retry.")

    def current_tenant():
        """Return the tenant row of the logged-in user, or None."""
        tid = session.get("tenant_id")
        if not tid:
            return None
        with engine.connect() as c:
            return c.execute(select(tenants).where(tenants.c.id == tid)).first()

    def login_required(fn):
        from functools import wraps

        @wraps(fn)
        def wrapper(*a, **kw):
            t = current_tenant()
            if t is None:
                session.clear()
                return redirect(url_for("login"))
            g.tenant = t
            g.tenant_id = t.id
            return fn(*a, **kw)
        return wrapper

    def count(tenant_id, redirect_hit=False):
        """Meter one request for a tenant (one row per tenant per day)."""
        today = date.today()
        inc = {"requests": usage.c.requests + 1}
        if redirect_hit:
            inc["redirects"] = usage.c.redirects + 1
        for _ in range(2):
            with engine.begin() as c:
                res = c.execute(usage.update().where(
                    (usage.c.tenant_id == tenant_id) & (usage.c.day == today)
                ).values(**inc))
                if res.rowcount:
                    return
                try:
                    with c.begin_nested():
                        c.execute(usage.insert().values(
                            tenant_id=tenant_id, day=today, requests=1,
                            redirects=1 if redirect_hit else 0))
                    return
                except IntegrityError:
                    continue  # another replica inserted first: update again

    @app.after_request
    def meter(resp):
        tid = getattr(g, "meter_tenant", None) or getattr(g, "tenant_id", None)
        if tid and request.endpoint not in ("health", "metrics", "usage_report", "static"):
            try:
                count(tid, redirect_hit=getattr(g, "meter_redirect", False))
            except Exception:  # metering must never break a response
                app.logger.exception("metering failed")
        resp.headers["X-Served-By"] = app.replica
        return resp

    def tenant_stats(tid):
        with engine.connect() as c:
            n_links, clicks = c.execute(
                select(func.count(links.c.id),
                       func.coalesce(func.sum(links.c.clicks), 0))
                .where(links.c.tenant_id == tid)).one()
            tot_req, tot_red = c.execute(
                select(func.coalesce(func.sum(usage.c.requests), 0),
                       func.coalesce(func.sum(usage.c.redirects), 0))
                .where(usage.c.tenant_id == tid)).one()
            today = c.execute(
                select(usage.c.requests).where(
                    (usage.c.tenant_id == tid) & (usage.c.day == date.today()))
            ).scalar() or 0
        return dict(links=n_links, clicks=int(clicks), requests=int(tot_req),
                    redirects=int(tot_red), requests_today=int(today))

    # ---------- public pages ----------
    @app.get("/")
    def index():
        if session.get("tenant_id"):
            return redirect(url_for("dashboard"))
        return render_template("landing.html")

    @app.get("/health")
    def health():
        try:
            with engine.connect() as c:
                c.execute(text("SELECT 1"))
        except Exception as exc:
            return jsonify(status="unhealthy", error=type(exc).__name__,
                           replica=app.replica), 503
        return jsonify(status="ok", replica=app.replica)

    @app.route("/signup", methods=["GET", "POST"])
    def signup():
        if request.method == "POST":
            check_csrf()
            name = request.form.get("workspace", "").strip()
            email = request.form.get("email", "").strip().lower()
            pw = request.form.get("password", "")
            err = None
            if not (2 <= len(name) <= 80):
                err = "Workspace name must be 2 to 80 characters."
            elif not EMAIL_RE.match(email) or len(email) > 200:
                err = "Enter a valid email address."
            elif not pw:
                err = "Enter a password."
            if not err:
                try:
                    with engine.begin() as c:
                        tid = c.execute(tenants.insert().values(
                            name=name, created_at=utcnow())).inserted_primary_key[0]
                        c.execute(users.insert().values(
                            tenant_id=tid, email=email,
                            pw_hash=generate_password_hash(pw)))
                except IntegrityError:
                    err = "That email already has an account. Log in instead."
            if err:
                return render_template("auth.html", mode="signup", error=err,
                                       form=request.form), 400
            session.clear()
            session["tenant_id"] = tid
            return redirect(url_for("dashboard"))
        return render_template("auth.html", mode="signup", form={})

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            check_csrf()
            email = request.form.get("email", "").strip().lower()
            pw = request.form.get("password", "")
            with engine.connect() as c:
                u = c.execute(select(users).where(users.c.email == email)).first()
            if u is None or not check_password_hash(u.pw_hash, pw):
                return render_template(
                    "auth.html", mode="login", form=request.form,
                    error="Email or password is wrong."), 401
            session.clear()
            session["tenant_id"] = u.tenant_id
            return redirect(url_for("dashboard"))
        return render_template("auth.html", mode="login", form={})

    @app.post("/logout")
    def logout():
        check_csrf()
        session.clear()
        return redirect(url_for("index"))

    # ---------- tenant workspace ----------
    @app.get("/app")
    @login_required
    def dashboard():
        with engine.connect() as c:
            rows = c.execute(
                select(links).where(links.c.tenant_id == g.tenant_id)
                .order_by(links.c.id.desc())).all()
        return render_template("dashboard.html", tenant=g.tenant, links=rows,
                               stats=tenant_stats(g.tenant_id),
                               base=request.host_url.rstrip("/"))

    @app.post("/app/links")
    @login_required
    def create_link():
        check_csrf()
        target = request.form.get("url", "").strip()
        auto = secrets.token_urlsafe(5).replace("_", "x").replace("-", "y")
        slug = request.form.get("slug", "").strip() or auto
        p = urlparse(target)
        err = None
        if p.scheme not in ("http", "https") or not p.netloc or len(target) > 2000:
            err = "Destination must be a full http:// or https:// address."
        elif not SLUG_RE.match(slug):
            err = "Short code: 3 to 32 letters, digits, - or _."
        elif slug.lower() in RESERVED:
            err = "That short code is reserved."
        if not err:
            try:
                with engine.begin() as c:
                    c.execute(links.insert().values(
                        tenant_id=g.tenant_id, slug=slug, url=target,
                        clicks=0, created_at=utcnow()))
            except IntegrityError:
                err = "That short code is taken. Pick another."
        if err:
            flash(err, "error")
        else:
            flash(f"Created /{slug}", "ok")
        return redirect(url_for("dashboard"))

    @app.post("/app/links/<int:link_id>/delete")
    @login_required
    def delete_link(link_id):
        check_csrf()
        with engine.begin() as c:
            # tenant_id in the WHERE clause: another tenant's id deletes nothing
            res = c.execute(links.delete().where(
                (links.c.id == link_id) & (links.c.tenant_id == g.tenant_id)))
        if res.rowcount:
            flash("Link deleted.", "ok")
        else:
            abort(404)
        return redirect(url_for("dashboard"))

    @app.get("/api/usage")
    @login_required
    def api_usage():
        return jsonify(tenant=g.tenant.name, **tenant_stats(g.tenant_id))

    def requests_per_tenant():
        with engine.connect() as c:
            return c.execute(
                select(tenants.c.id, tenants.c.name,
                       func.coalesce(func.sum(usage.c.requests), 0),
                       func.coalesce(func.sum(usage.c.redirects), 0))
                .select_from(tenants.outerjoin(
                    usage, usage.c.tenant_id == tenants.c.id))
                .group_by(tenants.c.id, tenants.c.name)
                .order_by(tenants.c.id)).all()

    # ---------- usage contract for the meter (usage-contract.json) ----------
    @app.get("/usage")
    def usage_report():
        token = app.config["USAGE_TOKEN"]
        sent = request.headers.get("X-Usage-Token", "")
        if not token or not secrets.compare_digest(sent.encode(), token.encode()):
            return jsonify(error="unauthorized"), 401
        return jsonify(app=app.config["APP_NAME"], customers=[
            dict(id=customer_id(r[0], r[1]), requests=int(r[2]))
            for r in requests_per_tenant()])

    # ---------- metering for vdc_meter.py (command metric) ----------
    @app.get("/metrics")
    def metrics():
        token = app.config["METRICS_TOKEN"]
        if token and request.headers.get("X-Metrics-Token") != token:
            abort(403)
        rows = requests_per_tenant()
        data = [dict(tenant_id=r[0], tenant=r[1], requests=int(r[2]),
                     redirects=int(r[3])) for r in rows]
        if request.args.get("format") == "text":
            return "\n".join(f"tenant_{d['tenant_id']} {d['requests']}"
                             for d in data) + "\n", 200, {
                "Content-Type": "text/plain"}
        return jsonify(tenants=data,
                       total_requests=sum(d["requests"] for d in data))

    # ---------- short link redirect (keep last: catch-all) ----------
    @app.get("/<slug>")
    def follow(slug):
        with engine.begin() as c:
            row = c.execute(select(links.c.id, links.c.url, links.c.tenant_id)
                            .where(links.c.slug == slug)).first()
            if row is None:
                abort(404)
            c.execute(links.update().where(links.c.id == row.id)
                      .values(clicks=links.c.clicks + 1))
        g.meter_tenant = row.tenant_id
        g.meter_redirect = True
        return redirect(row.url, code=302)

    @app.errorhandler(404)
    def not_found(e):
        return render_template("error.html", code=404,
                               title="This page does not exist",
                               msg="The link may have been deleted or mistyped."), 404

    @app.errorhandler(400)
    def bad(e):
        return render_template("error.html", code=400, title="Request refused",
                               msg=getattr(e, "description", "")), 400

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("error.html", code=403, title="Not allowed",
                               msg="You do not have access to this."), 403

    return app


app = create_app() if os.environ.get("LINKWIZE_EAGER", "1") == "1" else None

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
