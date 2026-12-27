"""Four independent Kelvin leads. Pin numbers follow MAX31865 SSOP, not TQFN."""


def physical(w, h, reference):
    v = "VDD_3V3"
    g = "GND"
    parts = [
        ["J1","C131334",150,630,{"1":"FP","2":"SP","3":"SN","4":"FM"}],
        ["U1","C779509",500,685,{
            "1":"DRDY","2":v,"3":v,"4":"BIAS","5":"BIAS","6":"REFN","7":"REFN",
            "8":"FP","9":g,"10":"SP","11":"SN","12":"FM","13":g,"14":"MOSI",
            "15":"SCLK","16":"CS_N","17":"MISO","18":g,"19":g}],
        ["R1",reference,150,475,{"1":"BIAS","2":"REFN"}],
        ["R2","C25804",960,660,{"1":v,"2":"CS_N"}],
        ["R3","C114606",150,420,{"1":"BIAS","2":"SP"}],
        ["C1","C14663",150,365,{"1":"SP","2":"SN"}],
        ["C2","C14663",440,475,{"1":v,"2":g}],
        ["C3","C14663",440,420,{"1":v,"2":g}],
        ["C4","C15849",440,365,{"1":v,"2":g}],
    ]
    layout = {"modules":[
        ["01   PT100   /   KELVIN",[40,545,260,785],["J1"]],
        ["02   MAX31865   /   15 BIT RATIO ADC",[265,545,780,785],["U1"]],
        ["03   SPI   /   SELECT PULL-UP",[785,545,1140,785],["R2"]],
        ["04   REFERENCE   +   FILTER",[40,310,280,540],["R1","R3","C1"]],
        ["05   VDD   +   DVDD    /    LOCAL BYPASS",[285,310,610,540],["C2","C3","C4"]]],
        "links":[["FP","J1.1","U1.8"],["SP","J1.2","U1.10"],
                 ["SN","J1.3","U1.11",[[325,620],[325,600],[595,600],[595,640]]],
                 ["FM","J1.4","U1.12",[[300,600],[300,575],[620,575],[620,650]]]]}
    x,y = 20.25, h-10.5
    sense = x-1.5
    placement = {
        "J1":[5.8,y-3,90],"U1":[x,y,270],
        "R1":[x-6.7,y+.75,270],"R2":[x+3.5,y+6.25,0],"R3":[x-10,y-1.625,270],
        "C1":[sense,y-6,0],"C2":[x-6.7,y+4,180],"C3":[x-3.5,y+6.25,0],
        "C4":[x-6.7,y+6.25,180]}
    offsets = {"J1":(0,6.4),"U1":(0,4.6),
               "R2":(0,1.7),"R1":(-2.1,.85),"R3":(-.25,-2.6),"C2":(-2.6,0),"C4":(0,1.7),"C3":(0,1.7),"C1":(-3.4,0)}
    labels = {ref:[a+offsets.get(ref,(0,-1.55))[0],b+offsets.get(ref,(0,-1.55))[1]]
              for ref,(a,b,_) in placement.items()}
    silk = [["PT100  4W",7.5,12,1.25],["MAX31865",7.5,9.75,1.05],
            *[[n,1.75,y-2*i,1.05] for i,n in enumerate(["F+","S+","S-","F-"])]]
    limits = dict(SP=36,SN=38,FP=28,FM=42,BIAS=22,REFN=10)
    board = dict(width_mm=w,height_mm=h,hole_diameter_mm=3.2,
        mounting_holes_mm=[[4,4],[w-4,4],[4,h-4],[w-4,h-4]],
        signal_flow=["J1","U1"], placement_mm=placement,
        short_connections_mm=[["U1",r,d] for r,d in
            [("R1",7),("R2",10),("R3",11),("C1",6.5),("C2",8),("C3",7.3),
             ("J1",17),("C4",11)]],
        priority_nets=list(limits),max_route_mm=limits,reference_xy_mm=labels,
        top_tracks=[["FP","J1.1","U1.8",0,[[8,y],[9.625,y-1.625]]],["SP","J1.2","U1.10",0,[[8,y-2],[8.925,y-2.925]]],
            ["SN","J1.3","C1.2",0,[[10,y-4],[12,y-6],[sense-3,y-6],
                                      [sense-1.55,y-7.45],[sense+.7,y-7.45]]],
            ["SP","C1.1","U1.10",0,[[sense-.7,y-5.5],[sense-.7,y-4.0],[x-3.275,y-2.925]]],
            ["SN","C1.2","U1.11",0,[[sense+.7,y-5.5],[x+.7,y-5.5],[x+3.275,y-2.925]]]],
        silkscreen=silk,silk_mm=1.05)

    # Exit SPI on the outer side of the package, clear of the Kelvin pair on both layers.
    # Match vertical bus order to MCU pin order, so the bottom traces can turn
    # together below the sense pair. Stagger the receiving vias at 0.65 pitch.
    m = w-28.5
    board["bridges"] = []
    for index,(net,src,dst,dy) in enumerate([
            ("SCLK",15,11,2.925),("MISO",17,12,2.275),
            ("MOSI",14,13,1.625),("CS_N",16,9,.70)]):
        vx = x+5.4+index*.92
        lane = 11.75+dy
        end = m+(1.25 if index==3 else -.45 if index==1 else -1.25)
        board["bridges"].append([net,f"U1.{src}",f"U5.{dst}",vx,
            [[vx,lane+2],[vx-2,lane],[end,lane]],
            [[end,13.65],[end+.375,14.025]] if index==3 else []])
    board["bridges"].append(["RX","U5.18","U6.1",m-1.25,
        [[w-17.85,10.125],[w-16.85,11.125],[w-16.85,14.155]],[]])
    board["top_tracks"].append(["DIR","U5.10","U6.2",0,
        [[m+4,14.675],[m+5.25,13.425],[m+7.5,13.425],[m+8.04,12.885]]])
    board["priority_nets"].append("DIR")
    board["max_route_mm"]["DIR"]=24
    board["keepaway_mm"] = [[n,["SCLK","MOSI","MISO","CS_N"],1.0] for n in ("SP","SN")]
    from controller import attach
    return attach(dict(parts=parts,schematic_layout=layout,board=board,floating=["U1.20"]), "pt100", w,h)


