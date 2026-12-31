/**
 * ESP BOOT 的假磁碟：開機磁區、目錄與說明檔都是現算的，電腦寫進來的內容不保存；
 * 每 512 bytes 自己認得出是不是 UF2（識別碼、位址、大小），湊滿 4 KB 就寫進 ESP32。順序有點亂沒關係（同時留 SLOTS 個 4 KB）。
 * 寫入在電腦等待回應的期間做完（TinyUSB 若回 0 會在原地重試、不回主迴圈，所以不能用「忙碌」），一次最多佔用幾個磁區的時間。
 * 磁碟格式照 work/espdisk/try.py：4096 bytes 磁區 × 8192，FAT16。
 */
#include <string.h>
#include "espdisk.h"
#include "stock.h"

#define DSEC     4096u
#define DCOUNT   8192u
#define FATS     4u                                 // 一份 FAT 佔幾個磁區，共兩份
#define ROOT     (1 + 2 * FATS)
#define FIRST    (ROOT + 4)                         // 512 個目錄項 = 4 個磁區
#define FAMILY   0xD42BA06Cu                        // ESP32-C3（UF2 官方清單）
#define FAMILY_MAIN 0x57755A57u                     // 主晶片的檔案，要拖到 BOOT
#define KEEP_LO  0x9000u                            // WiFi 設定與無線校正資料：檔案裡有也不寫
#define KEEP_HI  0x10000u
#define PAGE     256u
#define FLASH_MAX 0x1000000u                        // 位址先擋 16 MB，實際容量由 loader_write 再擋一次
#define SLOTS    8
#define PAGES_MAX 0x4000u                           // 4 MB / 256：記得哪些頁收過了

bool espdisk_on;
static uint8_t  state, reason;
static uint32_t total, tag, pages, t_write;         // 這個檔案：總塊數、內容的識別碼、已寫好幾頁；最近一次收到資料
static uint8_t  seen[PAGES_MAX / 8];
static struct { uint32_t addr; uint16_t mask; } slot[SLOTS];
static uint8_t  data[SLOTS][4096];

static const char note[] =
    "NOSTATION ESP BOOT\r\n\r\n"
    "This disk only takes the ESP32 .uf2 file. The keyboard screen shows the progress.\r\n"
    "The main chip's .uf2 goes to the other disk, BOOT.\r\n"
    "Do not unplug until it says DONE. If it fails, drag the file again.\r\n\r\n"
    "\xE9\x80\x99\xE5\x80\x8B\xE7\xA3\x81\xE7\xA2\x9F\xE5\x8F\xAA\xE6\x94\xB6"" ESP32 \xE7\x9A\x84"" .uf2 \xE6\xAA\x94\xEF\xBC\x8C\xE6\x8B\x96\xE9\x80\xB2\xE4\xBE\x86\xE5\xB0\xB1\xE6\x9C\x83\xE9\x96\x8B\xE5\xA7\x8B\xE7\x87\x92\xE9\x8C\x84\xEF\xBC\x8C\xE9\x80\xB2\xE5\xBA\xA6\xE7\x9C\x8B\xE9\x8D\xB5\xE7\x9B\xA4\xE8\x9E\xA2\xE5\xB9\x95\xE3\x80\x82\xE4\xB8\xBB\xE6\x99\xB6\xE7\x89\x87\xE7\x9A\x84\xE6\xAA\x94\xE6\xA1\x88\xE8\xAB\x8B\xE6\x8B\x96\xE5\x88\xB0"" BOOT\xE3\x80\x82""\r\n";    // 這個磁碟只收 ESP32 的 .uf2 檔，拖進來就會開始燒錄，進度看鍵盤螢幕。主晶片的檔案請拖到 BOOT。

static void put16(uint8_t *p, uint32_t v) { p[0] = v; p[1] = v >> 8; }

