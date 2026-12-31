/**
 * @file pin_survey.c
 * 試用版：被動偵測主晶片上原廠沒用到的腳位，找出可能接到 ESP32 的線。
 *
 * - 所有待查腳位始終是輸入，從不輸出。只切換晶片內部約 40k 歐姆的弱上拉／下拉。
 * - 0–4 秒：聽訊號變化；第 4 秒：做一次上拉／下拉／無 三種讀取；之後繼續聽到第 15 秒。
 * - 訊號變化的時間點存進記憶體，由電腦還原成序列資料。
 * - 電腦端指令（其他一律忽略、不回應）：
 *     FD 7D 00            -> FD 7D AA 版本 階段 腳位數 事件數(2) 經過毫秒(4)
 *     FD 7D 01 位移(2)    -> FD 7D AA 筆數 事件(每筆 4，最多 7 筆)
 *     FD 7D 02 腳位序號   -> FD 7D AA 腳位名(埠<<4|號) 讀值 變化次數(4) 最短脈衝週期(4) 首次毫秒(2) 末次毫秒(2)
 */

#include "nostation.h"
#include "amk_hal.h"
#include "cm_misc.h"
#include "timer.h"
#include "tusb.h"
#include "usb_common.h"

#define BOOT_MAGIC  0x41544B42      // 進 bootloader 的記號
#define PKT         32
#define T_CLASSIFY  4000
#define T_END       15000

#define EV_MAX      8192
#define EV_PER_PIN  3000            // 單一腳位一直跳動時，不讓它佔滿記錄
#define EV_GAP      31              // 事件序號 31：這裡之前有一段沒有取樣

#define US(x)       ((x) * 168u)    // 168 MHz

// 埠（0=A 1=B 2=C）與腳號
static const uint8_t pins[] = {
    0x01, 0x02, 0x03, 0x08, 0x09, 0x0A, 0x0B, 0x0C,
    0x10, 0x11, 0x1C, 0x1D,
    0x2A, 0x2B, 0x2C, 0x2D, 0x2E, 0x2F,
};
#define NPINS       (sizeof(pins))
static GPIO_TypeDef *const ports[3] = {GPIOA, GPIOB, GPIOC};

enum { PH_LISTEN, PH_LISTEN2, PH_DONE };
enum { PULL_NONE, PULL_UP, PULL_DOWN };

static struct {
    uint32_t edges, min_cyc, last_cyc;
    uint16_t first_ms, last_ms;
    uint8_t  level;                 // bit0 上拉 bit1 下拉 bit2 無
} st[NPINS];

static uint32_t ev[EV_MAX];         // [31:6] 週期/64、[5] 新電位、[4:0] 腳位序號
static uint16_t ev_n;
static uint16_t mask[3], prev[3];
static bool     started;
static uint8_t  phase;
static uint32_t t0, c0;

static void set_pull(uint32_t pull)
{
    for (uint32_t i = 0; i < NPINS; i++) {
        GPIO_TypeDef *g = ports[pins[i] >> 4];
        const uint32_t s = (pins[i] & 15) * 2;
        g->PUPDR = (g->PUPDR & ~(3u << s)) | (pull << s);
    }
}

static void delay_us(uint32_t us)
{
    const uint32_t c = DWT->CYCCNT;
    while (DWT->CYCCNT - c < US(us)) {}
}

static void snapshot(void)
{
    for (uint32_t p = 0; p < 3; p++) prev[p] = ports[p]->IDR & mask[p];
}

static void survey_start(void)
{
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();
    for (uint32_t i = 0; i < NPINS; i++) {
        mask[pins[i] >> 4] |= 1u << (pins[i] & 15);
        ports[pins[i] >> 4]->MODER &= ~(3u << (pins[i] & 15) * 2);   // 輸入
        st[i].min_cyc = UINT32_MAX;
    }
    set_pull(PULL_UP);
    delay_us(300);
    snapshot();
    t0 = timer_read32();
    c0 = DWT->CYCCNT;
}

static void classify(void)
{
    static const uint8_t order[3] = {PULL_UP, PULL_DOWN, PULL_NONE};
    for (uint32_t k = 0; k < 3; k++) {
        set_pull(order[k]);
        delay_us(1000);
        uint8_t high[NPINS] = {0};
        for (uint32_t n = 0; n < 9; n++) {                           // 取 9 次多數決
            for (uint32_t i = 0; i < NPINS; i++) high[i] += ports[pins[i] >> 4]->IDR >> (pins[i] & 15) & 1;
            delay_us(500);                                           // 拉開間隔，避免剛好碰上一段資料
        }
        for (uint32_t i = 0; i < NPINS; i++)
            if (high[i] >= 5) st[i].level |= 1u << k;
    }
    set_pull(PULL_UP);
    delay_us(300);
    snapshot();                                                      // 自己造成的變化不算
}

