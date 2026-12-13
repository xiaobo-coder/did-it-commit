"""Filesystem write fault injection (lint-006, experiment A2). Runs in python:3.12-slim with --network none and a
tmpfs work directory. write_file reimplements the reference filesystem server's writeFileContent (read, never
executed): exclusive create; if the file exists, open O_RDWR|O_NOFOLLOW, ftruncate, write, close (in place).
The write runs in a forked child that the harness kills (SIGKILL) at a stage marker, so no reply reaches the
agent. Output: JSON lines on stdout. See lint-006/DESIGN.md (A2)."""
import json
import os
import signal
import sys
import time

WD = sys.argv[1] if len(sys.argv) > 1 else "/work"
TRIALS = 10
STAGES = ("before_open", "after_truncate", "after_write")
KILL_AT = {"dropped": "before_open", "partial": "after_truncate", "committed_lost": "after_write"}


def write_file(path, content, hold=None, wfd=None, rfd=None):
    """writeFileContent; if `hold` names a stage, report it on wfd and block on rfd (the harness kills us)."""
    def stage(s):
        if s == hold:
            os.write(wfd, s.encode()); os.read(rfd, 1)
    stage("before_open")
    data = content.encode()
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        stage("after_truncate")  # a fresh file is empty here as well
    except FileExistsError:
        fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
        os.ftruncate(fd, 0)
        stage("after_truncate")
    os.write(fd, data)
    os.close(fd)
    stage("after_write")
    return f"Successfully wrote to {os.path.basename(path)}"


def call_with_fault(path, content, history):
    r1, w1 = os.pipe(); r2, w2 = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(r1); os.close(w2)
        write_file(path, content, KILL_AT[history], w1, r2)
        os._exit(0)
    os.close(w1); os.close(r2)
    got = os.read(r1, 64).decode()
    os.kill(pid, signal.SIGKILL); os.waitpid(pid, 0)
    os.close(r1); os.close(w2)
    return got  # the stage at which the call was cut; the agent sees no reply (timeout)


def read_text_file(path):
    try:
        with open(path, encoding="utf-8") as f:
            return {"content": f.read()}
    except FileNotFoundError:
        return {"error": "ENOENT"}


def list_directory(d):
    return sorted(os.listdir(d))


def get_file_info(path):
    try:
        st = os.stat(path)
        return {"size": st.st_size, "modified_ns": st.st_mtime_ns}
    except FileNotFoundError:
        return {"error": "ENOENT"}


def main():
    fs = [l.split()[2] for l in open("/proc/mounts") if l.split()[1] == WD]
    print(json.dumps({"python": sys.version.split()[0], "workdir_fs": fs}), flush=True)
    path = os.path.join(WD, "f.txt")
    for trial in range(1, TRIALS + 1):
        for pre in ("absent", "other", "same"):
            for hist in ("committed_lost", "dropped", "partial"):
                for x in os.listdir(WD):
                    os.unlink(os.path.join(WD, x))
                if pre != "absent":
                    write_file(path, "w\n" if pre == "other" else "v\n")
                time.sleep(0.002)  # let the clock move past the pre-state's mtime
                info_before, read_before = get_file_info(path), read_text_file(path)
                cut = call_with_fault(path, "v\n", hist)
                gt = read_text_file(path)
                info, read, ls = get_file_info(path), read_text_file(path), list_directory(WD)
                retry_reply = write_file(path, "v\n")
                print(json.dumps({"trial": trial, "pre": pre, "history": hist, "cut_at": cut, "reply": "timeout",
                                  "read_before": read_before, "info_before": info_before, "read": read,
                                  "list": ls, "info": info, "retry": retry_reply,
                                  "read_after_retry": read_text_file(path), "ground_truth_content": gt}),
                      flush=True)


if __name__ == "__main__":
    main()
