#!/usr/bin/env python3
"""Real PostgreSQL + contrib (btree_gist) verification for delivery_20670.

Uses a full PostgreSQL 16 binary distribution that ships contrib extensions
(here: zonky embedded-postgres-binaries-linux-amd64 16.4.0 from Maven Central,
extracted to $PG_HOME, default /tmp/pg16). No Docker.
initdb -> start -> create booking db/user -> migrate solution ->
apply postgres_exclusion.sql verbatim -> prove the exclusion constraint
rejects a direct overlapping INSERT -> boot runserver -> run verifier.
All output is real command/SQL output.
"""
import os, shutil, subprocess, sys, time, urllib.request
import psycopg

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
PG_HOME = os.environ.get("PG_HOME", "/tmp/pg16")
DATA = os.environ.get("PG_DATA", "/tmp/pgdata_contrib")
SOCK = os.environ.get("PG_SOCK", "/tmp/pgsock_contrib")
PORT = os.environ.get("PG_PORT", "55432")

def as_pg_user(cmd):
    # PostgreSQL refuses to run as root; drop to nobody when euid==0.
    return (["runuser", "-u", "nobody", "--"] + cmd) if os.geteuid() == 0 else cmd

def run(cmd, **kw):
    print("$", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, text=True, capture_output=True, **kw)
    print(r.stdout, end=""); print(r.stderr, end="", file=sys.stderr)
    print(f"[exit {r.returncode}]", flush=True)
    return r

print(f"python: {sys.version}")
import django
print(f"django: {django.__version__}  psycopg: {psycopg.__version__}")
r = run([os.path.join(PG_HOME, "bin", "postgres"), "--version"])
assert r.returncode == 0
print("btree_gist files:",
      os.path.exists(os.path.join(PG_HOME, "share/postgresql/extension/btree_gist.control")),
      os.path.exists(os.path.join(PG_HOME, "lib/postgresql/btree_gist.so")))

for d in (DATA, SOCK):
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    if os.geteuid() == 0:
        shutil.chown(d, user="nobody", group="nogroup")

r = run(as_pg_user([os.path.join(PG_HOME, "bin", "initdb"), "-D", DATA,
                    "-U", "postgres", "--auth=trust", "-E", "UTF8"]))
assert r.returncode == 0, "initdb failed"
r = run(as_pg_user([os.path.join(PG_HOME, "bin", "pg_ctl"), "-D", DATA,
                    "-l", os.path.join(SOCK, "postgres.log"),
                    "-o", f"-k {SOCK} -p {PORT} -c listen_addresses=''",
                    "-w", "start"]))
assert r.returncode == 0, "pg_ctl start failed"

try:
    with psycopg.connect(host=SOCK, port=PORT, dbname="postgres",
                         user="postgres", autocommit=True) as c:
        print("SELECT version():", c.execute("SELECT version()").fetchone()[0])
        print("available btree_gist:",
              c.execute("SELECT name, default_version FROM pg_available_extensions "
                        "WHERE name='btree_gist'").fetchall())
        c.execute("CREATE ROLE booking LOGIN PASSWORD 'booking'")
        c.execute("CREATE DATABASE booking OWNER booking")
        print("created role/database: booking")

    env = {**os.environ, "POSTGRES_HOST": SOCK, "POSTGRES_PORT": PORT,
           "POSTGRES_DB": "booking", "POSTGRES_USER": "booking",
           "POSTGRES_PASSWORD": "booking"}
    r = run([PY, "manage.py", "migrate", "--run-syncdb"],
            cwd=os.path.join(ROOT, "solution"), env=env)
    assert r.returncode == 0, "migrate failed"

    sql = open(os.path.join(ROOT, "postgres_exclusion.sql")).read()
    print("$ apply postgres_exclusion.sql verbatim:")
    print(sql)
    with psycopg.connect(host=SOCK, port=PORT, dbname="booking",
                         user="booking", password="booking",
                         autocommit=True) as c:
        c.execute(sql)
        print("exclusion constraint applied OK")
        print("pg_extension:", c.execute(
            "SELECT extname, extversion FROM pg_extension "
            "WHERE extname='btree_gist'").fetchall())
        print("pg_constraint:", c.execute(
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname='no_active_overlap'").fetchall())

        # Direct SQL proof: constraint itself (not app logic) rejects overlap.
        eq = c.execute(
            "INSERT INTO booking_equipment (code, name, status) "
            "VALUES ('PROOF-1','Proof rig','available') RETURNING id").fetchone()[0]
        c.execute(
            "INSERT INTO booking_reservation "
            "(equipment_id, applicant, start, \"end\", status, created_at) VALUES "
            "(%s,'proof-a','2030-03-01T09:00:00Z','2030-03-01T10:00:00Z',"
            "'pending', now())", (eq,))
        print("direct INSERT pending 09:00-10:00 OK")
        try:
            c.execute(
                "INSERT INTO booking_reservation "
                "(equipment_id, applicant, start, \"end\", status, created_at) VALUES "
                "(%s,'proof-b','2030-03-01T09:30:00Z','2030-03-01T10:30:00Z',"
                "'approved', now())", (eq,))
            print("ERROR: overlapping direct INSERT was NOT rejected")
            sys.exit(1)
        except psycopg.errors.ExclusionViolation as e:
            print("direct overlapping INSERT rejected by constraint:")
            print(" ", type(e).__name__, str(e).strip().splitlines()[0])
            print("  sqlstate:", e.sqlstate,
                  "constraint:", e.diag.constraint_name)
        c.execute(
            "INSERT INTO booking_reservation "
            "(equipment_id, applicant, start, \"end\", status, created_at) VALUES "
            "(%s,'proof-c','2030-03-01T10:00:00Z','2030-03-01T11:00:00Z',"
            "'pending', now())", (eq,))
        print("direct INSERT adjacent 10:00-11:00 OK (half-open range)")
        c.execute("DELETE FROM booking_reservation WHERE equipment_id=%s", (eq,))
        c.execute("DELETE FROM booking_equipment WHERE id=%s", (eq,))
        print("proof rows cleaned up")

    proc = subprocess.Popen(
        [PY, "manage.py", "runserver", "127.0.0.1:18766", "--noreload"],
        cwd=os.path.join(ROOT, "solution"), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen("http://127.0.0.1:18766/api/equipment",
                                       timeout=2); break
            except Exception:
                time.sleep(0.5)
        r = run([PY, "verifier/verify.py"], cwd=ROOT,
                env={**os.environ, "VERIFY_BASE_URL": "http://127.0.0.1:18766"})
        print("VERIFIER_EXIT", r.returncode)
        assert r.returncode == 0, "verifier failed"
    finally:
        proc.terminate()
        try:
            print("--- runserver log tail ---")
            print("\n".join(proc.communicate(timeout=5)[0].splitlines()[-15:]))
        except Exception:
            proc.kill()
finally:
    run(as_pg_user([os.path.join(PG_HOME, "bin", "pg_ctl"), "-D", DATA,
                    "-m", "fast", "-w", "stop"]))
print("ALL_OK")
