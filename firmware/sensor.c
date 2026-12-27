/* STM32F030F4P6, DS9773 / RM0360. Bare metal, 8 MHz HSI, no bootloader. */
#include <stdint.h>
#include "config.h"

#define REG(a) (*(volatile uint32_t *)(a))
#define BIT(i) (1u << (i))
#define CLK REG(0xe000e018)
#define MODER REG(0x48000000)
#define OTYPE REG(0x48000004)
#define IN REG(0x48000010)
#define SET REG(0x48000018)
#define HIGH(n) (SET = BIT(n))
#define LOW(n) (SET = BIT(16+(n)))
#define CR1 REG(0x40013800)
#define STATUS REG(0x4001381c)
#define TDR REG(0x40013828)
#define RDR REG(0x40013824)
#define IRQ_RX (BIT(5)|BIT(2))
#define IRQ_TX BIT(7)
#define IRQ_END BIT(6)
#define IDLE_BITS (10+EVEN+TWO_STOPS)
#define CHAR_TICKS ((8000000*IDLE_BITS+BAUD-1)/BAUD)
#define FRAME_GAP (BAUD > 19200 ? 14000 : CHAR_TICKS*7/2)
#define BYTE_GAP (CHAR_TICKS+(BAUD > 19200 ? 6000 : CHAR_TICKS*3/2))

void reset(void);
void usart(void);
static void restart(void) {
    REG(0xe000ed0c) = 0x05fa0004;
    for (;;) {}
}
__attribute__((used,section("VECTORS")))
const uintptr_t vectors[48] = {
    0x20001000, (uintptr_t)reset, (uintptr_t)restart, (uintptr_t)restart,
    [43] = (uintptr_t)usart
};

/* The only mutable storage is zeroed explicitly. ISR handles the line even
   while a sensor transfer is in progress. Only main publishes measurements. */
static struct {
    uint32_t prev, stamp, remainder;
    uint32_t count, errors, last, interval, peak, start, due;
    uint16_t history[32], raw, flags;
    int32_t value;
    uint8_t phase;
    volatile uint32_t rx_time;
    volatile uint16_t n, bad, pos, size;
    volatile uint8_t rx[256], tx[101];
} state;
#define S state
static inline uint32_t elapsed(uint32_t before) { return (before - CLK) & 0xffffff; }
static inline void wait_ticks(uint32_t ticks) {
    uint32_t v = CLK;
    while (elapsed(v) < ticks) {}
}
static uint32_t now(void) {
    uint32_t t = CLK;
    uint32_t d = ((S.prev - t) & 0xffffff) + S.remainder;
    S.prev = t;
    S.remainder = d & 7;
    return S.stamp += d >> 3;
}
static int due(uint32_t when) { return (int32_t)(now() - when) >= 0; }

enum { STARTUP=1, BUS=2, CONFIG=4, TIMEOUT=8, RANGE=16, FAULT=32, LATE=64 };
static void publish(uint16_t raw, int32_t value, uint16_t flags) {
    S.interval = S.count ? S.start-S.last : 0;
    S.last = S.start;
    if (S.interval > S.peak) S.peak = S.interval;
    if (S.interval > PERIOD_US + 180u) flags |= LATE;
    S.raw = raw;
    S.value = flags ? INT32_MIN : value;
    S.flags = flags;
    if (flags) ++S.errors;
    S.history[S.count++ & 31u] = flags ? 0x8000 : raw;
    S.phase = 0;
}

void usart(void) {
    uint32_t sr = STATUS;
    if (sr & 15) {
        REG(0x40013820) = sr & 15;
        S.bad = 1;
        S.rx_time = CLK;
    }
    if ((sr & BIT(5)) && (CR1 & BIT(5))) {
        uint8_t b = RDR;
        if (S.n && elapsed(S.rx_time) > BYTE_GAP) S.bad = 1;
        S.rx_time = CLK;
        if (S.n < sizeof S.rx) S.rx[S.n++] = b;
        else S.bad = 1;
    }
    if ((sr & IRQ_TX) && (CR1 & IRQ_TX)) {
        TDR = S.tx[S.pos++];
        if (S.pos == S.size) CR1 = (CR1 & ~IRQ_TX) | IRQ_END;
    } else if ((sr & IRQ_END) && (CR1 & IRQ_END)) {
        REG(0x40013820) = IRQ_END;
        LOW(4);
        CR1 = (CR1 & ~IRQ_END) | IRQ_RX;
        S.size = 0;
    }
}

