import json, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
from agent import structured
from air8_route import route
from air8_imaging import generate, simulate
from layout import validate_layout
from packing import readback, enforce, evaluate
from verification import drill_table

class ArrayTests(unittest.TestCase):
    def test_release_rejects_reversed_usb(self):
        from air8_release import check_usb
        from air8_parts import pads
        observed={k:dict(net=v[0]) for k,v in pads(self.p).items()}
        check_usb(observed)
        observed['J21.5'],observed['J21.6']=observed['J21.6'],observed['J21.5']
        with self.assertRaisesRegex(ValueError,'J21.5'):check_usb(observed)

    def test_report_without_editor(self):
        from air8_build import generate as build
        with TemporaryDirectory() as d:
            dest=Path(d)
            build(self.p,dest,True,None)
            html=(dest/'report.html').read_text('utf8')
            self.assertIn('仅设计计算',html)
            self.assertNotIn('gerber.zip',html)
            self.assertNotIn('仿真通过',html)
            self.assertEqual(html.count('<g id='),len(self.p['parts']))
            self.assertIn('J21,5,DM2,DM',(dest/'pinout.csv').read_text('utf-8-sig'))

    @classmethod
    def setUpClass(cls):
        cls.s=json.loads(Path('examples/air8.json').read_text())
        cls.p=structured(cls.s)[0]
    def test_solve_and_route(self):
        p=self.p
        self.assertGreaterEqual(sum(c['metrics']['passed'] for c in p['floorplan_search']),2)
        self.assertEqual(p['analog']['rf'],30000)
        b=p['board']
        self.assertEqual((b['width_mm'],b['height_mm']),(76,75))
        self.assertEqual(len(b['channel_flows']),8)
        a=route(p)
        self.assertTrue(all(z==1 for n,z,*_ in a['lines'] if n.startswith(('RX','BP','FB','IN','VO','OUT','DRV')) or n=='DP'))
        self.assertEqual(len(a['planes']),5)
        self.assertEqual(a['pads']['J19.1'][0],'VIN')
        self.assertEqual(a['pads']['J21.2'][0],'USB5')
        for i in range(8):
            self.assertEqual(a['pads']['J1.'+str(2*i+1)][0],'RX'+str(i))
            self.assertEqual(a['pads']['J9.'+str(2*i+1)][0],'OUT'+str(i))
        for r,n in [('U1.37','UART_TX'),('U1.38','UART_RX'),('J21.5','DM'),('J21.8','DP'),
                    ('J21.6','DP'),('J21.7','DM'),('J18.1','D2P'),('J18.12','CKN')]:
            self.assertEqual(a['pads'][r][0],n)
    def test_corner_and_impossible(self):
        case=structured(dict(self.s,echo_peak_mv=25,core_ma=160,ambient_max_c=38,
                             board_width_mm=76,board_height_mm=76))[0]
        self.assertEqual(case['board']['height_mm'],76)
        self.assertEqual(case['analog']['rf'],39000)
        for key,val in dict(npu_ma=110,core_ma=300,ambient_max_c=65,tx_channels=16,rx_channels=9,spi_mhz=9,
                   pitch_mm=6,max_range_mm=550,tx_cap_nf=5,human_connection=True,carrier_hz=41000,
                   pixel_mhz=74.25,sample_sps=2e6,min_gain=45,echo_peak_mv=100,layers=2).items():
            with self.subTest(key=key),self.assertRaises(ValueError):structured(dict(self.s,**{key:val}))
    def test_local_free_space_and_readback(self):
        p=deepcopy(self.p);b=p['board']
        rb=dict(placementReadback=[dict(reference=r,xMm=x,yMm=y,angle=a) for r,(x,y,a) in b['placement_mm'].items()])
        self.assertTrue(readback(p,rb)['passed'])
        b['placement_mm']['U26'][0]+=9
        with self.assertRaises(ValueError):validate_layout(p)
        b=deepcopy(self.p['board'])
        m=evaluate(self.p)
        m['power_gap']['area_mm2']=220
        with self.assertRaisesRegex(ValueError,'电源区'):enforce(b,m)
    def test_slot_centre_and_degenerate(self):
        raw='METRIC\nT01C0.9\nT01\nX2Y5G85X3.8Y5\n'
        self.assertEqual(drill_table(raw),{.9:[(2.9,5.0)]})
        with self.assertRaises(ValueError):drill_table(raw.replace('3.8','2'))
    def test_point_and_files(self):
        s=simulate(self.s)
        self.assertEqual(s['expected_pixel'],s['rtl_luma_peak'])
        with TemporaryDirectory() as d:
            generate(self.s,Path(d))
            self.assertEqual(len((Path(d)/'delay.hex').read_text().splitlines()),8192)
            self.assertEqual(len((Path(d)/'expected.hex').read_text().splitlines()),768)
            for pin in ('IO_LOC "plus[0]" 71;', 'IO_LOC "minus[0]" 70;'):
                self.assertIn(pin,(Path(d)/'air8.cst').read_text())


    def test_onboard_neutron(self):
        from sensor_contract import validate
        from air8_parts import pads
        p=deepcopy(self.p)
        self.assertEqual(p['npu']['part'],'MCXN947VKLT')
        obs=pads(p)
        self.assertNotIn('J20',p['board']['placement_mm'])
        self.assertEqual(len([k for k in obs if k.startswith('U32.')]),101)
        self.assertEqual(validate(p)['checked_nets'],38)
        for key,val in [('U32.1','AI_MISO'),('U32.3','AI_MOSI'),('U32.76','SWDIO'),('U32.101','GND'),('U32.53','')]:
            self.assertEqual(obs[key][0],val)
        next(q for q in p['parts'] if q[0]=='U32')[4]['1']='AI_MOSI'
        with self.assertRaisesRegex(ValueError,'AI_MISO'):validate_layout(p)

    def test_sensor_contract_capacity_and_physical_device(self):
        from sensor_contract import validate
        p=deepcopy(self.p)
        p['interface_contract']['streams']=[['vibration',4,20000,16,2e6,.8]]
        self.assertEqual(validate(p)['streams']['vibration']['spare_bps'],320000)
        p['interface_contract']['streams'][0][2]=30000
        with self.assertRaisesRegex(ValueError,'throughput'):validate(p)
        del p['board']['placement_mm']['U32']
        with self.assertRaisesRegex(ValueError,'onboard'):validate(p)

    def test_gerber_closed_pours(self):
        from air8_copper import contours,inside
        raw='%FSLAX45Y45*%\n%MOMM*%\nG36*G01X0Y0D02*G01X500000Y0D01*G01X0Y500000D01*G01X0Y0D01*G37*'
        self.assertTrue(inside(next(contours(raw)),1,1))
        with self.assertRaises(ValueError):list(contours(raw.replace('X0Y0D01','X123Y0D01')))


    def test_stencil_center_windows(self):
        from air8_stencil import emit
        from zipfile import ZipFile
        with TemporaryDirectory() as d:
            out=Path(d)
            (out/'design.json').write_text(json.dumps(self.p))
            raw='%FSLAX45Y45*%\n%MOMM*%\n%ADD27R,6.8X6.8*%\n%ADD36R,6.0X6.0*%\nG75*\nG54D27*\nG01X4600000Y4300000D03*\nG54D36*\nG01X6040000Y1660000D03*'
            for data,ok in [(raw,True),(raw.replace('X6040000','X6240000'),False)]:
                with ZipFile(out/'gerber.zip','w') as z:z.writestr('paste.GTP',data)
                if ok:
                    self.assertEqual(emit(out)['U32']['openings'],9)
                    self.assertEqual((out/'stencil-review.GTP').read_text().count('D03*'),25)
                else:
                    with self.assertRaisesRegex(ValueError,'Wrong pad'):emit(out)