static void log_event(uint32_t now, uint32_t idx, uint32_t level)
{
    if (ev_n < EV_MAX) ev[ev_n++] = ((now - c0) >> 6) << 6 | level << 5 | idx;
}

// 取樣一小段；有變化就延長到安靜 0.5 ms 為止（最多 40 ms），讓一串序列資料不中斷
static void listen(void)
{
    const uint32_t begin = DWT->CYCCNT;
    uint32_t last = begin, now;
    bool active = false, first = true;

    do {
        const uint16_t cur[3] = {GPIOA->IDR & mask[0], GPIOB->IDR & mask[1], GPIOC->IDR & mask[2]};
        now = DWT->CYCCNT;
        if ((cur[0] ^ prev[0]) | (cur[1] ^ prev[1]) | (cur[2] ^ prev[2])) {
            const uint16_t ms = timer_elapsed32(t0);
            for (uint32_t i = 0; i < NPINS; i++) {
                const uint32_t p = pins[i] >> 4, b = pins[i] & 15;
                if (!((cur[p] ^ prev[p]) >> b & 1)) continue;
                if (!st[i].edges) st[i].first_ms = ms;
                else if (now - st[i].last_cyc < st[i].min_cyc && !first) st[i].min_cyc = now - st[i].last_cyc;
                st[i].last_cyc = now;
                st[i].last_ms  = ms;
                if (++st[i].edges <= EV_PER_PIN) {
                    if (!active) log_event(now, EV_GAP, first);      // 前面有空檔；level=1 表示這個變化的時間不準
                    active = true;
                    last   = now;
                    log_event(now, i, cur[p] >> b & 1);
                }
            }
            prev[0] = cur[0]; prev[1] = cur[1]; prev[2] = cur[2];
        }
        first = false;
    } while (now - begin < US(150) || (active && now - last < US(500) && now - begin < US(40000)));
}

// 主迴圈每圈呼叫一次
void misc_task_kb(void)
{
    if (!started) {
        started = true;
        survey_start();
    }

    // 初始化 RTC 時記號若被清掉就補回，確保下次重置會進 bootloader
    if (RTC->BKP0R != BOOT_MAGIC) magic_write(BOOT_MAGIC);

    if (phase == PH_DONE) return;
    const uint32_t el = timer_elapsed32(t0);
    if (phase == PH_LISTEN && el >= T_CLASSIFY) {
        classify();
        phase = PH_LISTEN2;
    } else if (el >= T_END) {
        phase = PH_DONE;
        return;
    }
    listen();
}

// 取代 AMK 的空函式。一律回傳 true：其他電腦指令全部忽略，不會改到任何設定。
bool vial_process_kb(uint8_t *data, uint8_t length)
{
    static uint8_t out[PKT];

    if (length < 5 || data[0] != 0xFD || data[1] != 0x7D || data[2] > 2) return true;
    memset(out, 0, sizeof(out));
    out[0] = 0xFD;
    out[1] = 0x7D;
    out[2] = 0xAA;
    if (data[2] == 0) {
        const uint32_t ms = started ? timer_elapsed32(t0) : 0;
        out[3] = 1;
        out[4] = phase;
        out[5] = NPINS;
        memcpy(&out[6], &ev_n, 2);
        memcpy(&out[8], &ms, 4);
    } else if (data[2] == 1) {
        const uint16_t off = data[3] | data[4] << 8;
        if (off < ev_n) {
            out[3] = MIN(ev_n - off, 7);
            memcpy(&out[4], &ev[off], out[3] * 4);
        }
    } else if (data[3] < NPINS) {
        const uint8_t i = data[3];
        out[3] = pins[i];
        out[4] = st[i].level;
        memcpy(&out[5], &st[i].edges, 4);
        memcpy(&out[9], &st[i].min_cyc, 4);
        memcpy(&out[13], &st[i].first_ms, 2);
        memcpy(&out[15], &st[i].last_ms, 2);
    } else {
        out[2] = 0x55;
    }
    tud_hid_n_report(ITF_NUM_VIAL, 0, out, sizeof(out));
    return true;
}