static void make_sector(uint32_t lba, uint8_t *b)
{
    memset(b, 0, DSEC);
    if (lba == 0) {
        static const uint8_t head[62] = {0xEB, 0x3C, 0x90, 'M', 'S', 'D', 'O', 'S', '5', '.', '0', DSEC & 0xFF, DSEC >> 8, 1, 1, 0, 2, 512 & 0xFF, 512 >> 8, DCOUNT & 0xFF, DCOUNT >> 8, 0xF8, FATS, 0,
                                         63, 0, 255, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x80, 0, 0x29, 'T', 'S', 'O', 'N', 'E', 'S', 'P', ' ', 'B', 'O', 'O', 'T', ' ', ' ', ' ', 'F', 'A', 'T', '1', '6', ' ', ' ', ' '};
        memcpy(b, head, sizeof(head));
        b[510] = 0x55;
        b[511] = 0xAA;
    } else if (lba == 1 || lba == 1 + FATS) {
        put16(b, 0xFFF8);
        put16(b + 2, 0xFFFF);
        put16(b + 4, 0xFFFF);                       // 第 2 個叢集：說明檔，只佔一個
    } else if (lba == ROOT) {
        static const uint8_t vol[12] = "ESP BOOT   \x08", txt[12] = "README  TXT\x01";
        memcpy(b, vol, 12);
        memcpy(b + 32, txt, 12);
        put16(b + 24, 0x5C9F);                      // 2026-12-31
        put16(b + 32 + 24, 0x5C9F);
        put16(b + 32 + 26, 2);
        put16(b + 32 + 28, sizeof(note) - 1);
    } else if (lba == FIRST) memcpy(b, note, sizeof(note) - 1);
}

static bool fail(uint8_t why) { state = ED_FAIL; reason = why; return false; }

static void show(void)
{
    static uint32_t last;
    static uint8_t  was = 0xFF, pct;
    const uint8_t p = total ? pages * 100 / total : 0;
    const uint32_t now = stock_millis();
    if (state == was && p == pct && now - last < 500) return;
    last = now; was = state; pct = p;
    memset(STOCK_FB, 0, 1024);
    draw_espdisk(state, p, reason);
    if (((const uint32_t *)STOCK_U8G2)[2] == STOCK_OLED_CB) stock_oled_send(STOCK_U8G2);      // 螢幕還沒初始化好就先不送
}

// 收一塊 512 bytes。不是 UF2 的（檔案配置表、目錄、系統自己的檔案）直接略過。回傳 false＝要讓電腦看到寫入失敗
static bool take(const uint8_t *b)
{
    uint32_t h[8], end, key;
    memcpy(h, b, 32);
    memcpy(&end, b + 508, 4);
    memcpy(&key, b + 32 + PAGE, 4);                 // 我們的檔案在內容後面多放 4 bytes：整份映像的 CRC32，分辨是不是同一個檔案
    if (h[0] != 0x0A324655 || h[1] != 0x9E5D5157 || end != 0x0AB16F30) return true;
    const bool quiet = stock_millis() - t_write > 1500;     // 失敗後電腦可能馬上重試同一筆；停了一陣子再來的才當作使用者重拖一次
    t_write = stock_millis();
    const uint32_t a = h[3];
    if (h[2] & 0x2000 && h[7] == FAMILY_MAIN) return fail(EF_MAIN);
    if (!(h[2] & 0x2000) || h[7] != FAMILY || h[4] != PAGE || a % PAGE || a >= FLASH_MAX || a / PAGE >= PAGES_MAX || !h[6] || h[6] > PAGES_MAX || h[5] >= h[6] || (a >= KEEP_LO && a < KEEP_HI)) return fail(EF_FILE);
    if (h[6] != total || key != tag || (state == ED_FAIL && quiet)) {      // 新的檔案，或失敗後從頭再拖一次
        total = h[6];
        tag   = key;
        pages = 0;
        memset(seen, 0, sizeof(seen));
        memset(slot, 0, sizeof(slot));
    } else if (state == ED_FAIL) return false;
    if (state != ED_DONE) state = ED_WRITE;
    const uint32_t pg = a / PAGE;
    if (seen[pg >> 3] >> (pg & 7) & 1) return true; // 同一塊又寫一次
    const uint32_t base = a & ~4095u;
    int k = -1;
    for (int i = 0; i < SLOTS; i++) {
        if (slot[i].mask && slot[i].addr == base) { k = i; break; }
        if (!slot[i].mask && k < 0) k = i;
    }
    if (k < 0) return fail(EF_ORDER);
    slot[k].addr = base;
    memcpy(data[k] + (a & 4095), b + 32, PAGE);
    slot[k].mask |= 1u << (pg & 15);
    seen[pg >> 3] |= 1u << (pg & 7);
    if (slot[k].mask != 0xFFFF) return true;
#ifndef ESPDISK_DRY
    if (!loader_write(base, data[k])) return fail(loader_task() == LD_READY ? EF_WRITE : EF_ESP);
#endif
    slot[k].mask = 0;
    pages += 16;
    if (pages >= total) state = ED_DONE;
    show();
    return true;
}

