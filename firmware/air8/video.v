// DVI-compatible TMDS encoding. Control periods reset running disparity.
module encode(input clk,de,c0,c1,input [7:0] d,output reg [9:0] code);
  function [3:0] weight(input [7:0] v);
    integer i; begin weight=0;for(i=0;i<8;i=i+1)weight=weight+v[i];end
  endfunction
  wire xnor_mode=weight(d)>4 || (weight(d)==4 && !d[0]);
  wire [8:0] qm;
  assign qm[0]=d[0];
  genvar i;
  generate for(i=1;i<8;i=i+1) begin:trans
    assign qm[i]=qm[i-1]^d[i]^xnor_mode;
  end endgenerate
  assign qm[8]=!xnor_mode;
  reg signed [5:0] rd=0;
  wire signed [5:0] delta=$signed({1'b0,weight(qm[7:0]),1'b0})-6'sd8;
  always @(posedge clk)begin
    if(!de)begin
      rd<=0;
      case({c1,c0})
        0:code<=10'b1101010100;
        1:code<=10'b0010101011;
        2:code<=10'b0101010100;
        3:code<=10'b1010101011;
      endcase
    end else if(rd==0 || delta==0)begin
      code<={~qm[8],qm[8],qm[8]?qm[7:0]:~qm[7:0]};
      rd<=qm[8]?rd+delta:rd-delta;
    end else if(rd[5]==delta[5])begin
      code<={1'b1,qm[8],~qm[7:0]};
      rd<=rd-delta+(qm[8]?6'sd2:6'sd0);
    end else begin
      code<={1'b0,qm};
      rd<=rd+delta-(qm[8]?6'sd0:6'sd2);
    end
  end
endmodule

module display(input clk,wr,hpd,input [9:0] addr,input [7:0] pixel,input [7:0] label,
               output [3:0] plus,minus);
  wire fast,pclk,locked;
  rPLL #(.FCLKIN("24"),.IDIV_SEL(3),.FBDIV_SEL(20),.ODIV_SEL(8),.DEVICE("GW1NR-9C"))
    pll(.CLKIN(clk),.CLKOUT(fast),.LOCK(locked),.CLKFB(1'b0),.RESET(1'b0),.RESET_P(1'b0),
        .FBDSEL(6'd0),.IDSEL(6'd0),.ODSEL(6'd0),.DUTYDA(4'd0),.PSDA(4'd0),.FDLY(4'd0));
  CLKDIV #(.DIV_MODE("5")) div5(.HCLKIN(fast),.RESETN(locked),.CALIB(1'b0),.CLKOUT(pclk));
  reg [7:0] buffer[0:2047];
  reg writing=0,has_frame=0,showing=1,ready=0;
  reg [1:0] bank_cdc=0,frame_cdc=0;
  always @(posedge clk)if(wr)begin
    buffer[{writing,addr}]<=pixel;
    if(addr==767)begin writing<=~writing;has_frame<=1;end
  end
  reg [9:0] x=0,y=0;
  reg [4:0] col=0,row=0,xx=0,yy=0;
  reg [7:0] val=0;
  reg de=0,hs=0,vs=0,flag=0;
  reg [1:0] hot=0,overlay=0;
  always @(posedge pclk)begin
    hot<={hot[0],hpd};overlay<={overlay[0],label[7]};
    bank_cdc<={bank_cdc[0],writing};frame_cdc<={frame_cdc[0],has_frame};
    if(x==0 && y==490)begin showing<=~bank_cdc[1];ready<=frame_cdc[1];end
    val<=ready ? buffer[{showing,row,col}] : 8'd0;
    de<=x<640 && y<480 && hot[1];
    flag<=y<5 && overlay[1];
    hs<=!(x>=656 && x<752);vs<=!(y>=490 && y<492);
    if(x==799)begin
      x<=0;xx<=0;col<=0;
      if(y==524)begin y<=0;yy<=0;row<=0;end
      else begin
        y<=y+1'b1;
        if(yy==19)begin yy<=0;row<=row+1'b1;end else yy<=yy+1'b1;
      end
    end else begin
      x<=x+1'b1;
      if(xx==19)begin xx<=0;col<=col+1'b1;end else xx<=xx+1'b1;
    end
  end
  wire [9:0] codes[0:3];
  encode blue(pclk,de,hs,vs,flag?8'd0:val,codes[0]);
  encode green(pclk,de,1'b0,1'b0,flag?8'd255:val,codes[1]);
  encode red(pclk,de,1'b0,1'b0,flag?8'd0:val,codes[2]);
  assign codes[3]=10'b0000011111;
  genvar l;
  generate for(l=0;l<4;l=l+1)begin:lanes
    wire data;
    wire [9:0] word=codes[l];
    OSER10 ser(.D0(word[0]),.D1(word[1]),.D2(word[2]),.D3(word[3]),.D4(word[4]),
      .D5(word[5]),.D6(word[6]),.D7(word[7]),.D8(word[8]),.D9(word[9]),
      .FCLK(fast),.PCLK(pclk),.RESET(~locked),.Q(data));
    ELVDS_OBUF diff(.I(data),.O(plus[l]),.OB(minus[l]));
  end endgenerate
endmodule
