/**
 * @file usbh_cdc.h
 * 試用版共用：在 A11/A12 當 USB 主機，連上 ESP32-C3 內建的 USB 序列埠。
 * 暫存器順序以極海官方驅動為準，已在實機驗證。只給單一 .c 檔引入，所以全部是 static。
 */
#pragma once

#include "nostation.h"
#include "amk_hal.h"
#include "timer.h"
#include "usb_common.h"
#include "wait.h"

#define FS_BASE     USB_OTG_FS_PERIPH_BASE
#define FS          USB_OTG_FS
#define FS_HOST     ((USB_OTG_HostTypeDef *)(FS_BASE + USB_OTG_HOST_BASE))
#define FS_HPRT     (*(__IO uint32_t *)(FS_BASE + USB_OTG_HOST_PORT_BASE))
#define FS_HC       ((USB_OTG_HostChannelTypeDef *)(FS_BASE + USB_OTG_HOST_CHANNEL_BASE))
#define FS_PCGCCTL  (*(__IO uint32_t *)(FS_BASE + USB_OTG_PCGCCTL_BASE))
#define FS_FIFO     (*(__IO uint32_t *)(FS_BASE + USB_OTG_FIFO_BASE))

// 寫 1 會清除（PENA 則是關閉埠）的位元，讀改寫時必須先遮掉
#define HPRT_W1C    (USB_OTG_HPRT_PENA | USB_OTG_HPRT_PCDET | USB_OTG_HPRT_PENCHNG | USB_OTG_HPRT_POCCHNG)

#define ESP_ADDR    1
#define ELAPSED_US(c)  ((DWT->CYCCNT - (c)) / 168)


enum { PID_DATA0 = 0, PID_DATA1 = 2, PID_SETUP = 3 };
enum { X_OK, X_NAK, X_STALL, X_ERROR, X_TIMEOUT, X_TOGGLE };

// 連線狀態
static struct {
    uint32_t hcint;                 // 最後一次交易的旗標
    uint8_t  xfer, step;            // 最後一次控制傳輸的結果、連線進行到哪一步
    uint8_t  ep_in, ep_out, cdc_itf, cfg_val, cfg_len;
    bool     not_esp;               // 對面不是 ESP32-C3 內建 USB
    uint16_t vid, pid;
} lk;

static uint8_t addr, in_pid, out_pid;   // 目前裝置位址、批次輸入與輸出的資料切換位元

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

// 停止通道。停止途中仍可能剛好收到資料，要一併收下，否則會漏字
static uint32_t channel_halt(uint8_t *buf, uint32_t room)
{
    uint32_t n = 0;
    if (FS_HC[0].HCCHAR & USB_OTG_HCCHAR_CHENA) {
        FS_HC[0].HCCHAR |= USB_OTG_HCCHAR_CHDIS | USB_OTG_HCCHAR_CHENA;
        const uint32_t c = DWT->CYCCNT;
        while (!(FS_HC[0].HCINT & USB_OTG_HCINT_CHH) && ELAPSED_US(c) < 2000) n += drain_rx(buf + n, room - n);
    }
    return n + drain_rx(buf + n, room - n);
}

static bool port_up(void)
{
    const uint32_t m = USB_OTG_HPRT_PCSTS | USB_OTG_HPRT_PENA;
    return (FS_HPRT & m) == m;
}

// 單一封包交易。ep_type: 0=控制 2=批次。裝置忙碌時重試到 nak_us 為止（0=只試一次）
static uint8_t transact(uint8_t ep, uint8_t ep_type, uint8_t pid, bool in, uint8_t *buf, uint32_t len, uint32_t *got, uint32_t nak_us)
{
    const uint32_t c0 = DWT->CYCCNT;
    uint8_t dummy[4];

    if (!buf) buf = dummy;
    for (;;) {
        if (!port_up()) return X_ERROR;                     // 裝置已離線，不再送出
        FS_HC[0].HCINT  = 0xFFFFFFFF;
        FS_HC[0].HCTSIZ = (uint32_t)pid << USB_OTG_HCTSIZ_DPID_Pos | 1u << USB_OTG_HCTSIZ_PKTCNT_Pos | (in ? 64 : len);
        FS_HC[0].HCCHAR = 64 | (uint32_t)ep << USB_OTG_HCCHAR_EPNUM_Pos | (in ? USB_OTG_HCCHAR_EPDIR : 0) |
                          (uint32_t)ep_type << USB_OTG_HCCHAR_EPTYP_Pos | 1u << USB_OTG_HCCHAR_MC_Pos |
                          (uint32_t)addr << USB_OTG_HCCHAR_DAD_Pos;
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
        n += channel_halt(in ? buf + n : NULL, in ? len - n : 0);
        f |= FS_HC[0].HCINT;
        lk.hcint = f;

        if (f & USB_OTG_HCINT_XFRC)  { *got = n; return X_OK; }
        if (f & USB_OTG_HCINT_STALL) return X_STALL;
        if (f & USB_OTG_HCINT_DTERR) return X_TOGGLE;
        if (!(f & USB_OTG_HCINT_NAK)) return f & ~USB_OTG_HCINT_CHH ? X_ERROR : X_TIMEOUT;
        if (ELAPSED_US(c0) >= nak_us) return X_NAK;
        const uint32_t c1 = DWT->CYCCNT;
        while (ELAPSED_US(c1) < 200) {}
    }
}

