"""Download Edge Impulse raw samples to JSON. Needs EI_API_KEY env var."""
import json, os, sys, urllib.request
PROJECT = 1166531
SAMPLES = {3228826115: "still", 3228826131: "2d-spin", 3228826143: "tilt",
           3228826161: "3d-spin", 3228826191: "2d-90spin"}
key = os.environ["EI_API_KEY"]
out = os.path.dirname(os.path.abspath(__file__))
for sid, name in SAMPLES.items():
    req = urllib.request.Request(
        f"https://studio.edgeimpulse.com/v1/api/{PROJECT}/raw-data/{sid}",
        headers={"x-api-key": key, "Accept": "application/json"})
    data = json.load(urllib.request.urlopen(req))
    p = data["payload"]
    with open(os.path.join(out, f"{name}.json"), "w") as f:
        json.dump({"sensors": p["sensors"], "interval_ms": p["interval_ms"], "values": p["values"]}, f)
    print(name, p["interval_ms"], "ms,", len(p["values"]), "rows,", [s["name"] + "[" + s["units"] + "]" for s in p["sensors"]])
