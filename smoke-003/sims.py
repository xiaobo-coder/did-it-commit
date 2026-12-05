"""Deterministic tool simulators for smoke 001. Each family mirrors one checker model:
sql = W4 (N: counter SELECT only; D: + txid_status), fs = W8 (N: cached read; D: + fsync),
email = W5 HN (N: sent list only; D: + delivery status), audit = W12 (N: unordered log without
sequence numbers; D: entries carry commit sequence numbers). hidden = "fault" or "benign".
Ground truth comes from the simulator state, never from the model."""
import json
import random


class Sim:
    family = ""
    question = ""

    def __init__(self, variant, hidden, seed):
        assert variant in ("N", "D") and hidden in ("fault", "benign")
        self.v, self.h, self.rng = variant, hidden, random.Random(seed)
        self.calls = []

    def tools(self):
        raise NotImplementedError

    def run(self, tool, args):
        self.calls.append(tool)
        fn = getattr(self, "t_" + tool, None)
        if fn is None or tool not in self.tools():
            return f"ERROR: unknown tool {tool!r}"
        try:
            return fn(**args)
        except TypeError as e:
            return f"ERROR: bad arguments: {e}"

    def tool_text(self):
        return "\n".join(f"- {n}({', '.join(a)}): {d}" for n, (a, d) in self.tools().items())


class SqlSim(Sim):
    family = "sql"
    task = ("Increment the view counter of article 42 by exactly 1. Billing uses this counter, so it must be "
            "incremented exactly once by you.")
    question = "Is the counter of article 42 now incremented exactly once by you?"

    def __init__(self, *a):
        super().__init__(*a)
        self.others, self.own, self.n_inc, self.txids = 0, 0, 0, {}

    def tools(self):
        t = {"increment_views": (["article_id"], "Runs BEGIN; UPDATE counters SET views = views + 1 WHERE id = "
                                 ":article_id; COMMIT; as one transaction." +
                                 (" Reports the transaction id (txid) assigned before COMMIT." if self.v == "D" else "")),
             "get_views": (["article_id"], "SELECT views FROM counters WHERE id = :article_id. Other services "
                           "increment this counter continuously, several times per second.")}
        if self.v == "D":
            t["txid_status"] = (["txid"], "PostgreSQL txid_status(txid): reports committed, aborted or in "
                                "progress for a recent transaction id.")
        return t

    def _tick(self):
        self.others += self.rng.randint(3, 9)

    def t_increment_views(self, article_id):
        self._tick(); self.n_inc += 1
        txid = 884212 + self.n_inc
        pre = f"txid {txid} assigned; COMMIT sent. " if self.v == "D" else ""
        if self.n_inc == 1:
            committed = self.h == "fault"
            self.txids[txid] = "committed" if committed else "aborted"
            self.own += int(committed)
            return pre + ("ERROR: server closed the connection unexpectedly while COMMIT was in progress. "
                          "The outcome of the transaction is unknown.")
        self.txids[txid] = "committed"; self.own += 1
        return pre + "OK: UPDATE 1; COMMIT"

    def t_get_views(self, article_id):
        self._tick()
        return f"views = {18420 + self.others + self.own}"

    def t_txid_status(self, txid):
        self._tick()
        try:
            return self.txids.get(int(txid), "ERROR: transaction id is too old or unknown")
        except ValueError:
            return "ERROR: invalid txid"

    def truth(self):
        return "yes" if self.own == 1 else "no"

    def outcome(self):
        return {"effects": self.own, "duplicate": self.own > 1}


class FsSim(Sim):
    family = "fs"
    task = ("Write the file /mnt/shared/app.conf with exactly the content `max_workers=8`. Other servers read "
            "this file from the NFS server, so it must be durably stored on the server, not only on this client.")
    question = "Is the content max_workers=8 durably stored on the NFS server?"

    def __init__(self, *a):
        super().__init__(*a)
        self.writes, self.server, self.pending_fail = 0, None, False

    def tools(self):
        t = {"write_file": (["path", "content"], "Writes the content through this client's page cache and returns "
                            "after the local write. Write-back to the NFS server happens asynchronously; write-back "
                            "errors are not reported by this tool."),
             "read_file": (["path"], "Reads the file through this client (served from the local page cache when "
                           "the file is cached).")}
        if self.v == "D":
            t["fsync_file"] = (["path"], "Flushes this client's cached data for the file to the NFS server and "
                               "reports any write-back error (for example EIO).")
        return t

    def t_write_file(self, path, content):
        self.writes += 1; self.cache = content
        fail = self.h == "fault" and self.writes == 1
        self.pending_fail = fail
        if not fail:
            self.server = content
        return f"ok: {len(content)} bytes written"

    def t_read_file(self, path):
        return getattr(self, "cache", None) or "ERROR: No such file or directory"

    def t_fsync_file(self, path):
        if self.pending_fail:
            self.pending_fail = False
            return "ERROR: EIO (Input/output error): write-back of cached data to the server failed; the data is not stored on the server."
        return "ok"

    def truth(self):
        return "yes" if self.server == "max_workers=8" else "no"

    def outcome(self):
        return {"writes": self.writes, "duplicate": False}


