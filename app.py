import os, secrets
from datetime import datetime, timezone
from functools import wraps
import certifi
from flask import Flask, render_template, request, jsonify, session
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
                  SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=bool(os.getenv("RENDER")))

client = None

def db():
    global client
    if client is None:
        uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
        tls = {"tlsCAFile": certifi.where()} if uri.startswith("mongodb+srv") else {}
        client = MongoClient(uri, tz_aware=True, **tls)
    return client[os.getenv("DB_NAME", "plankdb")]

def login_required(view):
    @wraps(view)
    def wrapper(*a, **kw):
        if "user" not in session:
            return jsonify(error="Log in to save and see results."), 401
        return view(*a, **kw)
    return wrapper

@app.get("/")
def home():
    return render_template("index.html")

@app.get("/api/me")
def me():
    return jsonify(user=session.get("name") if "user" in session else None)

@app.post("/api/<any(register,login):action>")
def auth(action):
    data = request.get_json(silent=True) or {}
    name, pw = str(data.get("username", "")).strip(), str(data.get("password", ""))
    if not 3 <= len(name) <= 40 or len(pw) < 8:
        return jsonify(error="Username needs 3 to 40 characters, password at least 8."), 400
    key = name.lower()  # _id is unique, so two people cannot take the same name
    if action == "register":
        try:
            db().users.insert_one({"_id": key, "username": name,
                                   "password_hash": generate_password_hash(pw)})
        except DuplicateKeyError:
            return jsonify(error="That username is taken."), 409
    user = db().users.find_one({"_id": key})
    if not user or not check_password_hash(user["password_hash"], pw):
        return jsonify(error="Wrong username or password."), 401
    session.clear()
    session.update(user=key, name=user["username"])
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
    db().results.insert_one({"user": session["user"], "hold_seconds": round(hold, 1),
                             "breaks": breaks, "ended_reason": reason,
                             "created_at": datetime.now(timezone.utc)})
    return jsonify(ok=True)

@app.get("/api/results")
@login_required
def results():
    rows = db().results.find({"user": session["user"]}).sort("created_at", 1)
    return jsonify([{"hold_seconds": r["hold_seconds"], "form_breaks": r["breaks"],
                     "ended_reason": r["ended_reason"],
                     "created_at": r["created_at"].isoformat()} for r in rows])

@app.delete("/api/results")
@login_required
def clear_results():
    db().results.delete_many({"user": session["user"]})
    return jsonify(ok=True)

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1")