uint16_t crc16(const volatile uint8_t *data, unsigned size) {
    uint16_t c = 0xffff;
    while (size--) c = (c>>8) ^ crc_table[(c ^ *data++) & 255u];
    return c;
}

static uint16_t word(unsigned i) {
    switch (i) {
    case 0: return PT100 ? 1 : 2;
    case 1: return S.flags;
    case 2: return S.raw;
    case 3: return (uint32_t)S.value >> 16;
    case 4: return S.value;
    case 5: return S.count >> 16;
    case 6: return S.count;
    case 7: return S.last >> 16;
    case 8: return S.last;
    case 9: return S.interval >> 16;
    case 10: return S.interval;
    case 11: return S.peak >> 16;
    case 12: return S.peak;
    case 13: return S.errors >> 16;
    case 14: return S.errors;
#if PT100
    case 15: return REFERENCE_OHM;
#else
    case 15: return RF_OHM/1000;
#endif
    default: return S.history[(S.count + i-16) & 31u];
    }
}

unsigned reply(const volatile uint8_t *q, unsigned len, volatile uint8_t *r) {
    if (len < 4 || q[0] != SLAVE || crc16(q,len)) return 0;
    unsigned n = 3;
    r[0] = SLAVE;
    r[1] = q[1] | 0x80;
    if (q[1] != 4) r[2] = 1;
    else if (len != 8) r[2] = 3;
    else {
        unsigned first = (q[2]<<8) | q[3], qty = (q[4]<<8) | q[5];
        if (qty == 0 || qty > 125) r[2] = 3;
        else if (first+qty > 48) r[2] = 2;
        else {
            r[1] = 4;
            r[2] = qty*2;
            for (unsigned i=0; i<qty; ++i) {
                uint16_t v = word(first+i);
                r[n++] = v >> 8;
                r[n++] = v;
            }
        }
    }
    uint16_t crc = crc16(r,n);
    r[n++] = crc;
    r[n++] = crc >> 8;
    return n;
}

static void serve(void) {
    if (S.size || !(S.n || S.bad) || elapsed(S.rx_time) < FRAME_GAP) return;
    if ((int32_t)(S.due-now()) < 680) return;
    unsigned n = S.n;
    uint32_t saved = S.rx_time;
    unsigned len = S.bad ? 0 : reply(S.rx,n,S.tx);
    __asm volatile("cpsid i" ::: "memory");
    if (saved == S.rx_time && !(STATUS & (BIT(16)|BIT(5)))) {
        S.bad = S.n = 0;
        if (len) {
            S.pos = 0;
            S.size = len;
            CR1 &= ~IRQ_RX;
            HIGH(4);
            wait_ticks(24);
            CR1 |= IRQ_TX;
        }
    }
    __asm volatile("cpsie i" ::: "memory");
}

#if PT100
#define SPI_SR REG(0x40013008)
#define SPI_DR (*(volatile uint8_t *)0x4001300c)
static void init_sensor(void) {
    HIGH(3);
    MODER |= BIT(6) | BIT(11) | BIT(13) | BIT(15);
    REG(0x48000008) |= BIT(10) | BIT(14);
    REG(0x40021018) |= BIT(12);
    (void)REG(0x40021018);
    REG(0x40013004) = BIT(12) | (7u<<8);
    REG(0x40013000) = BIT(9)|BIT(8)|BIT(6)|(3u<<3)|BIT(2)|BIT(0);
}