// ---- 取代原廠磁碟的四個回呼（TinyUSB 的 tud_msc_*_cb）。不是 ESP BOOT 時照原廠 ----
#define stock_capacity ((void (*)(uint8_t, uint32_t *, uint16_t *))0x08028D1D)
#define stock_inquiry  ((void (*)(uint8_t, uint8_t *, uint8_t *, uint8_t *))0x08028CA5)
#define stock_read     ((int32_t (*)(uint8_t, uint32_t, uint32_t, void *, uint32_t))0x08028D2D)
#define stock_write    ((int32_t (*)(uint8_t, uint32_t, uint32_t, uint8_t *, uint32_t))0x08028D49)

__attribute__((used)) void msc_capacity(uint8_t lun, uint32_t *count, uint16_t *size)
{
    if (!espdisk_on) { stock_capacity(lun, count, size); return; }
    *count = DCOUNT;
    *size  = DSEC;
}

__attribute__((used)) void msc_inquiry(uint8_t lun, uint8_t vid[8], uint8_t pid[16], uint8_t rev[4])
{
    if (!espdisk_on) { stock_inquiry(lun, vid, pid, rev); return; }
    memcpy(vid, "Matrix  ", 8);
    memcpy(pid, "ESP BOOT        ", 16);
    memcpy(rev, "1.0 ", 4);
}

__attribute__((used)) int32_t msc_read(uint8_t lun, uint32_t lba, uint32_t off, void *buf, uint32_t len)
{
    if (!espdisk_on) return stock_read(lun, lba, off, buf, len);
    if (off || len % DSEC || lba + len / DSEC > DCOUNT) return -1;      // 原廠的緩衝區剛好一個磁區，不會有零頭
    for (uint32_t i = 0; i < len / DSEC; i++) make_sector(lba + i, (uint8_t *)buf + i * DSEC);
    return len;
}

__attribute__((used)) int32_t msc_write(uint8_t lun, uint32_t lba, uint32_t off, uint8_t *buf, uint32_t len)
{
    if (!espdisk_on) return stock_write(lun, lba, off, buf, len);
    if (off || len % DSEC || lba + len / DSEC > DCOUNT) return -1;
    for (uint32_t i = 0; i < len; i += 512)
        if (!take(buf + i)) { show(); return -1; }
    return len;
}

// ---- 按鍵 ----
#define stock_custom_key ((bool (*)(uint16_t, uint8_t *))0x08022405)
__attribute__((used)) bool key_hook(uint16_t code, uint8_t *record)
{
    if (code != ESPDISK_KEYCODE) return stock_custom_key(code, record);
    if (record[5]) plugin_enter_disk(!espdisk_on);          // 第 5 個 byte＝按下（原廠也這樣看）；在 ESP BOOT 裡再按一次就離開
    return false;
}

void espdisk_leave(void) { plugin_enter_disk(false); }

void espdisk_task(void)
{
    static uint32_t t_done;
#ifndef ESPDISK_DRY
    if (state != ED_DONE) {
        const uint8_t l = loader_task();
        if (state == ED_CONNECT && l == LD_READY) state = ED_READY;
        if (state <= ED_READY && (l == LD_OFF || (l == LD_BUSY && stock_millis() > 20000))) fail(EF_ESP);
        if (state == ED_FAIL && reason == EF_ESP && l == LD_READY) state = ED_READY;      // 後來又連上了
    }
#else
    if (state == ED_CONNECT) state = ED_READY;
#endif
    show();
    if (state == ED_DONE && stock_millis() - t_write > 2000) {          // 等電腦把目錄也寫完再離開
        if (!t_done) {
            t_done = stock_millis() | 1;
#ifndef ESPDISK_DRY
            loader_run();
#endif
        }
#ifndef AUTO_RETURN
        if (stock_millis() - t_done > 1500) espdisk_leave();
#endif
    }
}
