module link(input clk,rx,wr,first,input [7:0] pixel,output uart,busy,
            output reg run=0,output reg filter_on=0,output cs_n,sclk,mosi,input miso,
            output reg [7:0] reply=0,output reg [1:0] gain_mode=0);
  // 115200 8N1. Each frame is "AIR8" followed by 32 x 24 unsigned luma bytes.
  reg [49:0] packet={50{1'b1}};
  reg [5:0] left=0;
  reg [7:0] divider=0;
  reg [2:0] synchronizer=7;
  reg [3:0] bits=0;
  reg [8:0] phase=0;
  reg [7:0] command=0;
  reg [6:0] spi=0;
  reg [7:0] shift=0;
  assign cs_n=spi==0;
  assign mosi=shift[7];
  assign sclk=spi!=0 && (spi[2:0]==0 || spi[2:0]>=5);
  assign busy=left!=0;
  assign uart=packet[0];
  function [9:0] byte_frame(input [7:0] c);
    byte_frame={1'b1,c,1'b0};
  endfunction
  always @(posedge clk) begin
    synchronizer<={synchronizer[1:0],rx};
    if(bits==0)begin
      if(synchronizer[2:1]==2'b10)begin phase<=311;bits<=9;end
    end else if(phase!=0) phase<=phase-1'b1;
    else begin
      phase<=207; bits<=bits-1'b1;
      if(bits>1)command<={synchronizer[2],command[7:1]};
      else if(synchronizer[2])case(command)
        "S":run<=1;
        "P":run<=0;
        "A":gain_mode<=0;
        "L":gain_mode<=1;
        "H":gain_mode<=2;
        "N":filter_on<=1;
        "R":filter_on<=0;
      endcase
    end
    if(wr)begin
      packet<=first ? {byte_frame(pixel),byte_frame("8"),byte_frame("R"),byte_frame("I"),byte_frame("A")}
                    : {{40{1'b1}},byte_frame(pixel)};
      divider<=207;left<=first ? 50 : 10;
      spi<=1;shift<=pixel;
    end else begin
      if(busy)begin
        if(divider==0)begin
          left<=left-1'b1;packet<={1'b1,packet[49:1]};divider<=207;
        end else divider<=divider-1'b1;
      end
      if(spi!=0)begin
        if(spi[2:0]==4)reply<={reply[6:0],miso};
        if(spi[2:0]==0)shift<={shift[6:0],1'b0};
        spi<=spi==65 ? 0 : spi+1'b1;
      end
    end
  end
endmodule
