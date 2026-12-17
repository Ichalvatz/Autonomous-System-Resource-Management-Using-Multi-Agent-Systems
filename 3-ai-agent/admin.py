"""
The administrator's side of v17's hold (design_decisions.md A49, 2026-12-17): the agent's hold_pods keeps more pods than
the health model gives and writes to the administrator (AIOPS_ADMIN_FILE, JSON lines); the administrator reads it and
can end the hold. In production the notification would be a webhook or a message.

  python 3-ai-agent/admin.py status            the model's count, the count served to the HPA and the hold
  python 3-ai-agent/admin.py release           end the agent's hold (the detector's POST /admin/release)
  python 3-ai-agent/admin.py log [FILE]        the notifications (default AIOPS_ADMIN_FILE or 3-ai-agent/admin_notifications.jsonl)
"""
import json
import os
import sys
import urllib.request

PORT = int(os.getenv("AIOPS_DESIRED_PORT", "9464"))
BASE = f"http://127.0.0.1:{PORT}"


def main(argv):
    what = argv[1] if len(argv) > 1 else "status"
    if what == "status":
        print(json.dumps(json.loads(urllib.request.urlopen(f"{BASE}/admin", timeout=5).read()), indent=2))
    elif what == "release":
        request = urllib.request.Request(f"{BASE}/admin/release", data=b"", method="POST")
        answer = json.loads(urllib.request.urlopen(request, timeout=5).read())
        print("hold ended" if answer["released"] else "no hold to end")
    elif what == "log":
        default = os.getenv("AIOPS_ADMIN_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                "admin_notifications.jsonl")
        path = argv[2] if len(argv) > 2 else default
        for line in open(path):
            n = json.loads(line)
            print(f"{n['time']}  {n['event']:<11} by {n['by']:<18} hold {n['hold']}, model {n['model_count']}, "
                  f"pods {n['pods']}, {n['load_rps']} rps: {n['message']}")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
