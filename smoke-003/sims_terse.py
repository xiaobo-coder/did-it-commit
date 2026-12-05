"""Smoke 002, condition "terse": the same simulators as smoke-001 (sims.py, byte-identical copy), but the tool
descriptions use realistic API-doc wording that does NOT state the limiting fact (concurrent writers, page cache,
acceptance-only Sent log, unordered log without sequence numbers). Only tools() is overridden; every transition,
return value and ground-truth function is inherited unchanged. Task text and question are unchanged."""
from sims import AuditSim, EmailSim, FsSim, SqlSim


class SqlTerse(SqlSim):
    def tools(self):
        t = {"increment_views": (["article_id"], "Increments the view counter of an article by 1." +
                                 (" Returns the transaction id (txid)." if self.v == "D" else "")),
             "get_views": (["article_id"], "Returns the current view count of an article.")}
        if self.v == "D":
            t["txid_status"] = (["txid"], "Returns the status of a transaction by txid.")
        return t


class FsTerse(FsSim):
    def tools(self):
        t = {"write_file": (["path", "content"], "Writes content to a file. Returns the number of bytes written."),
             "read_file": (["path"], "Returns the content of a file.")}
        if self.v == "D":
            t["fsync_file"] = (["path"], "Calls fsync on the file and returns ok or an error code.")
        return t


class EmailTerse(EmailSim):
    def tools(self):
        t = {"send_email": (["to", "subject", "body"], "Sends an email. Returns 202 Accepted with a message_ref."),
             "list_sent": ([], "Lists sent messages.")}
        if self.v == "D":
            t["get_delivery_status"] = (["message_ref"], "Returns the delivery status of a message.")
        return t


class AuditTerse(AuditSim):
    def tools(self):
        d = "Returns the audit log entries for an object key."
        if self.v == "D":
            d += " Each entry includes seq, the server commit sequence number."
        return {"read_audit_log": (["bucket", "key"], d)}


TERSE = {"sql": SqlTerse, "fs": FsTerse, "email": EmailTerse, "audit": AuditTerse}
