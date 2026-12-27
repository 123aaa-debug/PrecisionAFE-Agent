// MCXN947VKLT, MCUXpresso SDK + NXP eIQ TFLM. Board startup supplies the configured
// Neutron interpreter and enables clocks, pin mux and IRQ vectors as in README.md.
#include <cstdint>
#include "fsl_lpspi.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
namespace air8 {
static tflite::MicroInterpreter* model;
static volatile int8_t frame[768];
static volatile unsigned count;
static volatile bool ready, collecting;
static volatile uint8_t response;
volatile uint32_t incomplete, invocations, overruns;
static bool tensor_ok(TfLiteTensor* t, unsigned bytes) {
    return t && t->type==kTfLiteInt8 && t->bytes==bytes && t->params.zero_point==0;
}
bool start(tflite::MicroInterpreter& allocated) {
    if (!tensor_ok(allocated.input(0),768) || !tensor_ok(allocated.output(0),3072)) return false;
    model=&allocated;
    lpspi_slave_config_t c;
    LPSPI_SlaveGetDefaultConfig(&c);
    c.bitsPerFrame=8;
    c.cpol=kLPSPI_ClockPolarityActiveHigh;
    c.cpha=kLPSPI_ClockPhaseFirstEdge;
    LPSPI_SlaveInit(LPSPI4,&c);
    LPSPI_WriteData(LPSPI4,0);
    LPSPI_EnableInterrupts(LPSPI4,kLPSPI_RxInterruptEnable);
    return true;
}
// Hook to the rising edge of SYNC. This arrives many ms before the first byte.
void sync_irq() {
    if(collecting && count!=768) ++incomplete;
    if(ready){ ++overruns; collecting=false; return; }
    count=0;
    collecting=true;
}
// Hook to the Flexcomm4 IRQ. Each byte has its own active-low PCS pulse.
void spi_irq() {
    while(LPSPI_GetStatusFlags(LPSPI4)&kLPSPI_RxDataReadyFlag) {
        uint8_t p=static_cast<uint8_t>(LPSPI_ReadData(LPSPI4));
        LPSPI_WriteData(LPSPI4,response);
        if(collecting && count<768) {
            frame[count++]=static_cast<int8_t>(p>>1);
            if(count==768){collecting=false; __DMB(); ready=true;}
        }
    }
}
// Called in the foreground loop. No inference or allocation in interrupt context.
bool poll() {
    if(!ready || !model) return false;
    __DMB();
    for(unsigned i=0;i<768;i++) model->input(0)->data.int8[i]=frame[i];
    __DMB();
    ready=false;
    if(model->Invoke()!=kTfLiteOk){response=0;return false;}
    ++invocations;
    int peak=0;
    for(unsigned i=0;i<3072;i++) {
        int v=model->output(0)->data.int8[i];
        if(v>peak) peak=v;
    }
    response=static_cast<uint8_t>(peak | (peak>=32?128:0));
    return true;
}
}
