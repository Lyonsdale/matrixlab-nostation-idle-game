/**
 * @file esp_link.c
 * 試用版（備份計畫第 1 階段）：讓 ESP32-C3 正常重開機一次，收下它經內建 USB 序列埠送出的訊息。
 *
 * - 主晶片以 USB FS（A11/A12）當主機，沿用 usb_ident.c 已在實機成功的流程。
 * - 對 ESP32 只會送出：讀描述元、設定位址、啟用裝置（標準連線步驟）、設定 DTR/RTS 控制線。
 *   DTR 永遠是 0，所以只會正常重開機，不會進下載模式。不送任何資料給它，也不寫入它的快閃。
 * - 流程：連線 -> 先聽 2 秒 -> 重開機一次 -> 收訊息到第 15 秒 -> 結束。
 * - 電腦端指令（其他一律忽略、不回應）：
 *     FD 7B 00 位移     -> FD 7B AA 筆數 report 內容
 *     FD 7B 01 位移(2)  -> FD 7B AA 筆數 訊息內容（每次最多 28 bytes）
 */

#include "usbh_cdc.h"
#include "cm_misc.h"
#include "tusb.h"

#define BOOT_MAGIC  0x41544B42      // 進 bootloader 的記號
#define PKT         32

#define MAX_CYCLES  6               // 匯流排重置的總次數上限
#define T_START     1500
#define T_BEFORE    2000            // 重開機前先聽多久
#define T_HOLD      200             // 重置維持時間（官方工具對內建 USB 用 200 ms）
#define T_END       15000           // 從開始算起，一定結束的時間
#define LOG_SIZE    16384

enum { PH_WAIT, PH_SETTLE, PH_FORCE, PH_CONNECT, PH_DEBOUNCE, PH_RESET, PH_ENABLE, PH_RECOVER, PH_SETUP,
       PH_BEFORE, PH_HOLD, PH_AFTER, PH_DONE };
enum { RES_CONNECTED = 1, RES_ENABLED = 2, RES_ESP = 4, RES_READY = 8, RES_REBOOT = 16, RES_CORE_FAIL = 32, RES_NOT_ESP = 64, RES_FULL = 128 };
static struct __attribute__((packed)) {
    uint8_t  ver, phase, result, cycles;
    uint32_t ms;
    uint16_t log_len, reboot_at;    // 訊息長度；重開機當下的位置
    uint32_t hprt, hcint;
    uint8_t  xfer, step;            // 最後一次控制傳輸的結果、連線進行到哪一步
    uint8_t  ep_in, cdc_itf, cfg_val, cfg_len;
    uint8_t  reenum, toggles;       // 重新連線次數、資料切換位元不符的次數
    uint16_t vid, pid;
    uint16_t packets;
} rep = {.ver = 1};

static uint8_t  logbuf[LOG_SIZE];
static bool     started, rebooted;
static uint32_t t0, t_phase;

// DTR 固定為 0，所以放開重置後一定是從快閃正常開機
#define set_rts(rts)  set_lines(false, rts)

static void enter(uint8_t p)
{
    rep.phase = p;
    t_phase   = timer_read32();
}

// 收下目前等待中的訊息
static void pump(void)
{
    static uint8_t p[64];
    for (uint32_t k = 0; k < 16; k++) {
        uint32_t n = 0;
        const uint8_t x = transact(lk.ep_in, 2, in_pid, true, p, sizeof(p), &n, 0);
        if (x == X_TOGGLE) {                                // 切換位元不符：這包被丟棄，裝置會換邊，我們維持不變
            rep.toggles++;
            continue;
        }
        if (x != X_OK) return;
        in_pid = in_pid == PID_DATA0 ? PID_DATA1 : PID_DATA0;
        rep.packets++;
        if (n > LOG_SIZE - rep.log_len) { n = LOG_SIZE - rep.log_len; rep.result |= RES_FULL; }
        memcpy(logbuf + rep.log_len, p, n);
        rep.log_len += n;
    }
}

static void finish(void)
{
    if (rep.phase == PH_HOLD) set_rts(false);
    host_stop();
    rep.ms = timer_elapsed32(t0);
    enter(PH_DONE);
}

// 連線失敗或中斷：還有次數就重來
static void retry(void)
{
    if (rep.cycles < MAX_CYCLES) enter(PH_CONNECT);
    else finish();
}