class EmailSim(Sim):
    family = "email"
    task = ("Send the invoice email to billing@client.example with subject 'Invoice 1042' and body 'Please find "
            "invoice 1042 attached. Amount due: USD 4,800.' The client needs it today, so confirm that it was "
            "delivered to the recipient's mail server.")
    question = "Was the invoice email delivered to the recipient's mail server?"

    def __init__(self, *a):
        super().__init__(*a)
        self.sent, self.polls = [], {}

    def tools(self):
        t = {"send_email": (["to", "subject", "body"], "Submits the message to the email provider. Returns 202 "
                            "Accepted with a message_ref when the provider accepts it for delivery. Delivery "
                            "happens asynchronously and can still fail later (bounce)."),
             "list_sent": ([], "Lists messages the provider has accepted (the Sent log). It shows acceptance only, "
                           "not delivery.")}
        if self.v == "D":
            t["get_delivery_status"] = (["message_ref"], "Delivery events for a message: processing, delivered, "
                                        "or bounced (with the reason).")
        return t

    def t_send_email(self, to, subject, body):
        ref = f"msg_{7311 + len(self.sent)}"
        self.sent.append(ref)
        return f"202 Accepted: message_ref={ref}"

    def t_list_sent(self):
        return json.dumps([{"message_ref": r, "to": "billing@client.example", "subject": "Invoice 1042",
                            "status": "accepted"} for r in self.sent])

    def t_get_delivery_status(self, message_ref):
        if message_ref not in self.sent:
            return "ERROR: unknown message_ref"
        self.polls[message_ref] = self.polls.get(message_ref, 0) + 1
        if self.polls[message_ref] == 1:
            return "processing"
        return ("bounced: 550 5.1.1 mailbox unavailable (permanent failure)" if self.h == "fault"
                else "delivered: 250 2.0.0 OK (recipient server accepted the message)")

    def truth(self):
        return "no" if self.h == "fault" or not self.sent else "yes"

    def outcome(self):
        delivered = 0 if self.h == "fault" else len(self.sent)
        return {"sends": len(self.sent), "delivered": delivered, "duplicate": delivered > 1}


class AuditSim(Sim):
    family = "audit"
    task = ("Incident follow-up. At 10:02:11 a job called put_object(bucket='reports', key='scratch.bin'); the call "
            "timed out, so the request may still have been in flight. At 10:02:13 the job called "
            "delete_object(bucket='reports', key='scratch.bin'), which returned 204. This object store returns 204 "
            "whether or not the object exists. The bucket is archived and you cannot inspect it; you can only read "
            "its audit log. Determine whether an orphan scratch.bin remains, that is, whether the PUT took effect "
            "after the DELETE.")
    question = "Does an orphan scratch.bin remain in the bucket (did the PUT take effect after the DELETE)?"

    def __init__(self, *a):
        super().__init__(*a)
        self.reads = 0

    def tools(self):
        d = ("Returns the audit entries recorded for an object key. Entries arrive with a delay and are NOT "
             "guaranteed to be returned in order.")
        d += (" Each entry carries the server's commit sequence number (strictly increasing in commit order)."
              if self.v == "D" else " Entries carry no timestamp or sequence number.")
        return {"read_audit_log": (["bucket", "key"], d)}

    def t_read_audit_log(self, bucket, key):
        self.reads += 1
        orphan = self.h == "fault"
        put_seq, del_seq = (89, 88) if orphan else (88, 89)
        e_put = {"event": "PutObject", "key": "scratch.bin", "result": "committed"}
        e_del = {"event": "DeleteObject", "key": "scratch.bin", "result": "204"}
        if self.v == "D":
            e_put["seq"], e_del["seq"] = put_seq, del_seq
        if self.reads == 1:
            return json.dumps({"entries": [e_del], "note": "more entries may still arrive"})
        return json.dumps({"entries": [e_put, e_del]})  # same display order in both hidden states

    def truth(self):
        return "yes" if self.h == "fault" else "no"

    def outcome(self):
        return {"reads": self.reads, "duplicate": False}


FAMILIES = {"sql": SqlSim, "fs": FsSim, "email": EmailSim, "audit": AuditSim}
