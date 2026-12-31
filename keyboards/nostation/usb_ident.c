/**
 * @file usb_ident.c
 * 試用版：讓主晶片的 USB FS（A11=D-、A12=D+）當主機，讀取對面裝置的識別資料。
 *
 * - 對裝置只發一種請求：GET_DESCRIPTOR（讀取），內容為裝置描述元與廠商、產品名稱字串。
 *   不設定位址、不啟用裝置（SET_CONFIGURATION），不碰序列埠控制線，所以不會重置或改變 ESP32。
 * - 偵測不到裝置時不會送出任何匯流排重置。
 * - 直接操作暫存器，不使用中斷，與鍵盤本身的 USB（OTG_HS）互相獨立。
 * - 電腦端指令（其他一律忽略、不回應）：
 *     FD 7C 00 位移  -> FD 7C AA 筆數 report 內容（每次最多 28 bytes）
 */

#include "nostation.h"
#include "amk_hal.h"
#include "cm_misc.h"
#include "timer.h"
#include "tusb.h"
#include "usb_common.h"

#define BOOT_MAGIC  0x41544B42      // 進 bootloader 的記號
#define PKT         32

#define FS_BASE     USB_OTG_FS_PERIPH_BASE
#define FS          USB_OTG_FS
#define FS_HOST     ((USB_OTG_HostTypeDef *)(FS_BASE + USB_OTG_HOST_BASE))
#define FS_HPRT     (*(__IO uint32_t *)(FS_BASE + USB_OTG_HOST_PORT_BASE))
#define FS_HC       ((USB_OTG_HostChannelTypeDef *)(FS_BASE + USB_OTG_HOST_CHANNEL_BASE))
#define FS_PCGCCTL  (*(__IO uint32_t *)(FS_BASE + USB_OTG_PCGCCTL_BASE))
#define FS_FIFO     (*(__IO uint32_t *)(FS_BASE + USB_OTG_FIFO_BASE))

// 寫 1 會清除（PENA 則是關閉埠）的位元，讀改寫時必須先遮掉
#define HPRT_W1C    (USB_OTG_HPRT_PENA | USB_OTG_HPRT_PCDET | USB_OTG_HPRT_PENCHNG | USB_OTG_HPRT_POCCHNG)

#define MAX_CYCLES  3               // 匯流排重置後重試的次數

enum { PH_WAIT, PH_SETTLE, PH_FORCE, PH_CONNECT, PH_DEBOUNCE, PH_RESET, PH_ENABLE, PH_RECOVER, PH_READ, PH_DONE };
enum { RES_CONNECTED = 1, RES_ENABLED = 2, RES_DEVICE = 4, RES_MANUF = 8, RES_PRODUCT = 16, RES_CORE_FAIL = 32 };
enum { PID_DATA0 = 0, PID_DATA1 = 2, PID_SETUP = 3 };
enum { X_OK, X_NAK, X_STALL, X_ERROR, X_TIMEOUT };

static struct __attribute__((packed)) {
    uint8_t  ver, phase, result, cycles;
    uint32_t core_id;               // GSNPSID
    uint32_t hprt_idle;             // 接上判斷當下
    uint32_t hprt_enabled;          // 重置後
    uint32_t hcint;                 // 最後一次交易的旗標
    uint8_t  xfer, stage;           // 最後一次交易的結果與階段
    uint8_t  dev_len, man_len, prod_len, mps;
    uint32_t ms;
    uint8_t  dev[18];
    uint8_t  man[80], prod[80];     // 字串描述元原文（UTF-16）
    uint32_t diag[4];               // 判斷主機模式當下的 GUSBCFG GINTSTS GCCFG GRSTCTL
    uint8_t  force_ms, force_tries; // 進入主機模式花的時間（ms，255=未成功）、設定次數
} rep = {.ver = 2, .force_ms = 255};

static bool     started;
static uint32_t t0, t_phase;

#define ELAPSED_US(c)  ((DWT->CYCCNT - (c)) / 168)

static void enter(uint8_t p)
{
    rep.phase = p;
    t_phase   = timer_read32();
}

static bool wait_clear(__IO uint32_t *reg, uint32_t mask, uint32_t us)
{
    const uint32_t c = DWT->CYCCNT;
    while (*reg & mask) if (ELAPSED_US(c) > us) return false;
    return true;
}

static void hprt_modify(uint32_t clear, uint32_t set)
{
    FS_HPRT = (FS_HPRT & ~(HPRT_W1C | clear)) | set;
}

