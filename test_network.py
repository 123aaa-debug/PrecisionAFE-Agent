"""General synthesis tests. No editor or external model is required."""
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import agent
from compact import audit_layout
from layout import validate_layout
import network
from sensor_build import _verify_passives
from test_agent import call


def fixture(case="network"):
    return json.loads((Path(__file__).parent/"examples"/(case+".json")).read_text("utf8"))


class NetworkTest(unittest.TestCase):
    def test_unknown_brief_uses_composition_and_rejects_stale_candidate(self):
        args = fixture()
        for k in ("name","topology"):
            del args[k]
        reply = iter([call("calculate_network",args),
                      call("calculate_network",dict(args,max_hotspot_c=50.001)),
                      call("approve_candidate",{}),
                      call("calculate_network",args),call("approve_candidate",{})])
        plan, trace = agent.run_agent("低压模拟电平监测，输出至外接记录仪",lambda messages: next(reply))
        self.assertIn("error",trace[1]["result"])
        self.assertIn("error",trace[2]["result"])
        self.assertTrue(trace[-1]["approved"])
        self.assertGreater(trace[0]["result"]["search"]["evaluated"],100)
        self.assertEqual(plan["input"],"network")
        schema = next(x["function"] for x in agent.TOOLS if x["function"]["name"]=="calculate_network")
        self.assertEqual(schema["parameters"]["properties"]["targets"]["items"]["type"],"object")
        self.assertNotIn("adc",plan)
        self.assertEqual(plan["analog"]["chain"],"RrRc")
        self.assertEqual(plan["board"]["signal_flow"],["J1","R1","R3","J2"])
        self.assertEqual([a for a,b,c in plan["schematic_layout"]["links"]],["IN","N1","OUT"])
        self.assertEqual(plan["board"]["top_tracks"],plan["schematic_layout"]["links"])
        validate_layout(plan)

    def test_transfer_with_interstage_loading(self):
        s = fixture()
        f = 50
        gains, gates = network.simulate(s,"RrRc",np.array([[10000.,10000.,1000.,1e-6]]),
                                        np.array([0,0,f,2000]))
        z = 1/(1/s["load_ohm"] + 2j*math.pi*f*1e-6)
        z1 = 1/(1/10000+1/(1000+z))
        gain = z1/(10000+s["source_ohm"]+z1)*z/(1000+z)
        self.assertAlmostEqual(gains[0,2],abs(gain))
        self.assertGreater(gates[-2][1][0],0)

    def test_synthesis_of_active_and_norton_and_ac_coupled_front_ends(self):
        a = network.design(fixture("network-active"))
        self.assertEqual(a["analog"]["chain"],"RcA")
        self.assertAlmostEqual(a["analog"]["nominal_gain"][0],2)
        self.assertIn("FB2",a["board"]["priority_nets"])
        self.assertTrue(a["board"]["keepaway_mm"])
        self.assertTrue(any("U1.5" in pair for pair in a["board"]["pad_proximity"]))
        self.assertAlmostEqual(a["thermal"]["hotspot_c"],45+.4*a["thermal"]["board_mw"])
        s = dict(fixture(),drive="current",source_ohm=1e7,bias=0,amplitude=.0001,
                 max_input_v=1.2,max_output_v=1.2,targets=[
                     dict(hz=0,min_gain=9500,max_gain=10500),dict(hz=10000,min_gain=0,max_gain=1000)])
        current = network.design(s)
        self.assertEqual(current["analog"]["unit"],"Ω")
        self.assertAlmostEqual(current["analog"]["nominal_gain"][0],
            (1/(1/10000+1/1e6))*1e7/(1e7+1000+1/(1/10000+1/1e6)))
        ac = network.design(dict(s,drive="voltage",source_ohm=50,amplitude=1,targets=[
            dict(hz=0,min_gain=0,max_gain=.01),dict(hz=100,min_gain=.8,max_gain=1.1)]))
        self.assertIn("C",ac["analog"]["chain"])
        self.assertEqual(ac["analog"]["nominal_gain"][0],0)

    def test_corner_rejection_and_thermal_limits(self):
        s = fixture("network-active")
        s.update(structures=["A"],targets=[dict(hz=0,min_gain=1.99,max_gain=2.01)])
        # Exactly 2x nominal with equal feedback resistors. Their independent
        # tolerance endpoints miss this tighter interval.
        with self.assertRaisesRegex(ValueError,"传输幅值"):
            network.design(s)
        for change in (dict(max_hotspot_c=45.1),dict(max_power_mw=1),dict(max_output_v=1),
                       dict(ambient_max_c=True),dict(source_ohm=math.nan),dict(theta_c_w=100),
                       dict(structures=["CA"]),dict(structures=["Bc"]),dict(structures=["AAA"]),
                       dict(structures=["r"]),dict(structures=["R;eval"]),dict(unmodeled=True),
                       dict(targets=[dict(hz=0,min_gain=1,max_gain=2,extra=True)])):
            with self.subTest(change=change),self.assertRaises(ValueError):
                agent.structured(dict(fixture("network-active"),**change))

    def test_layout_and_readback_fail_closed(self):
        p = network.design(fixture())
        b = p["board"]
        b["placement_mm"]["J1"][0] = 1
        with self.assertRaises(ValueError):
            validate_layout(p)
        b["placement_mm"]["J1"][0] = 5
        pcb = dict(placementReadback=[dict(reference=r,xMm=x,yMm=y,angle=a)
                   for r,(x,y,a) in b["placement_mm"].items()],
                   analogLengths={n:100 for n in b["priority_nets"]},padLocation={})
        for a,c,d in b["pad_proximity"]:
            pcb["padLocation"][a] = dict(x=0,y=0,net=a)
            pcb["padLocation"][c] = dict(x=10,y=0,net=a)
        self.assertTrue(audit_layout(p,pcb)["passed"])
        pcb["analogLengths"]["IN"] = 1e4
        self.assertFalse(audit_layout(p,pcb)["passed"])
        pcb["placementReadback"].pop()
        with self.assertRaises(ValueError):
            audit_layout(p,pcb)

    def test_bom_reconciliation_and_delivery_without_mcu(self):
        props = dict(Designator="C1",Value="100nF")
        sch = dict(netlist=dict(components={"id":dict(props=props)}))
        self.assertEqual(_verify_passives(sch,{"C1":1e-7}),1)
        with self.assertRaises(ValueError):
            _verify_passives(sch,{"C1":1e-6})
        with TemporaryDirectory() as folder, patch("sensor_build._firmware") as firmware:
            output = Path(folder)/"run"
            plan,trace = agent.structured(fixture())
            self.assertTrue(agent.deliver(plan,output,trace,True))
            firmware.assert_not_called()
            self.assertFalse((output/"adc-config.json").exists())
            self.assertIn("仅完成规格核算",(output/"report.html").read_text("utf8"))
            status = json.loads((output/"release.json").read_text("utf8"))
            self.assertIsNone(status["measurements"])
            self.assertFalse(status["verified"] or status["production_released"])
            with self.assertRaises(FileExistsError):
                agent.deliver(plan,output,trace,True)


    def test_load_combinations_and_band_sampling(self):
        s = fixture("network-current")
        plan = network.design(s)
        self.assertEqual(plan["spec"],s)
        self.assertEqual(len(plan["analog"]["targets"]),18)
        self.assertEqual(len(network.operating_points(s)),9)
        chosen = next(r for r in plan["search"]["structures"] if r["structure"]==plan["analog"]["chain"])
        self.assertEqual(chosen["corners_per_bom"],72)
        # A midpoint-only divider would meet this spec. Its low-load endpoint cannot.
        fixed = dict(fixture(),structures=["R"],source_ohm=0,load_ohm=1000000,
                     max_input_v=6,max_output_v=6,targets=[dict(hz=0,min_gain=.99,max_gain=1)])
        network.design(fixed)
        with self.assertRaisesRegex(ValueError,"传输幅值"):
            network.design(dict(fixed,load_ohm=[100,1999900]))
        for bad in ([20,10],[100],[],[True,2],[1,math.inf]):
            with self.assertRaises(ValueError):
                network.design(dict(s,source_ohm=bad))
        ac = network.design(fixture("network-ac"))
        self.assertEqual(ac["analog"]["chain"],"CrRc")
        self.assertEqual(ac["analog"]["nominal_gain"][0],0)

    def test_tighter_limits_change_structure_or_fail(self):
        s = fixture()
        initial = network.design(s)
        tight = network.design(dict(s,max_hotspot_c=50.5))
        self.assertNotEqual(tight["analog"]["chain"],initial["analog"]["chain"])
        self.assertLess(tight["thermal"]["hotspot_c"],50.5)
        self.assertLess(tight["thermal"]["board_mw"],initial["thermal"]["board_mw"])
        with self.assertRaisesRegex(ValueError,"板宽"):
            network.design(dict(fixture("network-active"),board_width_mm=30))