#define NAK_US 50000

// 控制傳輸。讀取時 out/want 為接收緩衝區；want=0 表示沒有資料階段
static uint8_t control(uint8_t type, uint8_t req, uint16_t value, uint16_t index, uint8_t *out, uint8_t want, uint8_t *len)
{
    uint8_t  setup[8] = {type, req, value & 0xFF, value >> 8, index & 0xFF, index >> 8, want, 0};
    uint32_t n = 0, total = 0;
    uint8_t  pid = PID_DATA1;

    lk.xfer = transact(0, 0, PID_SETUP, false, setup, 8, &n, NAK_US);
    if (lk.xfer != X_OK) return lk.xfer;
    while (total < want) {
        n = 0;
        lk.xfer = transact(0, 0, pid, true, out + total, want - total, &n, NAK_US);
        if (lk.xfer != X_OK) return lk.xfer;
        total += n;
        pid = pid == PID_DATA1 ? PID_DATA0 : PID_DATA1;
        if (n < 64) break;
    }
    if (len) *len = total;
    // 狀態階段的方向與資料階段相反
    lk.xfer = transact(0, 0, PID_DATA1, !want, NULL, 0, &n, NAK_US);
    return lk.xfer;
}

// 序列埠控制線。ESP32-C3 內建 USB：RTS=1 且 DTR=0 會停在重置
static bool set_lines(bool dtr, bool rts)
{
    return control(0x21, 0x22, (dtr ? 1 : 0) | (rts ? 2 : 0), lk.cdc_itf, NULL, 0, NULL) == X_OK;
}

// 標準連線步驟，並從描述元找出序列資料的輸入端點
static bool setup_device(void)
{
    static uint8_t d[255];
    uint8_t len = 0;

    addr = 0;
    lk.step = 1;
    if (control(0x80, 6, 0x0100, 0, d, 18, &len) != X_OK || len < 18) return false;
    lk.vid = d[8] | d[9] << 8;
    lk.pid = d[10] | d[11] << 8;
    lk.not_esp = lk.vid != 0x303A || lk.pid != 0x1001;
    if (lk.not_esp) return false;

    lk.step = 2;
    if (control(0x00, 5, ESP_ADDR, 0, NULL, 0, NULL) != X_OK) return false;
    addr = ESP_ADDR;
    wait_ms(10);

    lk.step = 3;
    if (control(0x80, 6, 0x0200, 0, d, sizeof(d), &len) != X_OK || len < 9) return false;
    lk.cfg_len = len;
    lk.cfg_val = d[5];
    lk.ep_in   = lk.ep_out = 0;
    uint8_t cls = 0;
    for (uint32_t i = 0; i + 2 <= len && d[i]; i += d[i]) {
        if (d[i + 1] == 4 && i + 9 <= len) {                // 介面：2=CDC 控制、10=CDC 資料
            cls = d[i + 5];
            if (cls == 2) lk.cdc_itf = d[i + 2];
        }
        if (d[i + 1] == 5 && i + 7 <= len && cls == 10 && (d[i + 3] & 3) == 2) {
            if (d[i + 2] & 0x80) lk.ep_in = d[i + 2] & 15;
            else lk.ep_out = d[i + 2] & 15;
        }
    }
    if (!lk.ep_in || !lk.ep_out) return false;

    lk.step = 4;
    if (control(0x00, 9, lk.cfg_val, 0, NULL, 0, NULL) != X_OK) return false;
    in_pid = out_pid = PID_DATA0;
    lk.step = 5;
    if (!set_lines(false, false)) return false;             // 確保沒有停在重置
    lk.step = 6;
    return true;
}
