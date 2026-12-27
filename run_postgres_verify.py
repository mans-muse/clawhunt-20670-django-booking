#!/usr/bin/env python3
"""Real PostgreSQL verification for delivery_20670 (no Docker).
Starts bundled PostgreSQL via pgserver, creates booking db/user,
migrates solution against it, applies postgres_exclusion.sql,
boots runserver, runs verifier with VERIFY_BASE_URL. All output real."""
import os, subprocess, sys, time, urllib.request
import pgserver, psycopg

ROOT = os.path.expanduser("~/workspace/clawhunt/delivery_20670")
PY = sys.executable

def run(cmd, **kw):
    print("$", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, text=True, capture_output=True, **kw)
    print(r.stdout, end=""); print(r.stderr, end="", file=sys.stderr)
    print(f"[exit {r.returncode}]", flush=True)
    return r

print(f"python: {sys.version}")
import django
print(f"django: {django.__version__}  psycopg: {psycopg.__version__}")

srv = pgserver.get_server("/tmp/pgdata_20670")
uri = srv.get_uri()
print("pgserver uri:", uri)
# uri like postgresql://postgres:@/postgres?host=/tmp/...
with psycopg.connect(uri, autocommit=True) as c:
    print("SELECT version():", c.execute("SELECT version()").fetchone()[0])
    c.execute("DROP DATABASE IF EXISTS booking")
    c.execute("DROP ROLE IF EXISTS booking")
    c.execute("CREATE ROLE booking LOGIN PASSWORD 'booking'")
    c.execute("CREATE DATABASE booking OWNER booking")
    # extract socket dir / port from server settings
    print("server settings:", c.execute(
        "SELECT name, setting FROM pg_settings WHERE name IN ('unix_socket_directories','port','listen_addresses')").fetchall())

# parse host from uri query
from urllib.parse import urlparse, parse_qs
q = parse_qs(urlparse(uri).query)
host = q.get("host", ["127.0.0.1"])[0]
print("POSTGRES_HOST =", host)

env = {**os.environ, "POSTGRES_HOST": host, "POSTGRES_DB": "booking",
       "POSTGRES_USER": "booking", "POSTGRES_PASSWORD": "booking", "POSTGRES_PORT": "5432"}
# if socket dir, port may differ; check via psycopg connect as booking
try:
    with psycopg.connect(host=host, dbname="booking", user="booking", password="booking") as c:
        print("booking connect OK, port:", c.execute("SHOW port").fetchone()[0])
        env["POSTGRES_PORT"] = str(c.execute("SHOW port").fetchone()[0])
except Exception as e:
    print("booking connect failed:", e)

r = run([PY, "manage.py", "migrate", "--run-syncdb"], cwd=os.path.join(ROOT, "solution"), env=env)
assert r.returncode == 0, "migrate failed"

# apply exclusion constraint
sql = open(os.path.join(ROOT, "postgres_exclusion.sql")).read()
print("$ psql booking < postgres_exclusion.sql")
try:
    with psycopg.connect(host=host, port=env["POSTGRES_PORT"], dbname="booking",
                         user="booking", password="booking", autocommit=True) as c:
        c.execute(sql)
        print("exclusion constraint applied OK")
        print(c.execute("SELECT conname FROM pg_constraint WHERE conname='no_active_overlap'").fetchall())
except Exception as e:
    print("exclusion constraint FAILED:", e)

proc = subprocess.Popen([PY, "manage.py", "runserver", "127.0.0.1:18766", "--noreload"],
                        cwd=os.path.join(ROOT, "solution"), env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
try:
    for _ in range(60):
        try:
            urllib.request.urlopen("http://127.0.0.1:18766/api/equipment", timeout=2); break
        except Exception: time.sleep(0.5)
    r = run([PY, "verifier/verify.py"], cwd=ROOT,
            env={**os.environ, "VERIFY_BASE_URL": "http://127.0.0.1:18766"})
    print("VERIFIER_EXIT", r.returncode)
finally:
    proc.terminate()
    try: print("--- runserver log tail ---"); print("\n".join(proc.communicate(timeout=5)[0].splitlines()[-15:]))
    except Exception: proc.kill()
srv.cleanup()
