/**
 * 原廠韌體的外掛。沒有定義 AUTO_RETURN 時為正式版：一直執行，當掉會自動恢復（見 crash_check）。
 * 原廠程式不變，只有這幾處指到這裡（由 tools/make_plugin.py 修改）：
 *   重置向量          -> plugin_reset   先做救援檢查，再執行原廠開機
 *   0x080223D2 的呼叫 -> screen_hook    每圈呼叫一次，仍會執行原廠螢幕工作
 *   0x08023044 的呼叫 -> page0          「自訂圖」那一頁改由這裡畫滿整個螢幕
 *   磁碟的 5 個回呼   -> msc_*          ESP BOOT 時由外掛做假磁碟，其他時候照原廠（espdisk.c）
 *   0x0803251C 的呼叫 -> key_hook       自訂鍵：7E09 是 ESP BOOT，其他照原廠
 *   0x0802304A 的呼叫 -> page1          「時間」那一頁也一樣。要畫面時帶頁碼，由 ESP32 決定各頁畫什麼
 */
#include <string.h>
#include "espdisk.h"
#include "link.h"
#include "stock.h"

#ifndef DEMO
void draw_waiting(uint8_t state, bool hint);
#endif
#define REG(a)      (*(volatile uint32_t *)(a))
#define R_AHB1ENR REG(0x40023830)
#define RCC_APB1ENR REG(0x40023840)
#define RCC_BDCR    REG(0x40023870)
#define RCC_CSR     REG(0x40023874)
#define PWR_CR      REG(0x40007000)
#define RTC_BKP0R   REG(0x40002850)
#define RTC_TR      REG(0x40002800)
#define RTC_ISR     REG(0x4000280C)
#define BKP_CRASH   REG(0x4000288C)             // 連續當掉次數（高 16 位元為標記）。用第 15、16 號：原廠自己用 0、1 號
#define BKP_BEAT   REG(0x40002890)             // 心跳：主迴圈最後一次執行的時間（當日秒數）
#define BKP_DISK    REG(0x40002854)             // 原廠：1＝開機進磁碟模式，它自己讀到就清掉
#define BKP_ESP     REG(0x40002894)             // 第 17 號：這次的磁碟是 ESP BOOT。原廠只用 0、1 號
#define ESP_MAGIC   0x45535044u
#define GPIOB       0x40020400
#define GPIOC       0x40020800
#define IWDG        0x40003000
#define AIRCR       REG(0xE000ED0C)
#define BOOT_MAGIC  0x41544B42

void draw_frame(uint32_t dt, uint32_t send_ms, uint32_t fps);

extern uint32_t _sidata, _sdata, _edata, _sbss, _ebss;

static void delay(uint32_t n) { while (n--) __asm volatile("nop"); }

// 以下三個函式與 keyboards/nostation/nostation.c 的救援檢查相同（已在實機驗證）
static void backup_on(void)
{
    RCC_APB1ENR |= 1u << 28;
    (void)RCC_APB1ENR;
    PWR_CR |= 1u << 8;
    for (uint32_t i = 0; i < 10000 && !(PWR_CR >> 8 & 1); i++) {}
    if (!(RCC_BDCR & 3u << 8)) {
        RCC_CSR |= 1;
        for (uint32_t i = 0; i < 100000 && !(RCC_CSR >> 1 & 1); i++) {}
        RCC_BDCR |= 2u << 8;
    }
    RCC_BDCR |= 1u << 15;
}

static void write_magic(void)
{
    backup_on();
    for (uint32_t i = 0; i < 100; i++) {
        RTC_BKP0R = BOOT_MAGIC;
        delay(1000);
        if (RTC_BKP0R == BOOT_MAGIC) break;
    }
}

static void sys_reset(void)
{
    __asm volatile("dsb");
    AIRCR = 0x05FA0004 | (AIRCR & 0x700);
    for (;;) {}
}