// 選擇 PHY 並重置核心。重置後要等一段時間才能再設定（極海官方驅動等 50 ms），
// 太早寫入 GUSBCFG 會被忽略，核心就進不了主機模式。
static bool core_reset(void)
{
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_USB_OTG_FS_CLK_ENABLE();

    rep.core_id = *(__IO uint32_t *)(FS_BASE + 0x40);
    FS_PCGCCTL  = 0;
    FS->GAHBCFG = 0;                                        // 不用中斷、不用 DMA
    FS->GINTMSK = 0;
    FS->GUSBCFG |= USB_OTG_GUSBCFG_PHYSEL;                  // 內建全速 PHY
    const uint32_t c = DWT->CYCCNT;
    while (!(FS->GRSTCTL & USB_OTG_GRSTCTL_AHBIDL)) if (ELAPSED_US(c) > 10000) return false;
    FS->GRSTCTL |= USB_OTG_GRSTCTL_CSRST;
    return wait_clear(&FS->GRSTCTL, USB_OTG_GRSTCTL_CSRST, 10000);
}

static void force_host(void)
{
    FS->GCCFG |= USB_OTG_GCCFG_PWRDWN | USB_OTG_GCCFG_NOVBUSSENS;  // PHY 上電；不看 VBUS（A9 不動）
    FS->GUSBCFG = (FS->GUSBCFG & ~USB_OTG_GUSBCFG_FDMOD) | USB_OTG_GUSBCFG_PHYSEL | USB_OTG_GUSBCFG_FHMOD;
    rep.force_tries++;
}

static bool host_start(void)
{
    FS_HOST->HCFG = USB_OTG_HCFG_FSLSPCS_0;                 // PHY 時脈 48 MHz
    FS->GRXFSIZ   = 0x80;
    FS->DIEPTXF0_HNPTXFSIZ = 0x60 << 16 | 0x80;
    FS->HPTXFSIZ  = 0x40 << 16 | 0xE0;
    FS->GRSTCTL   = USB_OTG_GRSTCTL_TXFFLSH | 0x10 << USB_OTG_GRSTCTL_TXFNUM_Pos;
    if (!wait_clear(&FS->GRSTCTL, USB_OTG_GRSTCTL_TXFFLSH, 10000)) return false;
    FS->GRSTCTL   = USB_OTG_GRSTCTL_RXFFLSH;
    if (!wait_clear(&FS->GRSTCTL, USB_OTG_GRSTCTL_RXFFLSH, 10000)) return false;
    FS_HC[0].HCINTMSK = 0;
    FS_HC[0].HCINT    = 0xFFFFFFFF;
    FS->GINTSTS       = 0xFFFFFFFF;

    // 接上 PHY。之後腳位由 USB 核心控制：主機模式的 15k 下拉，沒有裝置時不驅動
    GPIO_InitTypeDef g = {0};
    g.Pin       = GPIO_PIN_11 | GPIO_PIN_12;
    g.Mode      = GPIO_MODE_AF_PP;
    g.Pull      = GPIO_NOPULL;
    g.Speed     = GPIO_SPEED_FREQ_VERY_HIGH;
    g.Alternate = GPIO_AF10_OTG_FS;
    HAL_GPIO_Init(GPIOA, &g);

    hprt_modify(0, USB_OTG_HPRT_PPWR);                      // 埠上電（只影響核心，板上沒有供電開關）
    return true;
}

// 關閉主機，腳位恢復為輸入
static void host_stop(void)
{
    hprt_modify(USB_OTG_HPRT_PPWR | USB_OTG_HPRT_PRST, 0);
    GPIOA->MODER &= ~(3u << 22 | 3u << 24);
    __HAL_RCC_USB_OTG_FS_CLK_DISABLE();
}

// 取出接收 FIFO。資料存進 buf，回傳收到的 bytes
static uint32_t drain_rx(uint8_t *buf, uint32_t room)
{
    uint32_t got = 0;
    while (FS->GINTSTS & USB_OTG_GINTSTS_RXFLVL) {
        const uint32_t s   = FS->GRXSTSP;
        const uint32_t cnt = s >> 4 & 0x7FF;
        if ((s >> 17 & 15) != 2) continue;                  // 只有「收到 IN 資料」才帶資料
        for (uint32_t i = 0; i < cnt; i += 4) {
            const uint32_t w = FS_FIFO;
            for (uint32_t k = 0; k < 4 && i + k < cnt; k++)
                if (got < room) buf[got++] = w >> 8 * k;
        }
    }
    return got;
}

static void channel_halt(void)
{
    if (FS_HC[0].HCCHAR & USB_OTG_HCCHAR_CHENA) {
        FS_HC[0].HCCHAR |= USB_OTG_HCCHAR_CHDIS | USB_OTG_HCCHAR_CHENA;
        const uint32_t c = DWT->CYCCNT;
        while (!(FS_HC[0].HCINT & USB_OTG_HCINT_CHH) && ELAPSED_US(c) < 2000) drain_rx(NULL, 0);
    }
    drain_rx(NULL, 0);
}

