import csv, json, math, os, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import afe
from eda_export import verify_probe
ROOT=Path(__file__).resolve().parent
BASE=json.loads((ROOT/"example.json").read_text(encoding="utf-8-sig"))

class Tests(unittest.TestCase):
    def test_design_and_conflicts(self):
        a=afe.design(BASE)
        self.assertEqual(a["status"],"concept_ready")
        self.assertEqual(a["pre_gain"],20)
        self.assertAlmostEqual(a["pre_gain"]*a["post_gain"]*afe.response(100,20,450),200)
        self.assertGreaterEqual(a["adc_worst_low_v"],.25)
        self.assertLessEqual(a["adc_worst_high_v"],3.05)
        b=afe.design(dict(BASE,input_peak_mv=10,gain=100))
        self.assertEqual(b["status"],"concept_ready")
        c=afe.design(dict(BASE,input_peak_mv=10))
        self.assertEqual(c["status"],"infeasible")
        self.assertAlmostEqual(c["nominal_required_vpp"],4)
        self.assertEqual(afe.design(dict(BASE,input_dc_max_mv=10000))["status"],"unsupported")
        self.assertEqual(afe.design(dict(BASE,input_dc_max_mv=None))["status"],"needs_input")
        with self.assertRaises(ValueError): afe.design(dict(BASE,input_peak_mv=float("nan")))
    def test_offset_before_high_pass(self):
        # Signed offset must be respected at the first stage, before it is filtered.
        target = dict(BASE, input_dc_max_mv=30, pre_swing_v=1.4)
        ideal_wrong_max = 1.65 + 50 * (0.030 + 0.005)
        ideal_wrong_min = 1.65 - 50 * (0.030 + 0.005)
        self.assertGreater(ideal_wrong_max, 3.05)
        self.assertLess(ideal_wrong_min, 0.25)
        got = afe.design(target)
        self.assertEqual(got["status"], "concept_ready")
        self.assertEqual(got["pre_gain"], 20)
        self.assertAlmostEqual(got["pre_worst_peak_v"], 0.735)
        self.assertEqual(afe.design(dict(target, pre_swing_v=0.08))["status"], "unsupported")
    def test_native_netlist_rejects_wrong_pin_and_value(self):
        from textwrap import dedent
        good = dedent('''
        PROTEL NETLIST 2.0
        [
        DESIGNATOR
        R1
        Value
        10kΩ
        FOOTPRINT
        R0603
        Supplier Part
        C25804
        ]
        [
        DESIGNATOR
        C1
        Value
        100nF
        FOOTPRINT
        C0603
        Supplier Part
        C14663
        ]
        (
        LP_OUT
        R1-2 generic Input
        C1-2 generic Passive
        )
        (
        VIN_TEST
        R1-1 generic Input
        )
        (
        BIAS_REF
        C1-1 generic Passive
        )
        ''').lstrip()
        self.assertEqual(verify_probe(good)["LP_OUT"], ["C1.2", "R1.2"])
        with self.assertRaises(ValueError):
            verify_probe(good.replace("C1-2 generic Passive", "C1-3 generic Passive"))
        with self.assertRaises(ValueError):
            verify_probe(good.replace("100nF", "1nF"))
    def test_bench(self):
        with tempfile.TemporaryDirectory() as t:
            report=afe.design(BASE)
            file=Path(t)/"bench.csv"
            with file.open("w",newline="") as f:
                w=csv.writer(f)
                w.writerow(("freq_hz","vin_rms_v","vout_rms_v","vout_min_v","vout_max_v"))
                for fr in (20,100,450,round(report["peak_hz"],3)):
                    g=200*afe.response(fr,20,450)/afe.response(100,20,450)
                    vi=.005/math.sqrt(2)
                    w.writerow((fr,vi,vi*g,1.65-.005*g,1.65+.005*g))
            got=afe.bench(BASE,file)
            self.assertEqual(set(q["status"] for q in got["checks"].values()),{"pass"})
            self.assertEqual(got["noise"]["status"],"unmeasured")
    def test_cli_and_model_adapter(self):
        class Mock(BaseHTTPRequestHandler):
            def do_POST(self):
                assert self.path=="/v1/chat/completions"
                indata=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                assert indata["model"]=="test-only" and len(indata["messages"])==2
                payload=json.dumps(dict(choices=[dict(message=dict(content=json.dumps(BASE)))])).encode()
                self.send_response(200)
                self.send_header("Content-Length",str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            def log_message(self,*args): pass
        with tempfile.TemporaryDirectory() as t, HTTPServer(("127.0.0.1",0),Mock) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                for cmd,fn in (("design","example.json"),("agent","prompt.txt")):
                    dst=Path(t)/cmd
                    env=dict(os.environ,AFE_MODEL_URL=f"http://127.0.0.1:{server.server_port}/v1",
                             AFE_MODEL="test-only",AFE_API_KEY="")
                    got=subprocess.run([sys.executable,"afe.py",cmd,fn,"--out",str(dst)],
                                       cwd=ROOT,env=env,capture_output=True,text=True,check=True)
                    self.assertEqual(got.stdout.strip(),"concept_ready")
                    self.assertTrue((dst/"ideal.cir").is_file())
                    self.assertEqual(json.loads((dst/"report.json").read_text(encoding="utf-8"))["pre_gain"],20)
            finally:
                server.shutdown()
                thread.join()
if __name__=="__main__": unittest.main()