static void watchdog_on(void)
{
    REG(IWDG)     = 0xCCCC;                     // 約 33 秒（LSI 誤差大，實際約 20–60 秒）
    REG(IWDG)     = 0x5555;
    REG(IWDG + 4) = 6;
    REG(IWDG + 8) = 0xFFF;
    for (uint32_t i = 0; i < 100000 && REG(IWDG + 12); i++) {}
    REG(IWDG)     = 0xAAAA;
}

#ifndef AUTO_RETURN
/**
 * 正式版的當掉恢復：主迴圈每圈延長看門狗，當掉就約 30 秒後自動重開機。連續當掉 3 次就停用外掛，
 * 以原廠功能運作（打字與設定照常），不進刷機模式；穩定 60 秒後歸零，下次開機再啟用外掛。
 * bootloader 會清掉重置原因，所以用心跳判斷：主迴圈停了 15 秒以上才重開機，就是當掉。
 * 原廠自己的重開機（例如電腦喚醒、快捷鍵進 bootloader）只間隔幾秒，不會誤判。
 */
#define CRASH_MARK  0x4E530000u
#define CRASH_MAX   3
#define STABLE_MS   60000

static uint32_t day_seconds(void)
{
    const uint32_t t = RTC_TR;
    return ((t >> 20 & 3) * 10 + (t >> 16 & 15)) * 3600 + ((t >> 12 & 7) * 10 + (t >> 8 & 15)) * 60 + (t >> 4 & 7) * 10 + (t & 15);
}

static void crash_check(void)
{
    backup_on();
    for (uint32_t i = 0; i < 1000000 && !(RTC_ISR >> 5 & 1); i++) {}        // 等時間暫存器同步
    const uint32_t v = BKP_CRASH, now = day_seconds();
    uint32_t n = v >> 16 == CRASH_MARK >> 16 ? v & 0xFFFF : 0;
    const uint32_t gap = (now + 86400 - BKP_BEAT % 86400) % 86400;
    if (v >> 16 == CRASH_MARK >> 16 && gap >= 15 && gap <= 120) n++;
    BKP_BEAT = now;
    if (n > CRASH_MAX) n = CRASH_MAX;
    BKP_CRASH = CRASH_MARK | n;
}

static void heartbeat(void)
{
    static uint32_t last, start;
    static bool stable;
    const uint32_t now = stock_millis();
    if (!start) start = now | 1;
    if (now - last < 500) return;
    last      = now;
    REG(IWDG) = 0xAAAA;
    RCC_APB1ENR |= 1u << 28;                    // 原廠可能關閉備份區寫入
    PWR_CR |= 1u << 8;
    BKP_BEAT = day_seconds();
    if (!stable && now - start > STABLE_MS) {
        stable    = true;
        BKP_CRASH = CRASH_MARK;
    }
}
#endif

void plugin_beat(void)
{
#ifndef AUTO_RETURN
    heartbeat();
#endif
}

void plugin_enter_disk(bool on)
{
    backup_on();
    BKP_ESP = on ? ESP_MAGIC : 0;
    stock_disk_mode(on);                        // 原廠：寫第 1 號、等電腦收完按鍵、重開機
}

static bool plugin_off;                         // 連續當掉後停用外掛，直到下次開機

static bool col_is(uint32_t level)
{
    for (uint32_t i = 0; i < 20; i++) {
        delay(1000);
        if ((REG(GPIOC + 0x10) & 1) != level) return false;
    }
    return true;
}

static void esc_check(void)
{
    const uint32_t ahb1 = R_AHB1ENR;
    R_AHB1ENR = ahb1 | 6;
    (void)R_AHB1ENR;
    __asm volatile("dsb");
    const uint32_t bm = REG(GPIOB), bo = REG(GPIOB + 0x14), cm = REG(GPIOC), cp = REG(GPIOC + 0xC);
    REG(GPIOC + 0xC)  = (cp & ~3u) | 1u;
    REG(GPIOC)        = cm & ~3u;
    REG(GPIOB + 0x18) = 1u << 11;
    REG(GPIOB)        = (bm & ~(3u << 22)) | 1u << 22;
    bool held = col_is(1);
    if (held) {
        REG(GPIOB + 0x18) = 1u << 27;
        held = col_is(0);
    }
    if (held) {
        write_magic();
        sys_reset();
    }
    REG(GPIOB)        = bm;
    REG(GPIOB + 0x14) = bo;
    REG(GPIOC)        = cm;
    REG(GPIOC + 0xC)  = cp;
    R_AHB1ENR       = ahb1;
}

