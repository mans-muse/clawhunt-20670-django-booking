#!/usr/bin/env python3
"""Black-box verifier: boots the target (workspace/ or solution/) on a scratch
SQLite DB, exercises only the public HTTP contract, prints PASS/FAIL per case.
Usage: python verifier/verify.py [solution|workspace]   (default solution)
Exit 0 iff every case passes. Set VERIFY_BASE_URL to test a running server
(e.g. the docker-compose PostgreSQL stack) instead of booting one."""
import json, os, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error, uuid
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = sys.argv[1] if len(sys.argv) > 1 else "solution"
BASE = os.environ.get("VERIFY_BASE_URL", "http://127.0.0.1:18765")
results = []
def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
def call(method, path, payload=None, user=None, role=None):
    req = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json", **({"X-User": user} if user else {}), **({"X-Role": role} if role else {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r: return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read() or b"{}")
        except Exception: return e.code, {}
def main():
    proc = None
    if not os.environ.get("VERIFY_BASE_URL"):
        env = {**os.environ, "SQLITE_PATH": os.path.join(tempfile.mkdtemp(), "v.sqlite3")}
        cwd = os.path.join(ROOT, TARGET)
        subprocess.run([sys.executable, "manage.py", "migrate", "--run-syncdb"], cwd=cwd, env=env, check=True, capture_output=True)
        proc = subprocess.Popen([sys.executable, "manage.py", "runserver", "127.0.0.1:18765", "--noreload"], cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try: call("GET", "/api/equipment"); break
            except Exception: time.sleep(0.5)
    try:
        run_cases()
    finally:
        if proc: proc.terminate()
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results)-len(failed)}/{len(results)} passed" + (f"; FAILED: {failed}" if failed else ""))
    sys.exit(1 if failed else 0)
def run_cases():
    D = "2030-03-01T"
    # Random suffix per run: safe to re-run against an already-used instance
    # (VERIFY_BASE_URL) without colliding with data from a previous run.
    S = "-" + uuid.uuid4().hex[:8]
    EQ1, EQ2, NOPE = "EQ-1"+S, "EQ-2"+S, "NOPE"+S
    s, _ = call("POST", "/api/equipment", {"code": EQ1, "name": "Microscope"}); check("create equipment 201", s == 201, str(s))
    s, b = call("POST", "/api/equipment", {"code": EQ1, "name": "Dup"})
    check("duplicate equipment code 409", s == 409 and b["error"]["code"] == "EQUIPMENT_CODE_TAKEN", f"{s} {b}")
    s, r1 = call("POST", "/api/reservations", {"equipment_code": EQ1, "applicant": "alice", "start": D+"09:00:00Z", "end": D+"10:00:00Z"})
    check("create reservation pending", s == 201 and r1["status"] == "pending", f"{s} {r1}")
    s, b = call("POST", "/api/reservations", {"equipment_code": EQ1, "applicant": "bob", "start": D+"09:30:00Z", "end": D+"10:30:00Z"})
    check("overlapping reservation 409 RESERVATION_CONFLICT", s == 409 and b["error"]["code"] == "RESERVATION_CONFLICT", f"{s} {b}")
    s, r2 = call("POST", "/api/reservations", {"equipment_code": EQ1, "applicant": "bob", "start": D+"10:00:00Z", "end": D+"11:00:00Z"})
    check("adjacent half-open slot allowed", s == 201, f"{s} {r2}")
    s, _ = call("POST", f"/api/reservations/{r1['id']}/approve", {}, user="mallory", role="user")
    check("non-admin approve 403", s == 403, str(s))
    s, b = call("POST", f"/api/reservations/{r1['id']}/approve", {}, user="root", role="admin")
    check("admin approve", s == 200 and b["status"] == "approved", f"{s} {b}")
    s, _ = call("POST", f"/api/reservations/{r1['id']}/approve", {}, user="root", role="admin")
    check("double approve 409 INVALID_STATE", s == 409, str(s))
    if "id" not in r2: r2 = {"id": -1}  # keep reporting FAILs instead of crashing on a broken target
    s, _ = call("POST", f"/api/reservations/{r2['id']}/cancel", {}, user="alice", role="user")
    check("non-owner cancel 403", s == 403, str(s))
    s, b = call("POST", f"/api/reservations/{r2['id']}/cancel", {}, user="bob", role="user")
    check("owner cancel", s == 200 and b["status"] == "cancelled", f"{s} {b}")
    s, r3 = call("POST", "/api/reservations", {"equipment_code": EQ1, "applicant": "carol", "start": D+"10:00:00Z", "end": D+"11:00:00Z"})
    check("cancelled slot rebookable", s == 201, f"{s} {r3}")
    s, _ = call("POST", "/api/reservations", {"equipment_code": EQ1, "applicant": "x", "start": D+"12:00:00Z", "end": D+"12:00:00Z"})
    check("end<=start 400", s == 400, str(s))
    s, _ = call("POST", "/api/reservations", {"equipment_code": NOPE, "applicant": "x", "start": D+"12:00:00Z", "end": D+"13:00:00Z"})
    check("unknown equipment 404", s == 404, str(s))
    call("POST", "/api/equipment", {"code": EQ2, "name": "Centrifuge"})
    codes = []
    def race(): codes.append(call("POST", "/api/reservations", {"equipment_code": EQ2, "applicant": "racer", "start": D+"09:00:00Z", "end": D+"10:00:00Z"})[0])
    ts = [threading.Thread(target=race) for _ in range(8)]; [t.start() for t in ts]; [t.join() for t in ts]
    check("concurrent same-slot: exactly one wins", codes.count(201) == 1 and codes.count(409) == 7, str(codes))
    seen, page = [], 1
    while True:
        s, b = call("GET", f"/api/reservations?equipment={EQ1}&page={page}&page_size=2")
        seen += [i["id"] for i in b["items"]]
        if len(seen) >= b["total"] or not b["items"]: total = b["total"]; break
        page += 1
    check("pagination complete+disjoint", len(seen) == total == len(set(seen)), f"seen={seen} total={total}")
    s, b = call("GET", "/api/reservations?status=approved")
    check("filter by status", all(i["status"] == "approved" for i in b["items"]) and b["total"] >= 1, str(b))
    s, b = call("GET", "/api/audit", user="root", role="admin")
    acts = [i["action"] for i in b.get("items", [])]
    check("audit log records lifecycle", s == 200 and {"created", "approve", "cancel"} <= set(acts), f"{s} {acts}")
    s, _ = call("GET", "/api/audit", user="alice", role="user"); check("audit admin-only 403", s == 403, str(s))
    t0 = time.time(); call("GET", "/api/reservations?page_size=100"); dt = time.time() - t0
    check("list latency < 2s", dt < 2, f"{dt:.2f}s")
if __name__ == "__main__": main()
