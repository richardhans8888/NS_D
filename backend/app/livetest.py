"""bash livetest.sh -> pulls every live feed once, measures carbon, writes outputs/live-test.json"""
import json
import time

from . import config, ee_client, live

print("\nNusaCarbon live feed test\n" + "-" * 30)
st = ee_client.init()
print(" Earth Engine:", "connected" if st["ok"] else f"NOT connected ({st['error'][:120]})")
t0 = time.time()
d = live.build("indonesia")
for s in d["sources"]:
    print(f" {'✓' if s['ok'] else '✗'} {s['name']:<20} {s.get('count', 0):>3} events  {s.get('error', '')[:150]}")
sm = d["summary"]
print(f"\n {sm['events']} events · {sm['co2e_exposed_t']:,} tCO2e exposed · hotspots 72h: {sm['hotspots_72h']} · {time.time() - t0:.0f}s")
for e in d["events"][:8]:
    print(f"   [{e['type']:<10}] {e['title'][:34]:<34} {e.get('place', '')[:34]:<34} {e.get('co2e_t', '—'):>12} tCO2e")
print(" layers:", ", ".join(k for k in d["layers"]))
(config.OUTPUT_DIR / "live-test.json").write_text(json.dumps(d, indent=2))
print(f"\nSaved -> {config.OUTPUT_DIR / 'live-test.json'}")