// 單一封包交易，位址 0、端點 0。NAK 會重試到逾時
static uint8_t transact(uint8_t pid, bool in, uint8_t *buf, uint32_t len, uint32_t *got)
{
    const uint32_t c0 = DWT->CYCCNT;
    uint8_t r = X_TIMEOUT;

    do {
        FS_HC[0].HCINT  = 0xFFFFFFFF;
        FS_HC[0].HCTSIZ = (uint32_t)pid << USB_OTG_HCTSIZ_DPID_Pos | 1u << USB_OTG_HCTSIZ_PKTCNT_Pos | (in ? rep.mps : len);
        FS_HC[0].HCCHAR = rep.mps | (in ? USB_OTG_HCCHAR_EPDIR : 0) | 1u << USB_OTG_HCCHAR_MC_Pos;   // 控制端點、位址 0
        FS_HC[0].HCCHAR |= USB_OTG_HCCHAR_CHENA;
        if (!in)
            for (uint32_t i = 0; i < len; i += 4) {
                uint32_t w = 0;
                memcpy(&w, buf + i, MIN(4, len - i));
                FS_FIFO = w;
            }

        uint32_t n = 0, f;
        const uint32_t c = DWT->CYCCNT;
        do {
            if (in) n += drain_rx(buf + n, len - n);
            f = FS_HC[0].HCINT;
        } while (!(f & (USB_OTG_HCINT_XFRC | USB_OTG_HCINT_CHH | USB_OTG_HCINT_STALL | USB_OTG_HCINT_NAK |
                        USB_OTG_HCINT_TXERR | USB_OTG_HCINT_BBERR | USB_OTG_HCINT_DTERR | USB_OTG_HCINT_AHBERR)) &&
                 ELAPSED_US(c) < 5000);
        rep.hcint = f;
        channel_halt();

        if (f & USB_OTG_HCINT_XFRC) { *got = n; return X_OK; }
        if (f & USB_OTG_HCINT_STALL) return X_STALL;
        r = f & USB_OTG_HCINT_NAK ? X_NAK : f ? X_ERROR : X_TIMEOUT;
        if (r != X_NAK) return r;
        const uint32_t c1 = DWT->CYCCNT;
        while (ELAPSED_US(c1) < 200) {}
    } while (ELAPSED_US(c0) < 50000);
    return r;
}

// 唯一會送出的請求：GET_DESCRIPTOR
static uint8_t get_descriptor(uint8_t type, uint8_t index, uint16_t lang, uint8_t *out, uint8_t want, uint8_t *len)
{
    uint8_t  setup[8] = {0x80, 6, index, type, lang & 0xFF, lang >> 8, want, 0};
    uint32_t n = 0, total = 0;
    uint8_t  pid = PID_DATA1;

    rep.stage = 0;
    rep.xfer  = transact(PID_SETUP, false, setup, 8, &n);
    if (rep.xfer != X_OK) return rep.xfer;

    rep.stage = 1;
    while (total < want) {
        n = 0;
        rep.xfer = transact(pid, true, out + total, want - total, &n);
        if (rep.xfer != X_OK) return rep.xfer;
        total += n;
        pid = pid == PID_DATA1 ? PID_DATA0 : PID_DATA1;
        if (type == 1 && total >= 8) rep.mps = out[7] ? out[7] : 8;   // 裝置描述元第 7 個 byte 是封包大小
        if (n < rep.mps) break;
    }
    *len = total;

    rep.stage = 2;
    rep.xfer  = transact(PID_DATA1, false, setup, 0, &n);   // 狀態階段：空封包
    return rep.xfer;
}

static bool read_ident(void)
{
    rep.mps = 64;                                           // 先假設 64；裝置較小時第一包就會告訴我們
    uint8_t x = get_descriptor(1, 0, 0, rep.dev, 18, &rep.dev_len);
    if (rep.dev_len >= 8 && rep.dev_len < 18 && rep.dev[0] == 18 && rep.mps < 18)
        x = get_descriptor(1, 0, 0, rep.dev, 18, &rep.dev_len);          // 用正確的封包大小重讀一次
    if (rep.dev_len < 18 || rep.dev[0] != 18 || rep.dev[1] != 1) return false;
    rep.result |= RES_DEVICE;
    if (x != X_OK) return true;
    if (rep.dev[14] && get_descriptor(3, rep.dev[14], 0x0409, rep.man, sizeof(rep.man), &rep.man_len) == X_OK) rep.result |= RES_MANUF;
    if (rep.dev[15] && get_descriptor(3, rep.dev[15], 0x0409, rep.prod, sizeof(rep.prod), &rep.prod_len) == X_OK) rep.result |= RES_PRODUCT;
    return true;
}