/**
 * I2C 解卡（B8=SCL、B9=SDA）：若上次重置剛好打斷傳輸，溫濕度、時鐘或 USB 孔偵測晶片會把 SDA 拉住，
 * 原廠每圈都要等 100 ms 逾時，鍵盤反應變慢。標準做法是送時脈直到 SDA 放開，再送停止訊號。
 * 只用開漏輸出（只會拉低或放開），線路正常時什麼都不做。
 */
static void i2c_unstick(void)
{
    const uint32_t ahb1 = R_AHB1ENR;
    R_AHB1ENR = ahb1 | 2;
    (void)R_AHB1ENR;
    const uint32_t m = REG(GPIOB), t = REG(GPIOB + 4), p = REG(GPIOB + 0xC), o = REG(GPIOB + 0x14);
    REG(GPIOB + 0x18) = 3u << 8;                                // 先放開兩條線
    REG(GPIOB + 4)    = t | 3u << 8;                            // 開漏
    REG(GPIOB + 0xC)  = (p & ~(15u << 16)) | 5u << 16;          // 內部弱上拉
    REG(GPIOB)        = (m & ~(15u << 16)) | 5u << 16;          // 輸出
    delay(500);
    if (!(REG(GPIOB + 0x10) >> 9 & 1)) {
        for (int i = 0; i < 18 && !(REG(GPIOB + 0x10) >> 9 & 1); i++) {
            REG(GPIOB + 0x18) = 1u << 24;                       // SCL 低
            delay(200);
            REG(GPIOB + 0x18) = 1u << 8;                        // SCL 放開
            delay(200);
        }
        REG(GPIOB + 0x18) = 1u << 24;                           // 停止訊號：SCL 高時 SDA 由低變高
        delay(200);
        REG(GPIOB + 0x18) = 1u << 25;
        delay(200);
        REG(GPIOB + 0x18) = 1u << 8;
        delay(200);
        REG(GPIOB + 0x18) = 1u << 9;
        delay(200);
    }
    REG(GPIOB)        = m;
    REG(GPIOB + 4)    = t;
    REG(GPIOB + 0xC)  = p;
    REG(GPIOB + 0x14) = o;
    R_AHB1ENR       = ahb1;
}

__attribute__((section(".head"), used, noreturn)) void plugin_reset(void)
{
#ifdef AUTO_RETURN
    write_magic();
    if (RCC_CSR >> 29 & 1) {                    // 看門狗重置過卻又回到這裡
        RCC_CSR |= 1u << 24;
        sys_reset();
    }
    watchdog_on();                              // 從不延長：時間到就回到 bootloader
#endif
    esc_check();                                // 救援優先於其他一切
#ifndef AUTO_RETURN
    crash_check();
    watchdog_on();
#endif
    backup_on();
#ifdef ESPDISK_TRIAL
    BKP_DISK = 1;                               // 試用版：任何重開機都會回 bootloader，所以一開機就直接進 ESP BOOT
    const bool disk = true;
#else
    const bool disk = BKP_ESP == ESP_MAGIC && BKP_DISK == 1;
#endif
    BKP_ESP = 0;                                // 看到就清掉：之後怎麼重開機都回平常模式
    i2c_unstick();
    for (uint32_t *s = &_sidata, *d = &_sdata; d < &_edata;) *d++ = *s++;
    for (uint32_t *d = &_sbss; d < &_ebss;) *d++ = 0;
    espdisk_on = disk;
#ifndef AUTO_RETURN
    plugin_off = (BKP_CRASH & 0xFFFF) >= CRASH_MAX;             // 清完 .bss 才能設定
#endif
    STOCK_RESET();
    for (;;) {}
}

static uint8_t last_mode = 0xFF;