static int transfer(uint8_t addr, uint8_t *p, unsigned n) {
    uint32_t t = CLK;
    LOW(3);
    wait_ticks(16);
    for (unsigned i=0; i<=n; ++i) {
        while (!(SPI_SR & 2)) if (elapsed(t)>2400) goto fail;
        SPI_DR = i==0 ? addr : (addr & 128 ? p[i-1] : 0);
        while (!(SPI_SR & 1)) if (elapsed(t)>2400) goto fail;
        uint8_t b = SPI_DR;
        if (i && !(addr & 128)) p[i-1] = b;
    }
    while (SPI_SR & 128) if (elapsed(t)>2400) goto fail;
    wait_ticks(16);
    HIGH(3);
    wait_ticks(16);
    return 1;
fail:
    HIGH(3);
    wait_ticks(16);
    return 0;
}
static int config(uint8_t v) { return transfer(0x80,&v,1); }

__attribute__((noinline)) int32_t convert(uint16_t raw) {
    uint32_t r = raw * REFERENCE_OHM;
    unsigned lo=0, hi=sizeof cvd/sizeof cvd[0]-1;
    if (r<cvd[lo] || r>cvd[hi]) return INT32_MIN;
    while (lo+1<hi) {
        unsigned m = (lo+hi)/2;
        if (cvd[m]>r) hi=m;
        else lo=m;
    }
    uint32_t step = cvd[hi]-cvd[lo];
    return ((int32_t)lo-120)*1000 + (int32_t)(((r-cvd[lo])*1000+step/2)/step);
}

static void sensor(void) {
    if (!due(S.due)) return;
    uint16_t flags = BUS, code = 0;
    if (S.phase == 0) {
        S.start = now();
        uint8_t limits[4] = {HIGH_CODE>>7, (HIGH_CODE<<1)&255, LOW_CODE>>7, (LOW_CODE<<1)&255};
        uint8_t readback[4];
        if (!config(OFF) || !transfer(0x83,limits,4) || !transfer(3,readback,4)) goto done;
        for (unsigned i=0; i<4; ++i) if (readback[i]!=limits[i]) { flags=CONFIG; goto done; }
        if (!config(BIAS_CLEAR)) goto done;
        S.phase=1;
        S.due=now()+12200;
        return;
    }
    if (S.phase == 1) {
        if (!config(AUTO_FAULT)) goto done;
        S.phase=2;
        S.due=now()+1000;
        return;
    }
    if (S.phase == 2) {
        if (!config(ONE_SHOT)) goto done;
        S.phase=3;
        S.due=now()+CONVERSION_MS*1000+1000;
        return;
    }
    uint8_t d[3], fault;
    flags = IN & BIT(2) ? TIMEOUT : 0;
    if (!transfer(0,d,3) || !transfer(7,&fault,1)) { flags |= BUS; goto done; }
    code = (d[1]<<7) | (d[2]>>1);
    if (d[0] != (0x80|OFF)) flags |= CONFIG;
    if (fault || (d[2]&1)) flags |= FAULT | (fault<<8);
    if (code <= LOW_CODE || code >= HIGH_CODE) flags |= RANGE;
done:
    if (!config(OFF)) flags |= BUS;
    uint8_t status;
    if (!transfer(0,&status,1) || status != OFF) flags |= CONFIG;
    if (now()-S.start > ON_BUDGET_MS*990u) flags |= TIMEOUT;
    publish(code, convert(code), flags);
    S.due=S.start+PERIOD_US;
}
#else
/* Open-drain PA5/PA6. Use bounded clock stretching and avoid leaving SDA driven. */
static void init_sensor(void) {
    SET=BIT(5)|BIT(6);
    OTYPE |= BIT(5)|BIT(6);
    MODER |= BIT(10)|BIT(12);
}
static int raise_clock(void) {
    HIGH(5);
    uint32_t t=CLK;
    while (!(IN & BIT(5))) if (elapsed(t)>320) return 0;
    return 1;
}
static int start(void) {
    HIGH(6);
    wait_ticks(12);
    if (!raise_clock()) return 0;
    wait_ticks(12);
    if (!(IN & BIT(6))) return 0;
    LOW(6);
    wait_ticks(12);
    LOW(5);
    return 1;
}
static int bit(int b) {
    SET = b ? BIT(6) : BIT(22);
    wait_ticks(10);
    if (!raise_clock()) return -1;
    wait_ticks(9);
    int v = !!(IN & BIT(6));
    LOW(5);
    return v;
}
static int send_byte(unsigned b) {
    for (int i=7; i>=0; --i) if (bit((b>>i)&1)<0) return 0;
    return bit(1)==0;
}
static int ads(unsigned reg, uint16_t *v) {
    int ok=0;
    if (!start() || !send_byte(0x90) || !send_byte(reg&1)) goto stop;
    if (reg & 128) {
        ok = send_byte(*v>>8) && send_byte(*v&255);
    } else {
        if (!start() || !send_byte(0x91)) goto stop;
        uint16_t r=0;
        for (unsigned i=0; i<16; ++i) {
            int b=bit(1);
            if (b<0) goto stop;
            r=(r<<1)|b;
            if (i==7 && bit(0)<0) goto stop;
        }
        if (bit(1)<0) goto stop;
        *v=r;
        ok=1;
    }
stop:
    LOW(5);
    LOW(6);
    wait_ticks(12);
    if (!raise_clock()) ok=0;
    wait_ticks(12);
    HIGH(6);
    wait_ticks(14);
    return ok && (IN & BIT(6));
}

