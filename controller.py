"""Shared STM32 / ESD-rated half-duplex field interface for both sensor heads."""

V, G = "VDD_3V3", "GND"


def attach(core, kind, w, h):
    pt = kind == "pt100"
    board, sch = core["board"], core["schematic_layout"]
    parts = core["parts"]
    serial = {"8":"DRDY","9":"CS_N","11":"SCLK","12":"MISO","13":"MOSI"} if pt else {"11":"SCL","12":"SDA"}
    pins = {"1":"BOOT","4":"NRST","5":V,"10":"DIR","15":G,"16":V,"17":"TX","18":"RX",
            "19":"SWDIO","20":"SWCLK",**serial}
    parts.extend([
        ["U5","C32908",955,425,pins],
        ["U6","C2671345",150,230,{"1":"RX","2":"DIR","3":"DIR","4":"TX","5":G,"6":"A","7":"B","8":V}],
        ["J4","C144395",325,235,{"1":"VIN5","2":G,"3":"B","4":"A"}],
        ["J5","C124379",120,70,{"1":V,"2":"SWDIO","3":G,"4":"SWCLK","5":"NRST"}],
        ["U7","C404027",710,250,{"1":"VREG","2":G,"3":"VREG","5":V}],
        ["D1","C47460",550,260,{"1":"VREG","2":"VIN5"},180],
        ["R12","C25804",235,75,{"1":"BOOT","2":G}],
        ["R13","C25804",145,165,{"1":"DIR","2":G}],
        ["C14","C14663",380,75,{"1":"NRST","2":G}],
        ["C15","C14663",340,165,{"1":V,"2":G}],
        ["C16","C15850",870,255,{"1":"VREG","2":G}],
        ["C17","C15850",1040,255,{"1":V,"2":G}],
        *[[f"C{10+i}",lcsc,700,480-45*i,{"1":V,"2":G}]
          for i,lcsc in enumerate(["C14663","C14663","C15850","C15849"])],
    ])
    core["floating"].extend(["U7.4",*["U5."+str(i) for i in range(1,21) if str(i) not in pins]])
    sch["modules"].extend([
        ["08   MCU BYPASS",[615,310,780,540],["C10","C11","C12","C13"]],
        ["09   STM32   /   SENSOR CONTROLLER",[785,310,1140,540],["U5"]],
        ["10   MODBUS RTU   /   RS-485   +   5V INPUT",[40,135,450,305],["U6","R13","J4","C15"]],
        ["11   SWD",[40,30,450,130],["J5","R12","C14"]],
        ["12   REVERSE BLOCK   /   3V3 REGULATOR",[455,205,1140,305],["U7","C16","C17","D1"]],
    ])
    sch["links"].extend([["B","U6.7","J4.3"],["A","U6.6","J4.4"],["VREG","D1.1","U7.1"]])
    for i,module in enumerate(sch["modules"],1):
        module[0] = f"{i:02}   " + module[0][2:].strip()
    # Put the digital controller under the ADC. Diverge to SWD and the line driver.
    m, y = w-28.5, 11.75
    r, t = w-16.75, 12.25
    # Keep the regulator output bank beyond the SSOP top-layer SPI fanout.
    from envelopes import envelope
    # Fit both capacitor envelopes outside the package with assembly margin
    # and <4 mm centre distance. Snap outwards to the 0.01 mm placement grid.
    from math import ceil
    pitch = ceil(100*(envelope("C404027",0,0,0)[2]+envelope("C15850",0,0,0)[2]+.30)-1e-7)/100
    z = h-8.5
    if pt:
        # Topmost SSOP SPI launch, including via annulus and routing clearance.
        top = board["placement_mm"]["U1"][1]+1.5*.65
        z = max(z, top+.305+.84+.68+.95)
    pos = board["placement_mm"]
    pos.update({
        "J4":[w-6.75,t+2.5,90], "J5":[m,3.25,0],
        "U5":[m,y,90], "U6":[r,t,270], "U7":[r,z,0],
        "R12":[m+5.75,y-3.25,0],"R13":[r,t-4.75,0],
        "C10":[m-5.9,y-.25,180],"C11":[m+5.75,y,0],
        "C12":[m-5.9,y-3.5,180],"C13":[m+5.75,y+3.25,0],
        "C14":[m+2.25,y-5.25,0],"C15":[r+4.5,t+3.5,0],
        "C16":[r+pitch,z-.95,0],"C17":[r-pitch,z-.95,180],"D1":[w-8.5,24.85,270],
    })
    offsets = {"J4":(-1,-7.5),"J5":(-8.5,0),"U5":(0,4.65),"U6":(0,3.85),
               "U7":(0,2.55),"D1":(2.65,0),"C12":(-3.8,0) if pt else (0,-1.75),"C10":(0,1.7),"C11":(0,1.6),
               "C14":(-3.5,0),"C13":(0,1.7),"C15":(0,1.7),"C16":(0,2),"C17":(0,2)}
    for ref in pos.keys()-board["reference_xy_mm"].keys():
        dx,dy=offsets.get(ref,(0,-1.8))
        board["reference_xy_mm"][ref]=[pos[ref][0]+dx,pos[ref][1]+dy]
    board["short_connections_mm"].extend([
        *[["U5",ref,7.5] for ref in ("C10","C11","C12","C13","C14","R12")],
        ["U6","C15",6.2],["U6","R13",7],["U7","C16",4],["U7","C17",4],
        ["J4","D1",12],["J4","U6",12],["D1","U7",12],["U5","J5",10],
        ["U1","U5",22],["U5","U6",16]])
    board["path_segments"] = [[board["signal_flow"].copy(),0,1,6],
        [["U1","U5"],1,-1,12],[["U5","U6","J4"],0,1,5]]
    board["signal_flow"] += ["U5","U6","J4"]
    board["silkscreen"].extend([
        ["MODBUS RTU   /   D9" if pt else "MODBUS RTU   /   D7",w-17,h-1.85,1.15],
        ["SWD",m-8.5,5.5,1.05],["5V / 485",w-12,4.5,1.05],
        *[[name,w-1.65,t+6.25-2.5*i,1.05] for i,name in enumerate(["5V","G","B","A"])],
        *[[name,m+2.54*(i-2),1.05,1.05] for i,name in enumerate(["V","IO","G","CK","R"])]])
    board["top_tracks"].extend([["B","U6.7","J4.3",1],["A","U6.6","J4.4",1]])
    board["max_route_mm"].update(A=12,B=12)
    board["priority_nets"].extend(["A","B"])
    board["keepaway_mm"].append(["SP" if pt else "PD_K",["TX","RX","DIR","A","B","VIN5","VREG"],6 if pt else 10])
    board["connector_drills"] = {"J1":[.9,4,-2] if pt else [1,3,2], "J4":[1,4,-2.5],"J5":[1.1,5,2.54]}
    board["aligned_banks"] = [["C10","C12"],["C11","C13"],["C16","C17"]] + (
        [["C2","C4"]] if pt else [["R1","C1"],["R8","R9"],["R10","R11"]])
    board["pad_proximity"] = [["C10.1","U5.16",2.7],["C11.1","U5.5",2.7],
        ["C15.1","U6.8",2.6],["C16.1","U7.1",2],["C17.1","U7.5",2]] + (
        [["C2.1","U1.3",3.6],["C3.1","U1.2",4.2],["R1.1","U1.5",4],["R1.2","U1.6",4]] if pt else
        [["C4.1","U2.5",2.2],["C5.1","U1.8",3],["C6.1","U4.5",2.2],["C1.1","U2.4",2.5]])
    board["zones"]={"acquisition":[ref for ref in pos if ref not in {
        "J4","J5","D1","U5","U6","U7","R12","R13",*[f"C{i}" for i in range(10,18)]}],
        "controller":["U5","J5","R12","C10","C11","C12","C13","C14"],
        "line":["U6","R13","C15","J4"],"power":["U7","D1","C16","C17"]}
    board["package_codes"] = {ref:code for ref,code,*_ in parts}
    core["controller"]=dict(mcu="STM32F030F4P6",protocol="Modbus RTU",baud=19200,address=1,
                            supply_v=5,framing="8N1",acquisition_pins=serial)
    return core



def qualify(plan):
    from controller_power import evaluate
    checked = evaluate(plan)
    plan["thermal"] = checked["thermal"]
    plan["sources"].update(checked["sources"])
    for key in ("bench","gates","notes"):
        plan[key].extend(checked[key])
    plan["notes"].append("J1 使用 JST PH 2 mm，J4 使用 JST XH 2.5 mm，J5 为 2.54 mm SWD。J5 的 V 为调试器电压参考，禁止外部反灌。非隔离，限同地台架，外部电源与总线隔离由台架提供。")
    if any(g["margin"]<0 for g in plan["gates"]):
        raise ValueError("仪表功耗或电气裕量不足")



