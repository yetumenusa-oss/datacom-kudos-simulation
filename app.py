"""Local Kudos simulation: WSGI, SQLite and synthetic accounts only."""
import hmac
import os
import secrets
import sqlite3
import time
from html import escape
from http.cookies import SimpleCookie, CookieError
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server
from contextlib import closing

SCHEMA = """
CREATE TABLE IF NOT EXISTS employee(
 id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('employee','admin')));
CREATE TABLE IF NOT EXISTS kudos(
 id INTEGER PRIMARY KEY, sender_id INTEGER NOT NULL REFERENCES employee(id),
 recipient_id INTEGER NOT NULL REFERENCES employee(id),
 message TEXT NOT NULL CHECK(length(message) BETWEEN 1 AND 280),
 is_visible BOOLEAN NOT NULL DEFAULT TRUE CHECK(is_visible IN (0,1)),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(sender_id <> recipient_id));
CREATE INDEX IF NOT EXISTS visible_recent ON kudos(is_visible, id DESC);
"""
EMPLOYEES = ((1,"arden","Arden Vale","employee"),
             (2,"blair","Blair Hart","employee"), (3,"casey","Casey Reed","admin"))
DEMO_PASSWORDS = {"arden":"demo-arden", "blair":"demo-blair", "casey":"demo-casey"}


def esc(value):
    return escape(str(value), quote=True)


