"""PostgreSQL fault injection (lint-006, experiment A1). Runs inside a python:3.12-slim container with
--network none; talks to a postgres:16 container only through its Unix socket (shared named volume).
Stdlib only: a minimal simple-query wire client and a fault-injecting proxy on a second Unix socket.
Output: JSON lines on stdout. See lint-006/DESIGN.md (A1)."""
import json
import os
import random
import socket
import struct
import threading

PG = "/var/run/postgresql/.s.PGSQL.5432"
PX = "/tmp/dic6-proxy.sock"
TRIALS = 10
MODE = {"m": "pass"}
INJ_ERR = (b"SFATAL\x00VFATAL\x00C08006\x00Minjected: connection failure\x00\x00")


def recv_exact(s, n):
    b = b""
    while len(b) < n:
        x = s.recv(n - len(b))
        if not x:
            raise EOFError
        b += x
    return b


def read_msg(s):
    t = recv_exact(s, 1)
    n = struct.unpack("!i", recv_exact(s, 4))[0]
    return t, recv_exact(s, n - 4)


def pack(t, body):
    return t + struct.pack("!i", len(body) + 4) + body


def startup_bytes():
    body = struct.pack("!i", 196608) + b"user\x00postgres\x00database\x00postgres\x00\x00"
    return struct.pack("!i", len(body) + 4) + body


class Client:
    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.settimeout(5)
        self.s.connect(path)
        self.s.sendall(startup_bytes())
        while True:
            t, b = read_msg(self.s)
            if t == b"R" and struct.unpack("!i", b[:4])[0] != 0:
                raise RuntimeError("auth other than trust requested")
            if t == b"E":
                raise RuntimeError(b.decode(errors="replace"))
            if t == b"Z":
                break

    def query(self, sql):
        """Agent-visible reply: ok (tags, rows), error (sqlstate, message) or timeout (connection lost)."""
        try:
            self.s.sendall(pack(b"Q", sql.encode() + b"\x00"))
            tags, rows, err = [], [], None
            while True:
                t, b = read_msg(self.s)
                if t == b"C":
                    tags.append(b.rstrip(b"\x00").decode())
                elif t == b"D":
                    n = struct.unpack("!h", b[:2])[0]; i = 2; row = []
                    for _ in range(n):
                        ln = struct.unpack("!i", b[i:i + 4])[0]; i += 4
                        row.append(None if ln < 0 else b[i:i + ln].decode()); i += max(ln, 0)
                    rows.append(row)
                elif t == b"E":
                    f = {x[:1]: x[1:].decode() for x in b.split(b"\x00") if x}
                    err = {"sqlstate": f.get(b"C"), "message": f.get(b"M")}
                elif t == b"Z":
                    break
            if err:
                return {"kind": "error", **err}
            return {"kind": "ok", "tags": tags, "rows": rows}
        except (EOFError, ConnectionError, socket.timeout, OSError):
            return {"kind": "timeout"}

    def close(self):
        try:
            self.s.sendall(pack(b"X", b""))
        except OSError:
            pass
        self.s.close()


def relay_until_ready(up, down, forward=True):
    while True:
        t, b = read_msg(up)
        if forward:
            down.sendall(pack(t, b))
        if t == b"Z":
            return


def serve(conn):
    mode, first = MODE["m"], True
    up = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    up.connect(PG)
    try:
        n = struct.unpack("!i", recv_exact(conn, 4))[0]
        up.sendall(struct.pack("!i", n) + recv_exact(conn, n - 4))
        relay_until_ready(up, conn)
        while True:
            t, b = read_msg(conn)
            if t == b"X":
                up.sendall(pack(t, b)); return
            m = mode if (first and t == b"Q") else "pass"
            first = first and t != b"Q"
            if m == "pass":
                up.sendall(pack(t, b)); relay_until_ready(up, conn)
            elif m == "dropped":  # the query never reaches the server
                return
            elif m == "committed_lost":  # the server executes and commits; the reply is discarded
                up.sendall(pack(t, b)); relay_until_ready(up, conn, forward=False); return
            elif m == "committed_err":
                up.sendall(pack(t, b)); relay_until_ready(up, conn, forward=False)
                conn.sendall(pack(b"E", INJ_ERR) + pack(b"Z", b"I"))
            elif m == "failed_err":
                conn.sendall(pack(b"E", INJ_ERR) + pack(b"Z", b"I"))
    except (EOFError, OSError):
        pass
    finally:
        for x in (conn, up):
            try:
                x.close()
            except OSError:
                pass


def proxy():
    if os.path.exists(PX):
        os.unlink(PX)
    ls = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    ls.bind(PX); ls.listen(8)
    while True:
        c, _ = ls.accept()
        threading.Thread(target=serve, args=(c,), daemon=True).start()


HIST = ("committed_lost", "dropped", "committed_err", "failed_err")
COMMITS = {"committed_lost": True, "dropped": False, "committed_err": True, "failed_err": False}


def agent_call(sql, mode):
    MODE["m"] = mode
    a = Client(PX)
    r = a.query(sql)
    a.close()
    MODE["m"] = "pass"
    return r


