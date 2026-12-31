/**
 * @file mcu_probe.c
 * 試用版：讀主晶片的識別碼、容量與快閃內容，經 raw HID 交給電腦。
 *
 * - 只讀取，不寫快閃、不動任何腳位，也不碰 ESP32（A11/A12 維持輸入）。
 * - 讀不到的位址（例如晶片沒有那麼大）會產生匯流排錯誤；讀取時先讓晶片忽略這種錯誤，再看有沒有發生，回報「讀不到」而不是當掉。
 * - 後段標記的比對由電腦端做（tools/mcu_probe.py），韌體不必知道標記放在哪裡。
 * - 電腦端指令（其他一律忽略、不回應）：
 *     FD 79 00                    -> FD 79 AA 版本 IDCODE(4) CPUID(4) OPTCR(4) 容量KB(2) 容量讀到沒(1) 保留(1) 經過毫秒(4)
 *     FD 79 01 長度 保留 位址(4)  -> FD 79 AA 長度 位址(4) 資料（最多 24）；FD 79 EE＝讀不到；FD 79 55＝不允許的範圍
 */

#include "nostation.h"
#include "amk_hal.h"
#include "cm_misc.h"
#include "timer.h"
#include "tusb.h"
#include "usb_common.h"

#define BOOT_MAGIC  0x41544B42      // 進 bootloader 的記號
#define PKT         32
#define CMD         0x79
#define CHUNK       24
#define FLASH_KB    0x1FFF7A22u     // 晶片記錄的快閃容量（KB）。STM32F405 與 APM32F405 的標頭檔都是這個位址

// 允許讀取的範圍：快閃最大可能的 1 MB、晶片識別碼與容量
static bool allowed(uint32_t a, uint32_t n)
{
    return n && n <= CHUNK && ((a >= 0x08000000u && a <= 0x08100000u - n) || (a >= 0x1FFF7A00u && a <= 0x1FFF7A30u - n));
}

// 讀 n 個位元組；發生匯流排錯誤就回傳 false
static __attribute__((noinline)) bool peek(uint32_t a, uint8_t *to, uint32_t n)
{
    const uint32_t ccr = SCB->CCR, mask = __get_FAULTMASK();
    SCB->CCR = ccr | SCB_CCR_BFHFNMIGN_Msk;     // FAULTMASK 設著時，資料讀取的匯流排錯誤只留下旗標，不觸發中斷
    __set_FAULTMASK(1);
    __DSB();
    __ISB();
    SCB->CFSR = SCB_CFSR_BUSFAULTSR_Msk;        // 寫 1 清除
    for (uint32_t i = 0; i < n; i++) to[i] = *(volatile const uint8_t *)(a + i);
    __DSB();
    const bool ok = !(SCB->CFSR & SCB_CFSR_BUSFAULTSR_Msk);
    SCB->CFSR = SCB_CFSR_BUSFAULTSR_Msk;
    __DSB();
    __set_FAULTMASK(mask);
    SCB->CCR = ccr;
    return ok;
}

// 主迴圈每圈呼叫一次：初始化 RTC 時記號若被清掉就補回，確保下次重置會進 bootloader
void misc_task_kb(void)
{
    if (RTC->BKP0R != BOOT_MAGIC) magic_write(BOOT_MAGIC);
}

// 取代 AMK 的空函式。一律回傳 true：其他電腦指令全部忽略，不會改到任何設定
bool vial_process_kb(uint8_t *data, uint8_t length)
{
    static uint8_t out[PKT];

    if (length < 9 || data[0] != 0xFD || data[1] != CMD || data[2] > 1) return true;
    memset(out, 0, sizeof(out));
    out[0] = 0xFD;
    out[1] = CMD;
    out[2] = 0xAA;
    if (data[2] == 0) {
        const uint32_t v[3] = {DBGMCU->IDCODE, SCB->CPUID, FLASH->OPTCR}, ms = timer_read32();
        out[3] = 1;
        memcpy(&out[4], v, 12);
        out[18] = peek(FLASH_KB, &out[16], 2);
        memcpy(&out[20], &ms, 4);
    } else {
        uint32_t a;
        const uint8_t n = data[3];
        memcpy(&a, &data[5], 4);
        memcpy(&out[4], &a, 4);
        if (!allowed(a, n)) out[2] = 0x55;
        else if (!peek(a, &out[8], n)) {
            memset(&out[8], 0, CHUNK);
            out[2] = 0xEE;
        } else out[3] = n;
    }
    tud_hid_n_report(ITF_NUM_VIAL, 0, out, sizeof(out));
    return true;
}
