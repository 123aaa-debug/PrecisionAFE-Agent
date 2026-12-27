"""Check the generated AIR8 design, firmware evidence and self-contained archive."""
from pathlib import Path
import hashlib,json,re,sys
from zipfile import ZipFile,ZIP_DEFLATED
from tempfile import TemporaryDirectory
from air8_imaging import generate
from air8_report import report

def require(ok,msg):
    if not ok:raise ValueError(msg)

def check_usb(pads):
    for pin,net in [('J21.5','DM'),('J21.6','DP'),('J21.7','DM'),('J21.8','DP'),
                    ('U30.1','DP'),('U30.2','DM'),('J19.1','VIN'),('J19.2','GND')]:
        require(pads[pin]['net']==net,'Connector readback '+pin)

def release(out,dest):
    def get(name):return json.loads((out/name).read_text('utf-8-sig'))
    plan=get('design.json')
    require(plan['input']=='air8','AIR8 design required')
    files=list(out.glob('eda/*.eprj3'))
    require(len(files)==1,'Expected one native project')
    for name in ('packing','reopen','pcb','manufacturing','process','layout'):
        require(get(name+'-check.json')['passed'],name)
    for name in ('esch2','epcb2'):
        require(get(name+'-check.json')['ok'],name)
    pcb=get('pcb-check.json')
    sch=get('eda-check.json')
    require(sch['netlistVerified'] and not sch['unexpectedChecks'] and pcb['netlistVerified'],'netlist')
    check_usb(pcb['padLocation'])
    from sensor_contract import validate
    proof=validate(plan,pcb)
    require(proof['passed'],'Interface readback')
    (out/'interfaces-check.json').write_text(json.dumps(proof,indent=2))
    model=out/'neutron'
    for m in ('echo.tflite','echo_mcxn94x.tflite','echo_mcxn94x.h','model-test.json','compiler.log','air8_neutron.cpp'):
        require((model/m).stat().st_size>0,m)
    log=(model/'compiler.log').read_text('utf-8-sig')
    require('Target = mcxn94x' in log and 'Number of operators NOT converted = 0' in log and
        b'NeutronGraph' in (model/'echo_mcxn94x.tflite').read_bytes(),'Neutron accelerator mapping')
    require(get('neutron/model-test.json')['target_peak'][:2]==[10,21],'model point test')
    require(not pcb['drc'] and not pcb['unrouted'] and len(get('slots.json'))==8,'routing or slots')
    with ZipFile(out/'gerber.zip') as z:require(z.testzip() is None,'Gerber CRC')
    with TemporaryDirectory() as tmp:
        generate(plan['spec'],Path(tmp))
        for f in Path(tmp).iterdir():
            require(f.read_bytes()==(out/'fpga'/f.name).read_bytes(),'Modified generated file '+f.name)
    for name in ['air8.fs','air8.json','routed.json','report-yosys.log','place-route.log','timing.json','simulation.log']:
        require((out/'fpga'/name).stat().st_size>0,name)
    require('pixels=768 SPI=768 UART=772 errors=0' in (out/'fpga/simulation.log').read_text(),'HDL test')
    timing=get('fpga/timing.json')['fmax']
    require(len(timing)>=2 and all(v['achieved']>=v['constraint']>=25.19 for v in timing.values()),'clock timing')
    require((out/'tests.txt').read_text('utf-8-sig').strip().endswith('OK'),'unit tests')
    report(plan,out,files[0])
    for link in re.findall('href="([^"]+)"',(out/'report.html').read_text('utf8')):
        require(link.startswith('https://') or (out/link).is_file(),'Unresolved link '+link)
    data=dict(project=files[0].name,components=pcb['components'],nets=len(sch['actual']),
              local_part_warning_groups=len(sch['localLibraryWarnings']),pcb_drc=len(pcb['drc']),
              unrouted=pcb['unrouted'],clock_domains=timing,hardware_tested=False,
              production_approved=False,npu=plan['npu'],mcu_firmware_linked=False,external=['TX and RX arrays','3.3 V SWD probe','1.8 V JTAG probe'])
    (out/'release.json').write_text(json.dumps(data,indent=2))
    paths=sorted(p for p in out.rglob('*') if p.is_file() and
        not set(p.relative_to(out).parts).intersection({'work','__pycache__'}) and
        p.name not in ('SHA256SUMS.txt','synthesis.log','pack.log','transcript') and p.suffix not in ('.wlf','.pyc'))
    manifest=out/'SHA256SUMS.txt'
    manifest.write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(out).as_posix()+'\n' for p in paths),encoding='utf8')
    require(not dest.exists(),'Use a new archive path')
    with ZipFile(dest,'x',ZIP_DEFLATED,compresslevel=8) as z:
        for p in paths+[manifest]:z.write(p,'AIR8/'+p.relative_to(out).as_posix())
    with ZipFile(dest) as z:
        require(z.testzip() is None,'Archive CRC')
        for line in z.read('AIR8/SHA256SUMS.txt').decode().splitlines():
            digest,name=line.split('  ',1)
            require(hashlib.sha256(z.read('AIR8/'+name)).hexdigest()==digest,name)
        print(dest,len(z.namelist()),dest.stat().st_size)
if __name__=='__main__':
    release(Path(sys.argv[1]),Path(sys.argv[2]))

