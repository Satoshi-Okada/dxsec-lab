import hmac
import os
import secrets
import smtplib
import sqlite3
import ssl
from datetime import date
from email.message import EmailMessage
from io import BytesIO
from pathlib import Path

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   send_file, session, url_for)
from PIL import Image, ImageOps
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__, static_folder=None)
app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY"),
                  DATABASE=Path(__file__).with_name("inspections.db"),
                  MAX_CONTENT_LENGTH=3 * 1024**2, SESSION_COOKIE_SAMESITE="Lax")
RESULTS = ("正常", "要注意", "異常")
USERS = ("admin", "worker1", "worker2")


def initialize():
    if not app.secret_key:
        raise RuntimeError("SECRET_KEY を環境変数に設定してください")
    app.config["HASHES"] = {}
    for name in USERS:
        value = os.getenv(name.upper() + "_PASSWORD")
        if not value:
            value = secrets.token_urlsafe(12)
            print(f"今回のログイン用 {name}  {value}", flush=True)
        app.config["HASHES"][name] = generate_password_hash(value)
    with app.app_context():
        db().executescript("""
        CREATE TABLE IF NOT EXISTS records (
          id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL,
          equipment TEXT NOT NULL, day TEXT NOT NULL, result TEXT NOT NULL,
          notes TEXT NOT NULL, photo BLOB);
        CREATE TABLE IF NOT EXISTS alerts (
          id INTEGER PRIMARY KEY, record_id INTEGER REFERENCES records ON DELETE CASCADE,
          body TEXT NOT NULL, state TEXT NOT NULL);
        """)


def db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(error):
    if "db" in g:
        g.db.close()


@app.before_request
def authorize():
    g.user = session.get("user")
    g.admin = g.user == "admin"
    if request.endpoint != "login" and g.user not in USERS:
        return redirect(url_for("login"))
    if request.endpoint in ("admin", "delete") and not g.admin:
        abort(403)
    if request.endpoint in ("create", "edit") and g.admin:
        abort(403)
    if "record_id" in (request.view_args or {}):
        g.record = db().execute("SELECT * FROM records WHERE id=?",
                                (request.view_args["record_id"],)).fetchone()
        if g.record is None:
            abort(404)
        if not g.admin and g.record["owner"] != g.user:
            abort(403)
    if request.method == "POST":
        supplied = request.form.get("csrf", "").encode()
        if not supplied or not hmac.compare_digest(supplied, session.get("csrf", "").encode()):
            abort(400)
    session.setdefault("csrf", secrets.token_urlsafe(32))


@app.after_request
def private(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        name = request.form.get("user", "")
        if name in USERS and check_password_hash(app.config["HASHES"][name],
                                                  request.form.get("password", "")):
            session.clear()
            session["user"] = name
            return redirect("/")
        flash("ユーザー名またはパスワードを確認してください。")
    return render_template("page.html", page="login")


@app.post("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.get("/")
@app.get("/admin", endpoint="admin")
@app.get("/api/records")
def index():
    query = request.args.get("q", "").strip()
    rows = db().execute("""
        SELECT id, owner, equipment, day, result, notes, photo IS NOT NULL AS has_photo
        FROM records WHERE (? OR owner=?) AND instr(equipment, ?) > 0
        ORDER BY day DESC, id DESC""", (g.admin, g.user, query)).fetchall()
    if request.path == "/api/records":
        return [dict(row) for row in rows]
    alerts = db().execute("SELECT * FROM alerts ORDER BY id DESC LIMIT 10") if g.admin else []
    return render_template("page.html", page="list", rows=rows, q=query, alerts=alerts)


@app.get("/records/<int:record_id>")
def detail(record_id):
    return render_template("page.html", page="detail", r=g.record)


@app.get("/records/<int:record_id>/photo")
def photo(record_id):
    if not g.record["photo"]:
        abort(404)
    return send_file(BytesIO(g.record["photo"]), mimetype="image/jpeg",
                     download_name=f"inspection-{record_id}.jpg")


@app.post("/records/<int:record_id>/delete")
def delete(record_id):
    with db():
        db().execute("DELETE FROM records WHERE id=?", (record_id,))
    flash("記録を削除しました。")
    return redirect("/")


def read_photo():
    upload = request.files.get("photo")
    if not upload or not upload.filename:
        return None
    formats = {".jpeg": "JPEG", ".jpg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
    expected = formats.get(Path(upload.filename).suffix.lower())
    data = upload.read(2097153)
    if not expected or len(data) > 2097152:
        raise ValueError
    with Image.open(BytesIO(data), formats=[expected]) as image:
        if image.width * image.height > 24000000:
            raise ValueError
        image.thumbnail((1600, 1600))
        clean = ImageOps.exif_transpose(image).convert("RGB")
        output = BytesIO()
        clean.save(output, "JPEG", quality=88)
        return output.getvalue()


def notify(alert_id, body):
    host, recipient, sender = map(os.getenv, ("SMTP_HOST", "ADMIN_EMAIL", "SMTP_FROM"))
    if not all((host, recipient, sender)):
        flash("メール未設定のため管理者画面に通知を保存しました。")
        return
    try:
        message = EmailMessage()
        message["Subject"] = "【異常】設備点検のお知らせ"
        message["From"], message["To"] = sender, recipient
        message.set_content(body)
        with smtplib.SMTP_SSL(host, int(os.getenv("SMTP_PORT", "465")),
                              context=ssl.create_default_context(), timeout=5) as smtp:
            if os.getenv("SMTP_USER"):
                smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            smtp.send_message(message)
        state = "送信済み"
    except (OSError, ValueError, KeyError):
        state = "送信失敗"
        flash("メール送信に失敗しました。管理者画面で通知を確認できます。")
    with db():
        db().execute("UPDATE alerts SET state=? WHERE id=?", (state, alert_id))


@app.route("/records/new", methods=["GET", "POST"], endpoint="create")
@app.route("/records/<int:record_id>/edit", methods=["GET", "POST"])
def edit(record_id=None):
    if request.method == "POST":
        equipment, day, result, notes = (request.form.get(k, "").strip()
                                         for k in ("equipment", "day", "result", "notes"))
        try:
            if not equipment or len(equipment) > 120 or result not in RESULTS or len(notes) > 4000:
                raise ValueError
            day = date.fromisoformat(day).isoformat()
            image = read_photo()
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
            flash("入力内容と写真の形式・サイズを確認し、写真を選び直してください。")
            return form(request.form), 400
        values = (equipment, day, result, notes, image)
        with db():
            if record_id is None:
                record_id = db().execute("""
                    INSERT INTO records(equipment,day,result,notes,photo,owner)
                    VALUES(?,?,?,?,?,?)""", (*values, g.user)).lastrowid
            else:
                db().execute("""
                    UPDATE records SET equipment=?,day=?,result=?,notes=?,photo=coalesce(?,photo)
                    WHERE id=? AND owner=?""", (*values, record_id, g.user))
            if result == "異常":
                body = f"異常  #{record_id}  {equipment}\n{day}  担当 {g.user}\n{notes}"
                alert_id = db().execute("""
                    INSERT INTO alerts(record_id,body,state) VALUES(?,?,'未送信')""",
                                        (record_id, body)).lastrowid
        flash("点検記録を保存しました。")
        if result == "異常":
            notify(alert_id, body)
        return redirect(url_for("detail", record_id=record_id))
    return form(g.get("record") or {"day": date.today().isoformat()})


def form(values):
    return render_template("page.html", page="edit", r=values, results=RESULTS)


if __name__ == "__main__":
    initialize()
    app.run(host="127.0.0.1", port=8080)