def create_app(path):
    sessions = {}

    def connect():
        con = sqlite3.connect(path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        return con

    with closing(connect()) as con, con:
        con.executescript(SCHEMA)
        con.executemany("INSERT OR IGNORE INTO employee VALUES (?,?,?,?)", EMPLOYEES)

    def app(environ, start_response):
        def respond(status, body="", headers=()):
            start_response(status, [('Content-Type','text/html; charset=utf-8'),
                                    ('Cache-Control','no-store'),
                                    ('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"),
                                    ('X-Content-Type-Options','nosniff'), *headers])
            if status.startswith(("200","400","403","404","405")):
                body = '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Kudos dashboard</title>
<style>body{font-family:system-ui;background:#f4f6fc;color:#18213b;margin:0;padding:2rem 1rem}main{max-width:44rem;margin:auto}section,article{background:#fff;border:1px solid #d3d9ea;border-radius:12px;padding:1rem;margin-bottom:1rem}textarea{display:block;width:min(97%,35rem);height:5rem}button{cursor:pointer;margin:.5rem .3rem .25rem 0;padding:.45rem .75rem}label{display:block;margin:.5rem 0}.muted{color:#526078}.moderation{display:flex;gap:.4rem}p.message{white-space:pre-wrap;overflow-wrap:anywhere}</style><main>''' + body + '</main></html>'
            return [body.encode()]

        method, route = environ["REQUEST_METHOD"], environ.get("PATH_INFO","/")
        try:
            cookie = SimpleCookie(environ.get("HTTP_COOKIE",""))
        except CookieError:
            cookie = {}
        sid = cookie["kudos_session"].value if "kudos_session" in cookie else ""
        now = time.monotonic()
        for expired in [key for key, session in sessions.items() if session[2] <= now]:
            del sessions[expired]
        session = sessions.get(sid)
        form = {}
        if method == "POST":
            try:
                size = int(environ.get("CONTENT_LENGTH") or 0)
                if not 0 <= size <= 8192:
                    return respond("400 Bad Request", "<h1>Invalid form size</h1>")
                form = parse_qs(environ["wsgi.input"].read(size).decode(),
                                keep_blank_values=True, max_num_fields=12)
            except (ValueError, UnicodeError):
                return respond("400 Bad Request", "<h1>Invalid form</h1>")

        def field(name):
            values = form.get(name, ())
            return values[0] if len(values) == 1 else ""

        if route == "/login" and method == "POST":
            user = field("username").strip().lower()
            expected = DEMO_PASSWORDS.get(user)
            if not expected or not hmac.compare_digest(field("password").encode(), expected.encode()):
                return respond("403 Forbidden", "<h1>Sign-in failed</h1><a href='/'>Try again</a>")
            with closing(connect()) as con:
                found = con.execute("SELECT id FROM employee WHERE username=?", (user,)).fetchone()
            if not found:
                return respond("403 Forbidden","<h1>Sign-in failed</h1>")
            sessions.pop(sid, None)
            sid = secrets.token_urlsafe(32)
            sessions[sid] = (found["id"],secrets.token_urlsafe(32),now+3600)
            cookie = "kudos_session="+sid+"; HttpOnly; SameSite=Strict; Path=/"
            return respond("303 See Other", headers=[("Location","/"),("Set-Cookie",cookie)])
        if not session:
            if method != "GET" or route != "/":
                return respond("403 Forbidden", "<h1>Sign in first</h1><a href='/'>Sign in</a>")
            return respond("200 OK", "<h1>Employee Kudos</h1><section><h2>Demo sign-in</h2><form action='/login' method='post'><label>Username <input name='username' required autocomplete='username'></label><label>Password <input name='password' type='password' required autocomplete='current-password'></label><button>Sign in</button></form></section>")

        uid, csrf, _ = session
        token = f"<input type='hidden' name='csrf' value='{esc(csrf)}'>"
        with closing(connect()) as con, con:
            user = con.execute("SELECT name,role FROM employee WHERE id=?", (uid,)).fetchone()
            if not user:
                return respond("403 Forbidden","<h1>Account unavailable</h1>")
            admin = user["role"] == "admin"
            if method == "POST":
                if not hmac.compare_digest(field("csrf").encode(), csrf.encode()):
                    return respond("403 Forbidden", "<h1>Request could not be verified</h1><a href='/'>Dashboard</a>")
                if route == "/logout":
                    del sessions[sid]
                    return respond("303 See Other", headers=[("Location","/"),("Set-Cookie","kudos_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict")])
                if route == "/kudos":
                    recipient, message = field("recipient"), field("message").strip()
                    if not 1 <= len(message) <= 280:
                        return respond("400 Bad Request","<h1>Enter 1–280 characters</h1><a href='/'>Dashboard</a>")
                    target = con.execute("SELECT id FROM employee WHERE id=? AND id<>?", (recipient,uid)).fetchone()
                    if not target:
                        return respond("400 Bad Request","<h1>Choose another employee</h1><a href='/'>Dashboard</a>")
                    con.execute("INSERT INTO kudos(sender_id,recipient_id,message) VALUES(?,?,?)",(uid,target["id"],message))
                elif route in ("/hide","/delete"):
                    if not admin:
                        return respond("403 Forbidden","<h1>Administrator access required</h1>")
                    stmt = "UPDATE kudos SET is_visible=FALSE WHERE id=?" if route == "/hide" else "DELETE FROM kudos WHERE id=?"
                    if con.execute(stmt, (field("id"),)).rowcount == 0:
                        return respond("404 Not Found","<h1>Kudos not found</h1>")
                else:
                    return respond("404 Not Found","<h1>Not found</h1>")
                return respond("303 See Other", headers=[("Location","/")])
            if method != "GET" or route != "/":
                return respond("404 Not Found","<h1>Not found</h1>")
            options = "".join(f"<option value='{row['id']}'>{esc(row['name'])}</option>" for row in con.execute(
                "SELECT id,name FROM employee WHERE id<>? ORDER BY name", (uid,)))
            def feed(visible_only):
                sql = """SELECT k.id,k.message,k.is_visible,k.created_at,s.name AS sender,r.name AS recipient
                    FROM kudos k JOIN employee s ON k.sender_id=s.id JOIN employee r ON k.recipient_id=r.id"""
                rows = con.execute(sql+(" WHERE k.is_visible=TRUE" if visible_only else "")+" ORDER BY k.id DESC LIMIT 30")
                cards = []
                for row in rows:
                    buttons = ""
                    if not visible_only:
                        buttons = "<div class='moderation'>" + "".join(
                            f"<form method='post' action='/{action}'>{token}<input type='hidden' name='id' value='{row['id']}'><button>{action.title()}</button></form>"
                            for action in (("hide","delete") if row["is_visible"] else ("delete",))) + "</div>"
                        buttons = ("<p class='muted'>Hidden from employee feed</p>" if not row["is_visible"] else "") + buttons
                    cards.append(f"<article><strong>{esc(row['sender'])} → {esc(row['recipient'])}</strong><p class='message'>{esc(row['message'])}</p><small class='muted'>{esc(row['created_at'])} UTC</small>{buttons}</article>")
                return ''.join(cards) if cards else "<p>No kudos yet.</p>"
            admin_view = "<h2>Moderation</h2>"+feed(False) if admin else ""
            return respond("200 OK", f"""<h1>Employee Kudos</h1><p>Signed in as {esc(user['name'])}</p>
<form action='/logout' method='post'>{token}<button>Sign out</button></form>
<section><h2>Give kudos</h2><form action='/kudos' method='post'>{token}
<label>Recipient <select name='recipient' required><option value=''>Choose an employee</option>{options}</select></label>
<label for='message'>Message (up to 280 characters)</label><textarea id='message' name='message' maxlength='280' required></textarea>
<button>Send kudos</button></form></section><h2>Recent kudos</h2>{feed(True)}{admin_view}""")

    return app


if __name__ == "__main__":
    port = int(os.getenv("PORT","8000"))
    with make_server("127.0.0.1",port,create_app(os.getenv("KUDOS_DB","kudos.sqlite3"))) as server:
        print(f"Employee Kudos: http://127.0.0.1:{port}",flush=True)
        server.serve_forever()
