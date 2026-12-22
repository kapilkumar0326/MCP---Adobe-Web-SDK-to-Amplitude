import json
import os
import time
import urllib.request

key = os.environ.get("AMPLITUDE_API_KEY")
if not key:
    raise SystemExit("Set AMPLITUDE_API_KEY first (use a TEST Amplitude project).")

region = os.environ.get("AMPLITUDE_REGION", "us")
url = ("https://api.eu.amplitude.com/2/httpapi" if region == "eu"
       else "https://api2.amplitude.com/2/httpapi")

with open("output/tracking_plan.json", encoding="utf-8") as fh:
    plan = json.load(fh)

now = int(time.time() * 1000)
events = []
for i, e in enumerate(plan["events"]):
    events.append({
        "user_id": "migration-test-user",
        "device_id": "migration-test-device",
        "event_type": e["amp_event"],
        "time": now + i,
        "insert_id": f"migration-test-{now}-{i}",
        "event_properties": {p: "sample_" + p for p in e["props"]},
    })

body = json.dumps({"api_key": key, "events": events}).encode()
req = urllib.request.Request(url, data=body, method="POST",
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=30) as resp:
    print("HTTP", resp.status, resp.read().decode())
print(f"Sent {len(events)} events:", ", ".join(e["event_type"] for e in events))