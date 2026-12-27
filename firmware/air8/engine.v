// AIR8, 24 MHz synchronous domain. Bank 2 outputs drive two matched SAR groups.
module acquisition(input clk, input [7:0] sd, output reg cs=1, output reg sck=0,
                   output reg valid=0, output reg [95:0] sample);
  reg [5:0] t=0;
  reg [15:0] sr[0:7];
  integer i;
  always @(posedge clk) begin
    t <= t==39 ? 0 : t+1'b1;
    valid <= t==35;
    cs <= t>33;
    sck <= t>=1 && t<33 && t[0];
    // Read on rising SCLK. CS launches first zero, then zero, D11..D0, zero, zero.
    for(i=0;i<8;i=i+1) begin
      if(t>=1 && t<33 && t[0]) sr[i]<={sr[i][14:0],sd[i]};
      if(t==35)sample[12*i+:12]<=sr[i][13:2];
    end
  end
endmodule

// Fixed-point two-input, four-ReLU, one-output inference. Hand-set demonstration
// weights for local contrast and noise gating. Bypass is the power-on default.
module pixel_net(input [7:0] a,b, output [7:0] result);
  wire [8:0] h0=a>8 ? a-8 : 0;
  wire [8:0] h1=b>8 ? b-8 : 0;
  wire [8:0] h2=a>b ? a-b : 0;
  wire [8:0] h3=b>a ? b-a : 0;
  wire signed [12:0] acc=7*h0+3*h1-h2-h3;
  assign result=acc<0 ? 0 : acc>2040 ? 255 : acc[10:3];
endmodule

module beam(input clk, input [95:0] sample, input valid, input enable, input enhance,
            input wait_tx, output reg [7:0] burst=0,output frame_start,
            output reg wr=0,output reg [9:0] address,output reg [7:0] pixel,input [1:0] gain_mode, output gain_hi);
  reg [9:0] delay_rom [0:8191];
  initial $readmemh("delay.hex",delay_rom);
  wire [11:0] rf[0:7];
  reg [35:0] sums[0:1023];
  reg [35:0] old;
  reg [2:0] shot=0,rx=0;
  reg [9:0] p=0;
  reg [10:0] index=0;
  reg [9:0] tick=0;
  reg [16:0] timer=0;
  reg [4:0] state=0;
  reg [12:0] rom_addr;
  reg [9:0] tof,td;
  reg [10:0] read_index;
  wire [11:0] value=rf[rx];
  reg signed [17:0] ia,qa;
  reg [7:0] previous=0;
  // Accumulate 64 signed 12-bit echoes, then compute floor(sqrt(I^2+Q^2)/64).
  reg [36:0] energy;
  reg [7:0] raw=0, bitmask;
  wire [7:0] trial=raw|bitmask;
  wire [15:0] sq=trial*trial;
  wire [35:0] i2=ia*ia,q2=qa*qa;
  wire [7:0] score;
  reg [1:0] applied=0;
  assign gain_hi=enable && state==1 && (applied==2 || (applied==0 && timer>=7200));
  wire [13:0] scaled=raw*(6'd24+{1'b0,p[9:5]});
  wire [7:0] compensated=|scaled[13:13] ? 8'd255 : scaled[12:5];
  pixel_net nn(compensated,p[4:0]==0 ? compensated : previous,score);
  assign frame_start=state==1 && timer==0 && shot==0;
  genvar k;
  generate for(k=0;k<8;k=k+1) begin:bank
    reg [11:0] ram[0:2047];
    reg [11:0] q;
    always @(posedge clk) begin
      if(state==1 && valid)ram[index]<=index<220 ? 12'd2048 : sample[12*k+:12];
      q<=ram[read_index];
    end
    assign rf[k]=q;
  end endgenerate
  always @(posedge clk) begin
    tof<=delay_rom[rom_addr];
    old<=sums[p];

    wr<=0;
    burst<=0;
    if(!enable) begin shot<=0;state<=0;end
    else case(state)
      0: if(enable && valid && !wait_tx)begin state<=1;index<=0;timer<=0;tick<=0;if(shot==0) applied<=gain_mode;end
      1: begin
        if(timer<2400 && tick<300 && enable)burst<=8'b1<<shot;
        timer<=timer+1'b1;
        tick<=tick==599 ? 0 : tick+1'b1;
        if(valid)begin

          if(index==1599)begin p<=0;state<=2;end
          else index<=index+1'b1;
        end
      end
      2:begin rom_addr<={p,shot};rx<=0;state<=3;end
      3:begin rom_addr<={p,3'b0};state<=4;end
      4:begin
          td<=tof;
          ia<=shot==0 ? 0 : old[35:18];
          qa<=shot==0 ? 0 : old[17:0];
          state<=5;
        end
      5:begin read_index<={1'b0,td}+{1'b0,tof}+11'd30;state<=6;end
      6:begin read_index<=read_index+11'd4;state<=7;end
      7:begin ia<=ia+$signed({1'b0,value})-18'sd2048;state<=8;end
      8:begin
          qa<=qa+$signed({1'b0,value})-18'sd2048;
          if(rx==7)state<=10;
          else begin rx<=rx+1'b1;rom_addr<={p,rx+3'd1};state<=9;end
        end
      9:state<=5;
      10:begin
        if(shot!=7) begin sums[p]<={ia,qa};state<=11;end
        else begin energy<={1'b0,i2}+{1'b0,q2};raw<=0;bitmask<=128;state<=12;end
      end
      12:begin
        if(energy[36:12]>=sq)raw<=trial;
        bitmask<=bitmask>>1;
        if(bitmask==1)state<=13;
      end
      13:begin
        if(!wait_tx) begin
          pixel<=enhance ? score : compensated;previous<=compensated;address<=p;wr<=1;state<=11;
        end
      end
      11:begin
        if(p==767)begin shot<=shot+1'b1;state<=0;end
        else begin p<=p+1'b1;state<=2;end
      end
      default:state<=0;
    endcase
  end
endmodule

