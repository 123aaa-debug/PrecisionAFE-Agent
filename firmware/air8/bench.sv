// Behavioral bench. 24 MHz expressed as a 10-tick period. No vendor I/O or PLL model.
module bench;
 reg clk=0; always #5 clk=~clk;
 reg rxd=1;
 reg [7:0] sd=0;
 wire [95:0] data;
 wire cs,sck,valid,run,nn,busy,wr,frame,txd,ai_cs,ai_clk,ai_mosi;
 wire [7:0] tx,pixel,reply;
 wire [9:0] addr;
 wire [1:0] mode;
 wire gain_hi;
 integer transitions=0;
 always @(posedge gain_hi)begin
    if(im.timer!=7200 || tx!=0) $fatal(1,"gain switch timing");
    transitions=transitions+1;
 end
 acquisition adc(clk,sd,cs,sck,valid,data);
 beam im(clk,data,valid,run,nn,busy,tx,frame,wr,addr,pixel,mode,gain_hi);
 link bridge(clk,rxd,wr,addr==0,pixel,txd,busy,run,nn,ai_cs,ai_clk,ai_mosi,1'b0,reply,mode);
 reg [95:0] stimulus[0:12799];
 reg [7:0] expected[0:767];
 reg [95:0] word;
 integer i,strobe=0,serial_bit=0,pixels=0,spi_bytes=0,uart_bytes=0,errors=0,shots=0;
 initial begin
   $readmemh("stimulus.hex",stimulus);
   $readmemh("expected.hex",expected);
   repeat(400)@(posedge clk);
   if(tx!==0) $fatal(1,"unexpected startup emission");
   send("L");if(mode!=1)$fatal(1,"low");
   send("H");if(mode!=2)$fatal(1,"high");
   send("A");if(mode!=0)$fatal(1,"auto");
   send("S");
   repeat(3000000)@(posedge clk);
   $fatal(1,"frame timeout");
 end
 task send(input [7:0] c);
   integer j;
   begin
     rxd=0;repeat(208)@(negedge clk);
     for(j=0;j<8;j=j+1)begin rxd=c[j];repeat(208)@(negedge clk);end
     rxd=1;repeat(208)@(negedge clk);
   end
 endtask
 always @(negedge cs)begin
   sd=0;serial_bit=0;
   word=im.state==1 ? stimulus[im.shot*1600+im.index] : {8{12'd2048}};
 end
 always @(negedge sck)if(!cs)begin
   serial_bit=serial_bit+1;
   for(i=0;i<8;i=i+1) sd[i]=(serial_bit>=2 && serial_bit<=13)?word[12*i+13-serial_bit]:0;
 end
 reg [7:0] last=0;
 always @(negedge clk)begin
   if(tx!=0 && last==0)begin
     if(tx!==(8'b1<<(shots/4)))errors=errors+1;
     shots=shots+1;
   end
   last=tx;
   if(valid && im.state==1)begin
     if(data!==word)errors=errors+1;
     strobe=strobe+1;
   end
   if(wr)begin
     if(addr!==pixels || pixel!==expected[pixels])begin
       errors=errors+1;
       if(errors<10)$display("pixel %d got %d want %d",addr,pixel,expected[pixels]);
     end
     pixels=pixels+1;
   end
 end
 reg [7:0] byte_in;
 integer k;
 initial forever begin
   @(negedge txd);
   repeat(312)@(negedge clk);
   for(k=0;k<8;k=k+1)begin byte_in[k]=txd;repeat(208)@(negedge clk);end
   if(txd!==1)errors=errors+1;
   if(uart_bytes<4)begin
     case(uart_bytes)
       0:if(byte_in!="A")errors=errors+1;
       1:if(byte_in!="I")errors=errors+1;
       2:if(byte_in!="R")errors=errors+1;
       3:if(byte_in!="8")errors=errors+1;
     endcase
   end else if(byte_in!==expected[uart_bytes-4])errors=errors+1;
   uart_bytes=uart_bytes+1;
 end
 reg [7:0] sp;
 always @(posedge ai_clk)sp={sp[6:0],ai_mosi};
 always @(posedge ai_cs)if(pixels>0)begin
    if(sp!==expected[spi_bytes]) errors=errors+1;
    spi_bytes=spi_bytes+1;
 end
 initial begin
   wait(pixels==768);
   if(transitions!=8 || strobe!=12800 || shots!=32)errors=errors+1;
   $display("Acquired %0d x 8 samples with %0d burst cycles. Errors so far %0d",strobe,shots,errors);
   send("P");send("N");
   if(run!==0 || nn!==1 || tx!==0 || spi_bytes!=768 || uart_bytes!=772)errors=errors+1;
   send("R");if(nn!==0)errors=errors+1;
   $display("AIR8 result pixels=%0d SPI=%0d UART=%0d errors=%0d",pixels,spi_bytes,uart_bytes,errors);
   if(errors)$fatal(1,"mismatch");
   $finish;
 end
 reg de=0;
 reg [7:0] rgb=0;
 wire [9:0] stream;
 encode test_tmds(clk,de,1'b0,1'b0,rgb,stream);
 wire [7:0] q=stream[7:0]^{8{stream[9]}};
 wire [7:0] decoded={q[7:1]^q[6:0]^{7{!stream[8]}},q[0]};
 wire [7:0] result;
 pixel_net filter(rgb,8'd0,result);
 integer m;
 initial begin
   repeat(3)@(negedge clk);
   if(stream!==10'b1101010100)$fatal(1,"TMDS sync");
   de=1;
   for(m=0;m<256;m=m+1)begin
     rgb=m;@(negedge clk);
     if(decoded!==rgb)$fatal(1,"TMDS");
     if(m==0 && result!==0)$fatal(1,"filter zero");
     if(m==100 && result!==68)$fatal(1,"filter weight");
   end
   $display("256 TMDS bytes and activation vectors passed");
 end
endmodule