__attribute__((noinline)) int32_t convert(uint16_t raw) {
    int32_t p = (int16_t)raw * 6250;
    return (p + (p<0 ? -RF_OHM/20000 : RF_OHM/20000))/(RF_OHM/10000);
}
static void sensor(void) {
    if (!due(S.due)) return;
    uint16_t status=ADS_CONFIG, raw=0, flags=0;
    if (S.phase==0) {
        S.start=now();
        if (ads(129,&status)) {
            S.phase=1;
            S.due=now()+1360;
            return;
        }
        flags=BUS;
    } else if (!ads(1,&status)) flags=BUS;
    else if (!(status & 0x8000)) flags=TIMEOUT;
    else if (status != ADS_CONFIG) flags=CONFIG;
    else if (!ads(0,&raw)) flags=BUS;
    int32_t pa=convert(raw);
    if (raw==32767 || raw==32768 || pa>MAX_PA || pa < -NEG_PA) flags |= RANGE;
    publish(raw,pa,flags);
    S.due=S.start+PERIOD_US;
}
#endif

void reset(void) {
    for (unsigned i=0; i<sizeof S; ++i) ((volatile uint8_t *)&S)[i]=0;
    S.flags=STARTUP;
    S.value=INT32_MIN;
    REG(0x40021000) = (REG(0x40021000)&~(31u<<3)) | (TRIM<<3);
    REG(0xe000e014) = 0xffffff;
    CLK=0;
    REG(0xe000e010)=5;
    S.prev=CLK;
    REG(0x40021014) |= BIT(17);
    REG(0x40021018) |= BIT(14);
    (void)REG(0x40021018);
    LOW(4);
    REG(0x48000024) |= BIT(4)|BIT(8);
    MODER |= BIT(8)|BIT(19)|BIT(21);
    REG(0x4001380c)=(8000000+BAUD/2)/BAUD;
    REG(0x40013804)=TWO_STOPS ? BIT(13) : 0;
    CR1=IRQ_RX|BIT(3)|1|(EVEN ? BIT(12)|BIT(10) : 0);
    REG(0xe000e100)=BIT(27);
    init_sensor();
#if PT100
    (void)config(OFF);
#endif
    /* Independent watchdog, nominal 10 ms at 40 kHz LSI and prescaler 4.
       A reset attempts to drop BIAS immediately. It cannot repair a broken SPI link. */
    REG(0x40003000)=0xcccc;
    REG(0x40003000)=0x5555;
    REG(0x40003008)=99;
    S.due=now()+10000;
    for (;;) {
        sensor();
        serve();
        REG(0x40003000)=0xaaaa;
    }
}
