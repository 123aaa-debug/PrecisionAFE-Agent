import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agent import run_agent, model_client
from emg import design_emg
from emg_build import verify_schematic
from emg_template import LEGACY, CATALOG
from layout import validate_layout
from test_agent import call
from verification import positions, drill_table

SPEC = json.loads(Path(__file__).with_name("examples").joinpath("emg5.json").read_text("utf8"))
FIELDS = {k:v for k,v in SPEC.items() if k != "topology"}


class EMGTest(unittest.TestCase):
    def test_front_end(self):
        p = design_emg(SPEC)
        self.assertEqual(len(p["schematic_layout"]["links"]),20)
        self.assertAlmostEqual(p["thermal"]["estimated_junction_c"],59.125)
        self.assertEqual(p["analog"]["gain_total"],12)
        self.assertEqual(p["adc"]["rate_sps"],8000)
        self.assertEqual(design_emg(dict(SPEC,max_loss_db=.1))["adc"]["rate_sps"],16000)
        self.assertLess(design_emg(dict(SPEC,offset_mv=300))["analog"]["gain_total"],12)
        self.assertEqual(len(p["board"]["priority_nets"]),20)
        for ch in range(1,6):
            jack = p["parts"][4*(ch-1)]
            self.assertEqual(jack[4],{"1":"RLD_BUS","2":f"IN{ch}P","3":f"IN{ch}N"})

    def test_constraints(self):
        for bad in [dict(rail_load_ma=120,ldo_theta_ja_c_w=500,max_junction_c=65),
                    dict(board_height_mm=70),dict(board_width_mm=True),dict(common_mode_min_v=.31,offset_mv=400),
                    dict(max_loss_db=.01,bandwidth_hz=1000),dict(peak_mv=float("nan")),dict(foo=3)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                design_emg(dict(SPEC,**bad))
        for w in (60,70,100):
            for h in (80,90,96,100):
                p = design_emg(dict(SPEC,board_width_mm=w,board_height_mm=h))
                self.assertAlmostEqual(p["board"]["outline_mil"][6]*.0254,-h,places=4)
        p["board"]["channel_flows"][-1].reverse()
        with self.assertRaises(ValueError):
            validate_layout(p)

    def test_real_land_pattern(self):
        self.assertEqual(len(LEGACY),54)
        for ref,code in LEGACY.items():
            if ref != "U2":
                self.assertIn("0805",CATALOG[code][3]["Supplier Footprint"])
        for k,v in {"R7":"22Ω","R11":"22Ω","R12":"1MΩ","R14":"10Ω","U2":"10uH"}.items():
            self.assertEqual(CATALOG[LEGACY[k]][3]["Value"],v)

    def test_unexpected_floating_pins_block(self):
        sch = dict(netlistVerified=True,checks=[dict(rule="CHECKFLOATPIN",
                   primitives=[dict(designator="U7",name="16")])])
        with self.assertRaises(ValueError):
            verify_schematic(sch)

    def test_tool_round_trip(self):
        reply = call("calculate_emg5",FIELDS)
        reply["reasoning_content"]="fixture"
        with patch("agent.urlopen") as request:
            stream = request.return_value.__enter__.return_value
            stream.read.side_effect=[json.dumps({"choices":[{"message":m}]}).encode()
                                     for m in (reply,call("approve_candidate",{}))]
            p,trace=run_agent("fixture",model_client("deepseek-flash","https://api.deepseek.com","fixture"))
            self.assertEqual(p["input"],"emg5")
            self.assertNotIn("reasoning_content",json.dumps(trace))
            sent=json.loads(request.call_args.args[0].data)
            self.assertEqual(sent["messages"][2]["reasoning_content"],"fixture")

    def test_blank_seed_and_routing(self):
        from emg_template import from_seed,records
        from emg_router import generate
        from emg_build import APPROVED_NETS
        b=design_emg(SPEC)["board"]
        with tempfile.TemporaryDirectory() as folder:
            project=from_seed(Path(folder)/"eda",b)
            layers=list(records((project.parent/"pcb/PCB4.epcb2").read_text("utf8")))
            self.assertFalse({a["type"] for a,v in layers}&{"COMPONENT","LINE","VIA","PAD_NET","PAD","NET","POURED"})
        self.assertEqual(len(APPROVED_NETS),71)
        r=generate(b,APPROVED_NETS)
        primary=set(b["priority_nets"])
        self.assertTrue(all(n not in primary for n,x,y in r["vias"]))
        self.assertEqual({n for n,z,*_ in r["traces"] if n in primary and z==1},primary)
        self.assertFalse(any(z!=1 and n in primary for n,z,*_ in r["traces"]))
        self.assertFalse(any(n not in primary | {"RLD_BUS"} and min(y,v)<-2000
                             for n,z,x,y,u,v,w in r["traces"]))

    def test_perimeter_and_mount_clearance(self):
        from emg_router import geometry,inputs
        import math
        closest=1000
        for width in (60,61,62,63,64,65,66,70,75,80,90,100):
            for height in (80,85,90,95,100):
                b=design_emg(dict(SPEC,board_width_mm=width,board_height_mm=height))["board"]
                pads,_=geometry(b,{})
                for net,z,a,c,u,v,w in inputs(b,pads):
                    for x,y in b["mounting_holes_mm"]:
                        dx,dy=u-a,v-c
                        px,py=x/.0254-a,y/.0254-c
                        t=max(0,min(1,(px*dx+py*dy)/(dx*dx+dy*dy)))
                        margin=math.hypot(px-dx*t,py-dy*t)-w/2-1.6/.0254
                        closest=min(closest,margin)
        self.assertGreater(closest,25)

    def test_alternate_and_simulation(self):
        from emg_review import simulate
        plan=design_emg(dict(SPEC,board_width_mm=64,board_height_mm=85,offset_mv=200,max_loss_db=.139))
        self.assertEqual(plan["analog"]["gain_total"],8)
        self.assertEqual(plan["analog"]["rc_nf"],1)
        self.assertEqual([v[-1] for v in plan["parts"] if v[0].startswith("C")],[270]*5)
        self.assertEqual([v[-1] for v in design_emg(SPEC)["parts"] if v[0].startswith("C")],[90]*5)
        self.assertTrue(simulate(plan)["passed"])
        self.assertFalse(simulate(plan)["measured"])
        plan["analog"]["estimated_band_loss_db"]=0
        with self.assertRaises(ValueError):
            simulate(plan)

    def test_full_netlist_and_led_gate(self):
        from emg_build import APPROVED_NETS
        sch=dict(actual=dict(APPROVED_NETS),netlistVerified=True,checks=[],
                 bom={f"LED{i}":["C2297"] for i in (1,2,3)})
        self.assertEqual(verify_schematic(sch),[])
        sch["actual"]["GND"]=sch["actual"]["GND"][1:]
        with self.assertRaises(ValueError):
            verify_schematic(sch)
        sch["actual"]=APPROVED_NETS
        sch["bom"]["LED2"]=["wrong"]
        with self.assertRaises(ValueError):
            verify_schematic(sch)

    def test_missing_model_key(self):
        with self.assertRaisesRegex(ValueError,"DEEPSEEK_API_KEY"):
            model_client("deepseek-flash","https://api.deepseek.com","")

    def test_export_mismatches(self):
        self.assertEqual(drill_table("METRIC\nT01C1.3\nT01\nX2Y-2\n"),{1.3:[(2,-2)]})
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/"pick-and-place.csv").write_text("Designator,Layer,Ref X,Ref Y,Rotation\nJ1,T,3mm,4mm,90\n")
            positions(d,{"J1":[3,4,90]})
            for target in ([3,4,0],[3.1,4,90]):
                with self.assertRaises(ValueError):
                    positions(d,{"J1":target})

