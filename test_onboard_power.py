import json,unittest
from pathlib import Path
from copy import deepcopy
from agent import structured,run_agent
from eeg_route import route
from layout import validate_layout
from process_audit import power_separation

def spec(name='eeg8-usb',**overrides):
    data=json.loads(Path('examples',name+'.json').read_text('utf-8-sig'))
    data['power'].update(overrides)
    return data

def design(name='eeg8-usb',**overrides):
    return structured(spec(name,**overrides))[0]

class PowerTest(unittest.TestCase):
    def test_entry_selection_and_current(self):
        for name,port,volts,count in [('eeg8-usb','usb_c',5,101),('eeg8-dc','barrel',6,99)]:
            d=design(name);p=d['power']
            self.assertEqual((p['port'],p['adapter_v'],len(d['parts'])),(port,volts,count))
            self.assertEqual((p['capacity_mah'],p['iset_ohm']),(600,6800))
            self.assertLess(p['charge_range_ma'][1]+p['system_ma'],440)
            self.assertGreater(p['runtime_h'],1.5)
            self.assertFalse(p['hardware_qualified'])
            self.assertLess(p['ldo_tj_c'],110)
        self.assertEqual(design(adapter_v=6)['power']['port'],'barrel')
        self.assertEqual(design(use='fixed',port='usb_c')['power']['adapter_v'],5)
        self.assertEqual(design(runtime_h=2.1)['power']['capacity_mah'],800)

    def test_electrical_boundaries(self):
        for override in [dict(human_connection=True),dict(port='barrel',adapter_v=5),
                dict(battery='cr2032'),dict(protected_pack=False),dict(pack_ntc=False),
                dict(average_ma=10),dict(peak_ma=1200),dict(peak_ma=130),dict(charge=False),
                dict(adapter_v=9),dict(adapter_ma=499),dict(runtime_h=12),dict(capacity_mah=400),
                dict(min_temp_c=-1),dict(min_temp_c=37),dict(unrecognized=True),dict(charge=1)]:
            with self.subTest(**override),self.assertRaises(ValueError):design(**override)
        with self.assertRaises(ValueError):structured(dict(spec(),ambient_max_c=50))

    def test_physical_guards(self):
        base=design()
        for r,pin,net in [('J5','2','GND'),('U3','17','SYS'),('D1','1','SW'),('U6','5','AV5'),
                          ('R28','1','CC2'),('J2','2','GND'),('R33','2','GND')]:
            d=deepcopy(base)
            next(row for row in d['parts'] if row[0]==r)[4][pin]=net
            with self.assertRaises(ValueError):validate_layout(d)
        d=deepcopy(base)
        d['board']['placement_mm']['U4']=[16,31,0]
        with self.assertRaises(ValueError):validate_layout(d)
        d=deepcopy(base)
        d['board']['planes'][1][2]=19
        with self.assertRaises(ValueError):validate_layout(d)

    def test_copper_guard(self):
        d=design();b=d['board']
        rt=route(d)
        tracks=[(z,(x,y),(u,v),.2286,n) for n,z,x,y,u,v in rt['lines']]
        smd=[(x,y,w,h,n) for n,x,y,w,h,drill in rt['pads'].values() if not drill]
        native=dict(VIA=[dict(netName=n,centerX=x/.0254,viaDiameter=24) for n,x,y in rt['vias']],POUR=[
            dict(netName=n,layerId=z,path=[[a/.0254,0,'L',a/.0254,500,c/.0254,500,c/.0254,0,a/.0254,0]])
            for n,z,a,c in b['planes']])
        self.assertGreater(power_separation(native,tracks,smd,b)['projected_x_gap_mm'],30)
        for t in [(2,(12,9),(18,22),.22,'PRE'),(2,(69,18),(69,19),.22,'SW')]:
            with self.assertRaises(ValueError):power_separation(native,tracks+[t],smd,b)
        native['POUR'][1]['path'][0][0]=19/.0254
        with self.assertRaises(ValueError):power_separation(native,tracks,smd,b)

    def test_coin_and_boundaries(self):
        p=design('coin-ntc')
        self.assertEqual(p['power']['battery'],'cr2032')
        self.assertEqual(p['power']['port'],'none')
        self.assertEqual(p['power']['charge_ma'],0)
        self.assertGreater(p['power']['runtime_h'],3000)
        self.assertEqual({r for r,*_ in p['parts']},{'B1','R1','R2','J1','C1'})
        for kwargs in [dict(charge=True,battery='cr2032'),dict(adapter_v=5),dict(peak_ma=.201),
                       dict(port='usb_c'),dict(runtime_h=6000),dict(average_ma=.16),dict(battery='liion_1s')]:
            with self.subTest(**kwargs),self.assertRaises(ValueError):design('coin-ntc',**kwargs)
        with self.assertRaises(ValueError):structured(dict(spec('coin-ntc'),meter_mohm=1))

    def test_agent_must_keep_charge_requirement(self):
        def call(name,args):
            return dict(tool_calls=[dict(type='function',id=name,function=dict(name=name,arguments=json.dumps(args)))])
        args=spec()
        args.pop('name');args.pop('topology')
        steps=iter([call('calculate_eeg8',{k:v for k,v in args.items() if k!='power'}),
                    call('calculate_eeg8',args),call('approve_candidate',{})])
        plan,trace=run_agent('模拟器用脑电板，板载电源和充电',lambda messages:next(steps))
        self.assertIn('error',trace[0]['result'])
        self.assertEqual(plan['power']['port'],'usb_c')
        self.assertNotIn('power',structured(json.loads(Path('examples/eeg8.json').read_text('utf-8-sig')))[0])

