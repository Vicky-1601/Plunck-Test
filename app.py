import os
import certifi
import pymysql
from flask import Flask, request, jsonify, send_from_directory

app = Flask(__name__, static_folder=None)
REASONS = {"manual", "max_time", "second_break"}

def query(sql, args=()):
    con = pymysql.connect(
        host=os.environ["DB_HOST"], port=int(os.getenv("DB_PORT", "4000")),
        user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
        database=os.getenv("DB_NAME", "plankdb"),
        ssl_ca=certifi.where(), ssl_verify_cert=True, ssl_verify_identity=True,
        cursorclass=pymysql.cursors.DictCursor, autocommit=True)
    with con, con.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()

@app.get("/")
def home():
    return send_from_directory(app.root_path, "Plank Test.html")

@app.route("/api/attempts", methods=["GET", "POST", "DELETE"])
def attempts():
    client = request.headers.get("X-Client-Id", "")
    if len(client) != 36:
        return jsonify(error="Missing client id"), 400
    if request.method == "DELETE":
        query("DELETE FROM attempts WHERE client_id=%s", (client,))
        return jsonify(ok=True)
    if request.method == "POST":
        d = request.get_json(silent=True) or {}
        hold, breaks, reason = d.get("hold_seconds"), d.get("form_breaks"), d.get("ended_reason")
        if not (type(hold) is int and 0 <= hold <= 240 and breaks in (0, 1, 2)
                and reason in REASONS):
            return jsonify(error="Invalid attempt"), 400
        query("INSERT INTO attempts(client_id,hold_seconds,form_breaks,ended_reason) "
              "VALUES(%s,%s,%s,%s)", (client, hold, breaks, reason))
        return jsonify(ok=True)
    rows = query("SELECT hold_seconds,form_breaks,ended_reason,created_at FROM attempts "
                 "WHERE client_id=%s ORDER BY id DESC LIMIT 20", (client,))
    for r in rows:
        r["created_at"] = r["created_at"].isoformat() + "Z"
    return jsonify(list(reversed(rows)))

if __name__ == "__main__":
    app.run()