// 螢幕對比：經原廠韌體裡 u8g2 的顯示回呼送 81 xx；有變才送。這裡不設上限（ESP32 把關，它預設不超過原廠的 CF）。斷電或原廠重新初始化螢幕都會回到原廠的值
static uint8_t contrast_now = STOCK_CONTRAST;
uint8_t plugin_contrast(void) { return contrast_now; }
static void set_contrast(uint8_t v)
{
    if (v == contrast_now || ((const uint32_t *)STOCK_U8G2)[2] != STOCK_OLED_CB) return;      // 螢幕還沒初始化好就不送
    stock_oled_cb(STOCK_U8G2, 14, v, 0);
    contrast_now = v;
}
#define OURS(m) ((m) <= 1)                       // 第 0 頁（自訂圖）與第 1 頁（時間）由我們畫

__attribute__((used)) void screen_hook(void)
{
#ifdef AUTO_RETURN
    if (RTC_BKP0R != BOOT_MAGIC) write_magic();
#else
    heartbeat();
#endif
    if (espdisk_on) {                           // 停用外掛時 ESP BOOT 照樣能用：ESP32 有問題時就靠它重燒
        espdisk_task();
        return;
    }
    if (plugin_off) {
        stock_screen();
        return;
    }
    const uint8_t mode = STOCK_MODE;
    // 原廠其他頁只畫上面 56 行，離開我們的頁面時要先清掉整張
    if (OURS(last_mode) && !OURS(mode)) memset(STOCK_FB, 0, 1024);
    last_mode = mode;
    if (!OURS(mode)) set_contrast(STOCK_CONTRAST);           // 原廠自己畫的頁面用原廠的對比
#ifndef DEMO
    link_task();
    if (!OURS(mode)) link_take_frame(0xFF);     // 在原廠頁面時收到的畫面不留，免得切回來時先閃一張舊的
    link_keys();
    link_status();
    link_clock();
    link_remote();
    remote_task();
#endif
    stock_screen();
}

#define FRAME_MS 33                              // 每秒最多 30 張

#ifndef DEMO
// 畫面由 ESP32 提供；失聯時顯示備用畫面。page＝現在是第幾頁，要畫面時告訴 ESP32
static void our_page(uint8_t page)
{
    static uint32_t last, t_wait;
    const uint32_t now = stock_millis();
    const uint8_t *f = link_take_frame(page);   // 只收給這一頁的畫面；剛換頁時路上那一張是給別頁的，會被丟掉
    if (f) {
        memcpy(STOCK_FB, f, 1024);
        set_contrast(link_contrast());          // 在送畫面之前、同一個地方送，不會和送畫面撞在一起
        stock_oled_send(STOCK_U8G2);
    } else if (!link_alive() && now - t_wait >= 200) {
        t_wait = now;
        memset(STOCK_FB, 0, 1024);
        draw_waiting(link_state(), now > 12000 && !link_ever());     // 開機 12 秒還沒收過畫面：多半是 ESP32 沒有韌體，直接告訴使用者按哪顆鍵
        set_contrast(STOCK_CONTRAST);
        stock_oled_send(STOCK_U8G2);
    }
    if (now - last >= FRAME_MS) {
        last = now;
        link_request_frame(page);
    }
}

__attribute__((used)) void page0(void)
{
    if (plugin_off) stock_page0();
    else our_page(0);
}

__attribute__((used)) void page1(void)
{
    if (plugin_off) stock_page1();
    else our_page(1);
}
#else
__attribute__((used)) void page1(void) { stock_page1(); }      // 示範與校準版只接手自訂圖頁

__attribute__((used)) void page0(void)
{
    if (plugin_off) {
        stock_page0();
        return;
    }
    static uint32_t last, sec, count, fps, send_ms;
    const uint32_t now = stock_millis();
    if (now - last < FRAME_MS) return;
    const uint32_t dt = now - last;
    last = now;
    memset(STOCK_FB, 0, 1024);
    draw_frame(dt, send_ms, fps);
    const uint32_t t = stock_millis();
    stock_oled_send(STOCK_U8G2);
    send_ms = stock_millis() - t;
    count++;
    if (now - sec >= 1000) {
        fps   = count;
        count = 0;
        sec   = now;
    }
}
#endif
