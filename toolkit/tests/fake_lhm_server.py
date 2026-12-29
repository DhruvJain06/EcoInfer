"""Fake LibreHardwareMonitor web server: same JSON shape as /data.json, updates every INTERVAL s with the
AVERAGE power over that interval (like LHM), comma decimals ('12,5 W'). Power = 2 W idle + /tmp/ecoinfer_busy."""
import json, sys, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
PORT, INTERVAL = int(sys.argv[1]), float(sys.argv[2])
state = {"pkg": 2.0, "cores": 0.6, "temp": 45.0}
def sampler():
    while True:
        vals, t_end = [], time.time() + INTERVAL
        while time.time() < t_end:
            try: vals.append(float(open("/tmp/ecoinfer_busy").read()))
            except (OSError, ValueError): vals.append(0.0)
            time.sleep(0.005)
        busy = sum(vals) / len(vals)
        state.update(pkg=2.0 + busy, cores=0.6 + 0.85 * busy, temp=state["temp"] + ((45 + 3 * busy) - state["temp"]) * 0.2)
threading.Thread(target=sampler, daemon=True).start()
c = lambda v, u: f"{v:.1f} {u}".replace(".", ",")
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        tree = {"id": 0, "Text": "Sensor", "Children": [{"Text": "DESKTOP-7RTPUCC", "Children": [
            {"Text": "12th Gen Intel Core i5-1235U", "Children": [
                {"Text": "Powers", "Children": [{"Text": "CPU Package", "Value": c(state["pkg"], "W")},
                                                {"Text": "CPU Cores", "Value": c(state["cores"], "W")}]},
                {"Text": "Clocks", "Children": [{"Text": "Bus Speed", "Value": c(100, "MHz")},
                                                {"Text": "P-Core #1", "Value": c(1300, "MHz")},
                                                {"Text": "E-Core #1", "Value": c(900, "MHz")}]},
                {"Text": "Temperatures", "Children": [{"Text": "CPU Package", "Value": c(state["temp"], "°C")}]}]}]}]}
        body = json.dumps(tree).encode(); self.send_response(200); self.send_header("Content-Type", "application/json")
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
HTTPServer(("127.0.0.1", PORT), H).serve_forever()
