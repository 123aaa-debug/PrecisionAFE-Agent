import json,unittest
from pathlib import Path
from agent import structured
from layout import validate_layout
from eeg_layout import measure
from eeg_route import route

class EEGTest(unittest.TestCase):
    def setUp(self):
        self.spec=json.loads(Path(__file__).with_name('examples').joinpath('eeg8.json').read_text('utf-8-sig'))
    def case(self,**args):
        return structured(dict(self.spec,**args))[0]
    def test_instrument(self):
        plan=self.case()
        self.assertEqual(plan['adc']['rate_sps'],1000)
        self.assertEqual(plan['adc']['gain'],24)
        self.assertEqual(plan['controller']['part'],'STM32F405RGT6')
        nets={r:p for r,c,x,y,p,*_ in plan['parts']}
        for i in range(1,17):
            r=nets['R'+str(i)]
            self.assertEqual(nets['J1'][str(i)],r['1'])
            self.assertEqual(nets['U1'][str(i)],r['2'])
            self.assertEqual(nets['C'+str((i+1)//2)][str(2-i%2)],r['2'])
        self.assertEqual(len(plan['schematic_layout']['links']),38)
        for pin,expected in [(24,'REF'),(28,'VC1'),(31,'GND'),(40,'SCLK'),(47,'DRDY'),(52,'CLKSEL')]:
            self.assertEqual(nets['U1'][str(pin)],expected)
        for pin,expected in [(31,'MC1'),(47,'MC2'),(33,'CS_N'),(34,'SCLK'),(35,'MISO'),(36,'MOSI'),(37,'DRDY')]:
            self.assertEqual(nets['U2'][str(pin)],expected)
        self.assertEqual(len(plan['parts']),72)
    def test_range_and_clock(self):
        self.assertEqual(self.case(offset_mv=210)['adc']['gain'],12)
        for args in [dict(offset_mv=4400),dict(min_sample_sps=1050),dict(common_mode_min_v=.15),
                     dict(ambient_max_c=100),dict(bandwidth_hz=500),dict(channels=9)]:
            with self.assertRaises(ValueError): self.case(**args)
    def test_physical(self):
        plan=self.case()
        b=plan['board'];pos=b['placement_mm']
        self.assertGreater(measure(plan,pos)['usable_fill_percent'],25)
        routed=route(plan)
        self.assertEqual(len(routed['pads']),288)
        self.assertTrue(all(layer==1 for n,layer,*_ in routed['lines'] if n[0] in 'AE' and n[1].isdigit()))
        self.assertTrue(all(x>19 for n,x,y in routed['vias']))
        for r in ['C1','C16','C36','J3']:
            original=pos[r];pos[r]=(15,18,0)
            with self.assertRaises(ValueError): validate_layout(plan)
            pos[r]=original
