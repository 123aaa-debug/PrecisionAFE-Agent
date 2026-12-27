"""python viewer.py [COM7] -- no port shows only the synthetic reflector."""
from pathlib import Path
import argparse,json,queue,threading,tkinter as tk

def frames(dev):
    buf=bytearray()
    while True:
        s=dev.read(max(1,min(dev.in_waiting,4096)))
        if not s:continue
        buf.extend(s)
        while len(buf)>=772:
            at=buf.find(b'AIR8')
            if at<0:
                del buf[:-3];break
            del buf[:at]
            if len(buf)<772:break
            yield bytes(buf[4:772])
            del buf[:772]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('port',nargs='?')
    args=p.parse_args()
    win=tk.Tk();win.title('AIR8   /   40 kHz')
    screen=tk.Canvas(win,width=640,height=480,bg='#0a1b25',highlightthickness=0)
    screen.pack()
    cells=[screen.create_rectangle(i%32*20,i//32*20,i%32*20+20,i//32*20+20,outline='') for i in range(768)]
    q=queue.SimpleQueue()
    status=tk.StringVar(value='离线 · 合成单点反射体')
    tk.Label(win,textvariable=status,pady=8).pack()
    def show(data):
        for obj,v in zip(cells,data):screen.itemconfig(obj,fill=f'#{v:02x}{v:02x}{v:02x}')
    def poll():
        while not q.empty():
            msg=q.get()
            if isinstance(msg,bytes):show(msg)
            else:status.set(msg)
        win.after(30,poll)
    if args.port:
        import serial
        dev=serial.Serial(args.port,115200,timeout=.2)
        status.set(args.port+'   ·   等待启动')
        def command(ch,text):
            dev.write(ch.encode());status.set(args.port+'   ·   '+text)
        def listen():
            try:
                for frame in frames(dev):q.put(frame)
            except Exception as e:q.put(str(e))
        threading.Thread(target=listen,daemon=True).start()
        for ch,label in [('S','启动发射'),('P','停止'),('N','增强'),('R','原图'),('L','低增益'),('H','高增益'),('A','自动增益')]:
            tk.Button(win,text=label,command=lambda c=ch,t=label:command(c,t)).pack(side='left',padx=6,pady=8)
        def close():
            try:dev.write(b'P');dev.flush()
            finally:dev.close();win.destroy()
        win.protocol('WM_DELETE_WINDOW',close)
    else:show(bytes.fromhex(Path(__file__).with_name('expected.hex').read_text()))
    poll();win.mainloop()
if __name__=='__main__':main()

