import os, secrets
from datetime import datetime, timezone
from functools import wraps
import certifi
import pymysql
from flask import Flask, render_template, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
                  SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=bool(os.getenv("RENDER")))

def query(sql, args=()):
    # Hosted databases such as TiDB Cloud need TLS: set DB_SSL=1
    tls = {"ssl_ca": certifi.where(), "ssl_verify_cert": True,
           "ssl_verify_identity": True} if os.getenv("DB_SSL") == "1" else {}
    con = pymysql.connect(**tls, port=int(os.getenv("DB_PORT", "3306")),
                          host=os.getenv("DB_HOST", "localhost"),
                          user=os.getenv("DB_USER", "root"),
                          password=os.getenv("DB_PASSWORD", ""),
                          database=os.getenv("DB_NAME", "plankdb"),
                          cursorclass=pymysql.cursors.DictCursor, autocommit=True)
    with con, con.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()

def login_required(view):
    @wraps(view)
    def wrapper(*a, **kw):
        if "uid" not in session:
            return jsonify(error="Log in to save and see results."), 401
        return view(*a, **kw)
    return wrapper

@app.get("/")
def home():
    return render_template("index.html")

@app.get("/api/me")
def me():
    return jsonify(user=session.get("name"))

@app.post("/api/<any(register,login):action>")
def auth(action):
    data = request.get_json(silent=True) or {}
    name, pw = str(data.get("username", "")).strip(), str(data.get("password", ""))
    if not 3 <= len(name) <= 40 or len(pw) < 8:
        return jsonify(error="Username needs 3 to 40 characters, password at least 8."), 400
    if action == "register":
        try:
            query("INSERT INTO users(username,password_hash) VALUES(%s,%s)",
                  (name, generate_password_hash(pw)))
        except pymysql.err.IntegrityError:
            return jsonify(error="That username is taken."), 409
    rows = query("SELECT * FROM users WHERE username=%s", (name,))
    if not rows or not check_password_hash(rows[0]["password_hash"], pw):
        return jsonify(error="Wrong username or password."), 401
    session.update(uid=rows[0]["id"], name=rows[0]["username"])
    return jsonify(ok=True)

@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)

@app.post("/api/results")
@login_required
def save_result():
    data = request.get_json(silent=True) or {}
    hold, breaks = data.get("hold_seconds"), data.get("form_breaks")
    reason = data.get("ended_reason")
    if not (isinstance(hold, (int, float)) and 0 <= hold <= 600
            and isinstance(breaks, int) and 0 <= breaks <= 10
            and reason in ("target_reached", "max_breaks", "manual")):
        return jsonify(error="Invalid result."), 400
    query("INSERT INTO results(user_id,hold_seconds,breaks,ended_reason) VALUES(%s,%s,%s,%s)",
          (session["uid"], round(hold, 1), breaks, reason))
    return jsonify(ok=True)

@app.get("/api/results")
@login_required
def results():
    rows = query("SELECT hold_seconds,breaks,ended_reason,UNIX_TIMESTAMP(created_at) AS ts "
                 "FROM results WHERE user_id=%s ORDER BY id", (session["uid"],))
    return jsonify([{"hold_seconds": float(r["hold_seconds"]), "form_breaks": r["breaks"],
                     "ended_reason": r["ended_reason"],
                     "created_at": datetime.fromtimestamp(int(r["ts"]), timezone.utc).isoformat()}
                    for r in rows])

@app.delete("/api/results")
@login_required
def clear_results():
    query("DELETE FROM results WHERE user_id=%s", (session["uid"],))
    return jsonify(ok=True)

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1")
