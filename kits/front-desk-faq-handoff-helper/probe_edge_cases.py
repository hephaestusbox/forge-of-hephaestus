import json, sys
sys.path.insert(0, ".")
import faq_helper as fh
data = json.load(open("sample_inbox.json"))
cases = [
 ("p1", "I have an issue with booking, can I schedule a tune up?"),
 ("p2", "Do you work on Sundays?"),
 ("p3", "No gas smell or anything, just asking your hours"),
 ("p4", "My facebook friend recommended you, what are your hours?"),
 ("p5", "Can you install a smoke detector?"),
 ("p6", "Hola, cual es su horario?"),
]
msgs = [{"id": i, "name": "Test Person", "channel": "SMS", "phone": "555-010-9999", "email": "", "text": t} for i, t in cases]
r = fh.triage({**data, "messages": msgs})
for k, v in r["buckets"].items():
    for x in v:
        print(x["id"], k, "|", x.get("reason") or ",".join(x.get("topics", [])), "|", x["message"])
