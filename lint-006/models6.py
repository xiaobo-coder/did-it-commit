"""Model predictions for the lint-006 fault-injection cells (frozen templates and checker, imported only).
predict(features, probe) -> verdicts of HC and DROP under the static probe set {probe}, k_obs and witnesses."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in ("diag", "lint-001"):
    sys.path.insert(0, str(ROOT / p))
import lint as L  # noqa: E402
from checker import disable_labels  # noqa: E402
from run_feasibility import evaluate  # noqa: E402

READ_LABEL = {"strong": "read", "unattr": "read_unattr", "lagged": "read_lagged"}


def predict(feat, probe):
    c = {"remote": False, "retry": "none", "read": "none", "async_": None, "cached_5xx": False, **feat}
    g = L.build(c)
    present = sorted({lab for lab in g.obs.values() if lab in L.PROBES})
    want = READ_LABEL.get(c["read"]) if probe == "read" else "retry_same_key"
    if want not in present:
        return {"features": c, "probe": probe, "label": want, "available": False}
    h = disable_labels(g, set(present) - {want})
    res = evaluate(h, L.DROP)
    out = {"features": c, "probe": probe, "label": want, "available": True, "states": len(g.states())}
    for k in ("HC", "DROP"):
        v = res[k]
        out[k] = {"diagnosable": v["diagnosable"], "k_obs": v["k_obs"],
                  "shared_observation": (v["witness"] or {}).get("shared_observation")}
    out["separates"] = res["HC"]["diagnosable"] and res["DROP"]["diagnosable"]
    return out


if __name__ == "__main__":
    import json
    for f, p in (({"remote": True, "retry": "echo", "read": "strong"}, "retry"),
                 ({"remote": True, "retry": "none", "read": "unattr"}, "read"),
                 ({"remote": False, "retry": "silent", "read": "unattr"}, "retry")):
        print(json.dumps(predict(f, p)))
