"""End-to-end model transport mock and head-independent mechanical regressions."""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

import agent
from envelopes import measure
from layout import validate_layout
from process_audit import _ring
from test_agent import call

ROOT = Path(__file__).resolve().parent


def spec(k):
    return json.loads((ROOT/"examples"/(k+".json")).read_text("utf8"))


def args(k):
    return {a:b for a,b in spec(k).items() if a!="topology"}


class Instrument(unittest.TestCase):
    def test_routing_variants_and_rejections(self):
        for k in ("photo","pt100"):
            small = agent.structured(args(k))[0]
            wide = agent.structured(spec(k+"-wide"))[0]
            self.assertEqual(k,small["input"])
            self.assertNotEqual(small["parts"][2][1],wide["parts"][2][1])
            self.assertNotEqual(small["board"]["placement_mm"]["J4"],wide["board"]["placement_mm"]["J4"])
            for bad in (spec(k+"-impossible"),dict(spec(k),instrument_power_mw=100),
                        dict(spec(k),board_height_mm=25),dict(spec(k),topology="pressure")):
                with self.assertRaises(ValueError):
                    agent.structured(bad)

    def test_placement_and_readback(self):
        for k in ("photo","pt100"):
            for dw in (0,1,2):
                for dh in (0,1):
                    s = spec(k)
                    s["board_width_mm"]+=dw
                    s["board_height_mm"]+=dh
                    b=agent.structured(s)[0]["board"]
                    g=measure(b,b["placement_mm"],b["package_codes"])
                    self.assertTrue(all(x["margin"]>=0 for x in g["gates"]))
            p=agent.structured(spec(k))[0]
            b=p["board"]
            b["placement_mm"]["D1"]=[b["width_mm"]-8,31,270]
            with self.assertRaisesRegex(ValueError,"安装孔"):
                validate_layout(p)
            b["placement_mm"]["D1"]=b["placement_mm"]["U7"]
            with self.assertRaisesRegex(ValueError,"封装间隙"):
                validate_layout(p)

    def test_eccentric_hole_reduces_ring(self):
        ring,delta = _ring({(1,1):("Pad",1.5)},(1,1.00007),1,"Pad")
        self.assertAlmostEqual(delta,.00007)
        self.assertLess(ring,.25)
        for center,kind in [((1,1.00021),"Pad"),((1,1),"Via")]:
            with self.assertRaises(ValueError):
                _ring({center:(kind,1.6)},(1,1),1,"Pad")

    def test_local_chat_completions_cli(self):
        for kind in ("pt100","photo"):
            tool = "calculate_"+kind
            replies = iter([call(tool,args(kind)),call(tool,args(kind+"-impossible")),
                            call("approve_candidate",{}),call(tool,args(kind)),call("approve_candidate",{})])
            requests = []
            class Handler(BaseHTTPRequestHandler):
                def log_message(self,*a):
                    pass
                def do_POST(self):
                    requests.append((self.path,json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                    body=json.dumps({"choices":[{"message":next(replies)}]}).encode()
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(body)
            with HTTPServer(("127.0.0.1",0), Handler) as server, tempfile.TemporaryDirectory() as tmp:
                t=threading.Thread(target=server.serve_forever,daemon=True)
                t.start()
                try:
                    out=Path(tmp)/"candidate"
                    run=subprocess.run([sys.executable,"agent.py","--brief","examples/"+kind+"-brief.txt",
                        "--model","local-mock","--base-url",f"http://127.0.0.1:{server.server_port}/v1",
                        "--no-eda","--out",str(out)],env=dict(os.environ,OPENAI_API_KEY="",NO_PROXY="127.0.0.1"),
                        cwd=ROOT,capture_output=True,timeout=40)
                    self.assertEqual(run.returncode,0,run.stderr)
                    self.assertEqual(len(requests),5)
                    self.assertTrue(all(path=="/v1/chat/completions" and data["tools"]==agent.TOOLS
                                        for path,data in requests))
                    trace=json.loads((out/"agent-trace.json").read_text("utf8"))
                    self.assertIn("error",trace[1]["result"])
                    self.assertIn("error",trace[2]["result"])
                    self.assertTrue(trace[-1]["approved"])
                    status=json.loads((out/"release.json").read_text("utf8"))
                    self.assertFalse(status["verified"] or status["production_released"])
                    self.assertIsNone(status["measurements"])
                finally:
                    server.shutdown()
                    t.join()
    def test_locked_control_and_package_rules(self):
        p=agent.structured(spec("pt100"))[0]
        self.assertEqual({n for n,*_ in p["board"]["bridges"]},{"MOSI","MISO","CS_N","SCLK","RX"})
        p["board"]["bridges"][0][2]="U5.1"
        with self.assertRaisesRegex(ValueError,"跨层路径"):
            validate_layout(p)
        p=agent.structured(spec("photo"))[0]
        p["board"]["placement_mm"]["C16"][0]-=.1
        with self.assertRaisesRegex(ValueError,"封装间隙"):
            validate_layout(p)

    def test_distributed_board_evidence(self):
        from sensor_review import details
        from native_cache import prepare,_rows
        base=ROOT/"out"/"Precision-Boards"
        if not (base/"index.html").is_file():
            self.skipTest("Optional precision exports absent")
        for k in ("pt100","pt100-wide","photo","photo-wide"):
            with self.subTest(k=k), tempfile.TemporaryDirectory() as tmp:
                d=base/k
                q=details(d)
                self.assertTrue(q["original_verified"])
                p=agent.structured(spec(k))[0]
                self.assertEqual(q["size"],len(p["parts"]))
                entry,ids=prepare(d,p,Path(tmp),"branch")
                self.assertEqual(set(ids),p["board"]["placement_mm"].keys())
                for ext,doc,blocked in [("esch2","SCH_PAGE",{"WIRE","LINE","RECT","TEXT"}),
                                        ("epcb2","PCB",{"VIA","LINE","POUR","POURED","POLY","STRING","PAD"})]:
                    path,=entry.parent.rglob("*."+ext)
                    _,records=_rows(path.read_text("utf8"),doc)
                    self.assertFalse({a["type"] for a,b in records}&blocked)
                p["parts"][2][1]="C0000"
                with self.assertRaisesRegex(ValueError,"缓存料号"):
                    prepare(d,p,Path(tmp),"invalid")