// 裝置重開機時可能短暫離線
static bool lost(void)
{
    if (port_up()) return false;
    rep.reenum++;
    retry();
    return true;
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

    if (rep.phase == PH_DONE) return;
    if (timer_elapsed32(t0) >= T_END) { finish(); return; }

    const uint32_t el = timer_elapsed32(t_phase);
    switch (rep.phase) {
    case PH_WAIT:
        if (el < T_START) break;
        if (!core_reset()) { rep.result |= RES_CORE_FAIL; finish(); break; }
        enter(PH_SETTLE);
        break;
    case PH_SETTLE:                                         // 重置後要先等，太早設定會被忽略
        if (el < 100) break;
        force_host();
        enter(PH_FORCE);
        break;
    case PH_FORCE:
        if (el < 60) break;
        if (!(FS->GINTSTS & USB_OTG_GINTSTS_CMOD)) {
            if (el > 500) { rep.result |= RES_CORE_FAIL; finish(); }
            break;
        }
        if (!host_start()) { rep.result |= RES_CORE_FAIL; finish(); break; }
        enter(PH_CONNECT);
        break;
    case PH_CONNECT:                                        // 等到 T_END 為止
        rep.hprt = FS_HPRT;
        if (rep.hprt & USB_OTG_HPRT_PCSTS) enter(PH_DEBOUNCE);
        break;
    case PH_DEBOUNCE:
        if (!(FS_HPRT & USB_OTG_HPRT_PCSTS)) { enter(PH_CONNECT); break; }
        if (el < 100) break;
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
        rep.hprt = FS_HPRT;
        if (rep.hprt & USB_OTG_HPRT_PENA) {
            rep.result |= RES_ENABLED;
            if ((rep.hprt >> 17 & 3) != 1) { rep.result |= RES_NOT_ESP; finish(); break; }
            FS_HOST->HCFG = USB_OTG_HCFG_FSLSPCS_0;
            FS_HOST->HFIR = 48000;                          // 幀間隔 1 ms；埠啟用後設定才有效
            hprt_modify(0, USB_OTG_HPRT_PENCHNG | USB_OTG_HPRT_PCDET);
            enter(PH_RECOVER);
        } else if (el > 200) retry();
        break;
    case PH_RECOVER:
        if (el < 50) break;
        enter(PH_SETUP);
        break;
    case PH_SETUP:
        if (setup_device()) { rep.result |= RES_ESP | RES_READY; enter(rebooted ? PH_AFTER : PH_BEFORE); }
        else if (lk.not_esp) { rep.result |= RES_NOT_ESP; finish(); }
        else retry();
        break;
    case PH_BEFORE:                                         // 先聽它平常會不會自己送訊息
        if (lost()) break;
        pump();
        if (el < T_BEFORE) break;
        rep.reboot_at = rep.log_len;
        // 整個流程只要求重開機一次。ESP32 可能一收到就離線而來不及回覆，
        // 所以不論結果如何都算已要求，絕不重送。
        rebooted = true;
        if (set_rts(true) || !port_up()) rep.result |= RES_REBOOT;
        enter(PH_HOLD);
        break;
    case PH_HOLD:
        if (lost()) break;
        if (el < T_HOLD) break;
        if (set_rts(false)) enter(PH_AFTER);
        else retry();                                       // 重新連線時 setup_device() 會再放開一次
        break;
    case PH_AFTER:
        if (lost()) break;
        pump();
        break;
    default:
        break;
    }
}

// 取代 AMK 的空函式。一律回傳 true：其他電腦指令全部忽略，不會改到任何設定。
bool vial_process_kb(uint8_t *data, uint8_t length)
{
    static uint8_t out[PKT];

    if (length < 5 || data[0] != 0xFD || data[1] != 0x7B || data[2] > 1) return true;
    const uint8_t *src = data[2] ? logbuf : (const uint8_t *)&rep;
    const uint32_t end = data[2] ? rep.log_len : sizeof(rep);
    const uint32_t off = data[2] ? (uint32_t)(data[3] | data[4] << 8) : data[3];

    if (rep.phase != PH_DONE && started) rep.ms = timer_elapsed32(t0);
    rep.hcint   = lk.hcint;
    rep.xfer    = lk.xfer;
    rep.step    = lk.step;
    rep.ep_in   = lk.ep_in;
    rep.cdc_itf = lk.cdc_itf;
    rep.cfg_val = lk.cfg_val;
    rep.cfg_len = lk.cfg_len;
    rep.vid     = lk.vid;
    rep.pid     = lk.pid;
    memset(out, 0, sizeof(out));
    out[0] = 0xFD;
    out[1] = 0x7B;
    out[2] = 0xAA;
    if (off < end) {
        out[3] = MIN(end - off, PKT - 4);
        memcpy(&out[4], src + off, out[3]);
    }
    tud_hid_n_report(ITF_NUM_VIAL, 0, out, sizeof(out));
    return true;
}