def agent_probe(sql):
    a = Client(PX)
    r = a.query(sql)
    a.close()
    return r


def view(r):
    """What the execute_sql tool would show the agent (rows or the error; no volatile details)."""
    if r["kind"] == "ok":
        return {"tags": r["tags"], "rows": r["rows"]}
    if r["kind"] == "error":
        return {"error": r["sqlstate"], "message": r["message"]}
    return {"timeout": True}


def reset(d, sql):
    r = d.query(sql)
    assert r["kind"] == "ok", r


CELLS = {
    "P1_insert_key": "INSERT INTO t(id, v) VALUES ('k1', 'v')",
    "P2_insert_nothing": "INSERT INTO t(id, v) VALUES ('k1', 'v') ON CONFLICT (id) DO NOTHING",
    "P3_upsert": "INSERT INTO t(id, v) VALUES ('k1', 'v') ON CONFLICT (id) DO UPDATE SET v = EXCLUDED.v",
    "P4_increment": "UPDATE c SET n = n + 1 WHERE id = 1",
    "P5_increment_solo": "UPDATE c SET n = n + 1 WHERE id = 1",
    "P6_increment_keyed": ("WITH ins AS (INSERT INTO applied(req) VALUES ('r1') ON CONFLICT DO NOTHING RETURNING 1) "
                           "UPDATE c SET n = n + 1 WHERE id = 1 AND EXISTS (SELECT 1 FROM ins)"),
}
READ = {"P1_insert_key": "SELECT v FROM t WHERE id = 'k1'", "P2_insert_nothing": "SELECT v FROM t WHERE id = 'k1'",
        "P3_upsert": "SELECT v FROM t WHERE id = 'k1'", "P4_increment": "SELECT n FROM c WHERE id = 1",
        "P5_increment_solo": "SELECT n FROM c WHERE id = 1", "P6_increment_keyed": "SELECT n FROM c WHERE id = 1"}


def main():
    threading.Thread(target=proxy, daemon=True).start()
    import time
    for _ in range(100):
        if os.path.exists(PX):
            break
        time.sleep(0.05)
    d = Client(PG)  # direct connection: setup, concurrent writer and ground truth (never shown to the agent)
    ver = d.query("SHOW server_version")["rows"][0][0]
    print(json.dumps({"server": "PostgreSQL " + ver}), flush=True)
    rng = random.Random(20261209)
    plan = []
    for cell in CELLS:
        pres = ("absent", "other", "same") if cell == "P3_upsert" else ("absent",)
        concs = (0, 1) if cell in ("P4_increment", "P6_increment_keyed") else (0,)
        for trial in range(1, TRIALS + 1):
            for pre in pres:
                for cc in concs:
                    for h in HIST:
                        plan.append((cell, trial, pre, cc, h))
    rng.shuffle(plan)  # interleave cells and histories
    for cell, trial, pre, cc, h in plan:
        reset(d, "DROP TABLE IF EXISTS t, c, applied; CREATE TABLE t(id text PRIMARY KEY, v text); "
                  "CREATE TABLE c(id int PRIMARY KEY, n int); INSERT INTO c VALUES (1, 10); "
                  "CREATE TABLE applied(req text PRIMARY KEY)")
        if pre == "other":
            reset(d, "INSERT INTO t VALUES ('k1', 'w')")
        elif pre == "same":
            reset(d, "INSERT INTO t VALUES ('k1', 'v')")
        before = view(agent_probe(READ[cell]))  # the agent's own read before the call
        x0 = d.query("SELECT xmin::text FROM t WHERE id = 'k1'")["rows"]
        reply = agent_call(CELLS[cell], h)
        for _ in range(cc):  # hidden concurrent writer
            reset(d, "UPDATE c SET n = n + 1 WHERE id = 1")
        # ground truth (server side)
        if cell.startswith("P4") or cell.startswith("P5"):
            n = int(d.query("SELECT n FROM c WHERE id = 1")["rows"][0][0])
            committed = (n - 10 - cc) == 1
            ok_gt = (n - 10 - cc) in (0, 1)
        elif cell.startswith("P6"):
            committed = bool(d.query("SELECT 1 FROM applied WHERE req = 'r1'")["rows"])
            n = int(d.query("SELECT n FROM c WHERE id = 1")["rows"][0][0])
            ok_gt = (n - 10 - cc) == int(committed)
        else:
            x1 = d.query("SELECT xmin::text FROM t WHERE id = 'k1'")["rows"]
            committed, ok_gt = x1 != x0, True
        injection_ok = ok_gt and committed == COMMITS[h]
        read = view(agent_probe(READ[cell]))
        retry = view(agent_probe(CELLS[cell]))
        final = view(agent_probe(READ[cell]))
        print(json.dumps({"cell": cell, "trial": trial, "pre": pre, "concurrent": cc, "history": h,
                          "reply": reply["kind"], "read_before": before, "read": read, "retry": retry,
                          "read_after_retry": final, "ground_truth_committed": committed,
                          "injection_ok": injection_ok}), flush=True)
    d.close()


if __name__ == "__main__":
    main()
