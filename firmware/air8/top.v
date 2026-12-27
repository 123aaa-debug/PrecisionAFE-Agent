module air8(input clk,input [7:0] sd,output [7:0] tx,output [1:0] sck,cs,
 input rxd,output txd,input hpd,output [3:0] plus,minus,
 output ai_cs,ai_clk,ai_mosi,input ai_miso,output sync,mark,gain_hi);
 wire [1:0] gain_mode;
 wire cn,sk,valid,run,enhance,busy,wr;
 wire [95:0] data;
 wire [7:0] pixel,reply;
 wire [9:0] addr;
 acquisition adc(clk,sd,cn,sk,valid,data);
 assign cs={2{cn}};
 assign sck={2{sk}};
 beam image(clk,data,valid,run,enhance,busy,tx,sync,wr,addr,pixel,gain_mode,gain_hi);
 assign mark=wr && addr==0;
 link io(clk,rxd,wr,addr==0,pixel,txd,busy,run,enhance,ai_cs,ai_clk,ai_mosi,ai_miso,reply,gain_mode);
 display video(clk,wr,hpd,addr,pixel,reply,plus,minus);
endmodule