static void finish(void)
{
    host_stop();
    rep.ms = timer_elapsed32(t0);
    enter(PH_DONE);
}

// 主迴圈每圈呼叫一次
void misc_task_kb(void)
{
    if (!started) {
        started = true;
        t0 = timer_read32();
        enter(PH_WAIT);
    }

    // 初始化 RTC 時記號若被清掉就補回，確保下次重置會進 bootloader
    if (RTC->BKP0R != BOOT_MAGIC) magic_write(BOOT_MAGIC);

    const uint32_t el = timer_elapsed32(t_phase);
    switch (rep.phase) {
    case PH_WAIT:                                           // 先讓鍵盤自己的 USB 完成連線
        if (el < 3000) break;
        if (!core_reset()) { rep.result |= RES_CORE_FAIL; finish(); break; }
        enter(PH_SETTLE);
        break;
    case PH_SETTLE:
        if (el < 100) break;
        force_host();
        enter(PH_FORCE);
        break;
    case PH_FORCE:                                          // 切換成主機模式需要約 25 ms，最多等 200 ms
        rep.diag[0] = FS->GUSBCFG;
        rep.diag[1] = FS->GINTSTS;
        rep.diag[2] = FS->GCCFG;
        rep.diag[3] = FS->GRSTCTL;
        if (!(rep.diag[1] & USB_OTG_GINTSTS_CMOD)) {
            if (el <= 200) break;
            if (rep.force_tries < 3) { force_host(); enter(PH_FORCE); break; }
            rep.result |= RES_CORE_FAIL;
            finish();
            break;
        }
        if (rep.force_ms == 255) rep.force_ms = el;
        if (el < 60) break;                                 // 進入主機模式後再穩定一下
        if (!host_start()) { rep.result |= RES_CORE_FAIL; finish(); break; }
        enter(PH_CONNECT);
        break;
    case PH_CONNECT:
        rep.hprt_idle = FS_HPRT;
        if (rep.hprt_idle & USB_OTG_HPRT_PCSTS) enter(PH_DEBOUNCE);
        else if (el > 2000) finish();                       // 沒有裝置：什麼都不送就結束
        break;
    case PH_DEBOUNCE:
        rep.hprt_idle = FS_HPRT;
        if (!(rep.hprt_idle & USB_OTG_HPRT_PCSTS)) { enter(PH_CONNECT); break; }
        if (el < 200) break;
        rep.result |= RES_CONNECTED;
        rep.cycles++;
        hprt_modify(0, USB_OTG_HPRT_PRST);
        enter(PH_RESET);
        break;
    case PH_RESET:
        if (el < 60) break;
        hprt_modify(USB_OTG_HPRT_PRST, 0);
        enter(PH_ENABLE);
        break;
    case PH_ENABLE:
        rep.hprt_enabled = FS_HPRT;
        if (rep.hprt_enabled & USB_OTG_HPRT_PENA) {
            rep.result |= RES_ENABLED;
            // 低速裝置不可能是 ESP32-C3，只回報速度，不再往下讀
            if ((rep.hprt_enabled >> 17 & 3) != 1) { finish(); break; }
            FS_HOST->HCFG = USB_OTG_HCFG_FSLSPCS_0;
            FS_HOST->HFIR = 48000;                          // 幀間隔 1 ms；埠啟用後設定才有效
            hprt_modify(0, USB_OTG_HPRT_PENCHNG | USB_OTG_HPRT_PCDET);   // 清除旗標，不影響 PENA
            enter(PH_RECOVER);
        } else if (el > 200) {
            if (rep.cycles < MAX_CYCLES) enter(PH_DEBOUNCE);
            else finish();
        }
        break;
    case PH_RECOVER:
        if (el < 50) break;
        enter(PH_READ);
        break;
    case PH_READ:
        if (read_ident() || rep.cycles >= MAX_CYCLES) finish();
        else enter(PH_DEBOUNCE);
        break;
    default:
        break;
    }
}

// 取代 AMK 的空函式。一律回傳 true：其他電腦指令全部忽略，不會改到任何設定。
bool vial_process_kb(uint8_t *data, uint8_t length)
{
    static uint8_t out[PKT];

    if (length < 4 || data[0] != 0xFD || data[1] != 0x7C || data[2] != 0) return true;
    memset(out, 0, sizeof(out));
    out[0] = 0xFD;
    out[1] = 0x7C;
    out[2] = 0xAA;
    if (data[3] < sizeof(rep)) {
        out[3] = MIN(sizeof(rep) - data[3], PKT - 4);
        memcpy(&out[4], (const uint8_t *)&rep + data[3], out[3]);
    }
    tud_hid_n_report(ITF_NUM_VIAL, 0, out, sizeof(out));
    return true;
}

_Static_assert(sizeof(rep) <= 255, "位移只有 1 byte");
