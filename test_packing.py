import json
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch
from agent import structured
from layout import validate_layout
from packing import evaluate, enforce, largest_gap, readback

def load(name):
    return json.loads(Path('examples',name+'.json').read_text('utf-8-sig'))

class CompactnessTests(unittest.TestCase):
    def test_new_topology_cannot_silently_select_large_outline(self):
        plan=structured(load('eeg8-usb'))[0]
        del plan['board']['density_limits']
        with self.assertRaisesRegex(ValueError,'紧凑度约束'):
            validate_layout(plan)
        # A default added inside the calculator is not a user-specified outline.
        plan['spec']=dict(plan['spec'],board_width_mm=73,board_height_mm=35)
        with patch('agent.TOPOLOGIES',{'eeg8':type('Dummy',(),dict(
                plan_input='eeg8',calculate=staticmethod(lambda _:plan)))}):
            with self.assertRaisesRegex(ValueError,'紧凑度约束'):
                structured(load('eeg8-usb'))

    def test_spare_area_even_with_same_part_count_and_utilization(self):
        board=dict(width_mm=24,height_mm=16,mounting_holes_mm=[],
                   density_limits=dict(max_area_mm2=400,min_fill_percent=30,max_gap_mm2=80))
        from packing import inspect
        spread=inspect(board,[(4,0,8,16),(16,0,20,16)],100/3,0)
        self.assertEqual(spread['largest_gap']['area_mm2'],128)
        board['density_limits']['max_gap_mm2']=130
        self.assertTrue(enforce(board,spread)['passed'])
        grouped=inspect(board,[(0,0,4,16),(4,0,8,16)],100/3,0)
        with self.assertRaisesRegex(ValueError,'连续留白'):enforce(board,grouped)
        self.assertEqual(largest_gap(10,10,[(3,0,7,10)])['area_mm2'],0)

    def test_power_zone_enforced_from_actual_positions(self):
        plan=structured(load('eeg8-usb'))[0]
        b=plan['board']
        pcb=dict(placementReadback=[dict(reference=r,xMm=x,yMm=y,angle=a)
                         for r,(x,y,a) in b['placement_mm'].items()])
        m=readback(plan,pcb)
        self.assertGreater(m['fill_percent'],35)
        self.assertLess(m['power_gap']['area_mm2'],65)
        b['density_limits']['max_power_gap_mm2']=30
        with self.assertRaisesRegex(ValueError,'电源区连续留白'):readback(plan,pcb)
        pcb['placementReadback'].pop()
        with self.assertRaisesRegex(ValueError,'缺失'):readback(plan,pcb)

    def test_minimum_feasible_candidate_and_retained_electrical_rules(self):
        for name,baseline in [('eeg8-usb',3520),('eeg8-dc',3680)]:
            with self.subTest(name=name):
                plan=structured(load(name))[0]
                m=evaluate(plan)
                feasible=[r for r in plan['floorplan_search'] if 'reject' not in r]
                self.assertGreater(len(feasible),1)
                self.assertTrue(any('reject' in r for r in plan['floorplan_search']))
                self.assertEqual(m['area_mm2'],min(r['width_mm']*r['height_mm'] for r in feasible))
                self.assertLessEqual(m['area_mm2'],.8*baseline)
                b=plan['board']
                self.assertEqual(sum(target==30 for _,_,target in b['keepaway_mm']),32)
                self.assertEqual(len(b['mounting_holes_mm']),4)
                larger=deepcopy(plan)
                larger['board']['width_mm']+=5
                with self.assertRaises(ValueError):validate_layout(larger)

    def test_user_size_preserved(self):
        spec=load('ecg-wide')
        plan=structured(spec)[0]
        for axis in ('width_mm','height_mm'):
            self.assertEqual(plan['board'][axis],spec['board_'+axis])
        plan['board']['width_mm']+=1
        with self.assertRaisesRegex(ValueError,'指定板框'):validate_layout(plan)

