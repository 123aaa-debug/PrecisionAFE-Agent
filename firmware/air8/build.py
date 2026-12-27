"""Rebuild in the generated fpga folder. All vendor sessions stay outside this script."""
import subprocess, shutil, sys
from pathlib import Path

def run(args,log=None):
    print(' '.join(args),flush=True)
    if log:
        with open(log,'wb') as stream:subprocess.run(args,check=True,stdout=stream,stderr=subprocess.STDOUT)
    else:subprocess.run(args,check=True)

def main():
    root=Path.cwd()
    if not (root/'delay.hex').is_file():raise SystemExit('Run inside the generated fpga folder')
    if '--sim' in sys.argv:
        if not Path('work').exists():run(['vlib','work'])
        run(['vlog','-sv','engine.v','link.v','video.v','top.v','bench.sv'])
        run(['vsim','-c','-l','simulation.log','-do','run -all; quit -f','work.bench'])
        if 'pixels=768 SPI=768 UART=772 errors=0' not in Path('simulation.log').read_text():
            raise SystemExit('Incomplete ModelSim run')
    run(['yowasp-yosys','-l','report-yosys.log','-p','read_verilog -sv engine.v link.v video.v top.v; synth_gowin -top air8 -json air8.json; check -assert; stat'])
    run(['yowasp-nextpnr-himbaechel-gowin','--device','GW1NR-LV9QN88PC6/I5','--vopt','family=GW1N-9C',
         '--json','air8.json','--vopt','cst=air8.cst','--freq','25.2','--write','routed.json','--report','timing.json'],'place-route.log')
    run(['gowin_pack','-d','GW1N-9C','-o','air8.fs','--sspi_as_gpio','--mspi_as_gpio','routed.json'])
if __name__=='__main__':main()

