/**
 * @file esp_query.c
 * 試用版（備份計畫第 2 階段）：讓 ESP32-C3 進入內建的下載模式，查保護狀態與快閃容量，
 * 並請它自己計算整顆快閃的 MD5（分段），用來判斷是否全部空白。
 *
 * - 只送出下面 op_allowed() 列出的唯讀指令。沒有任何寫入、抹除快閃、載入程式或燒錄 eFuse 的程式碼。
 * - 會寫的暫存器只有兩組，位址與數值都寫死，斷電即恢復：
 *   看門狗（wdt_regs[]），否則 ESP32 會在查詢途中重開機；
 *   快閃控制器（Q_ID_*），用來送出「讀取型號」命令 0x9F，不會改變快閃內容。
 * - 快閃沒接通時讀到的也全是 0xFF，和空白分不出來，所以計算前後各讀一次型號當對照。
 * - 下載模式只是記憶體裡的狀態。結束時會讓 ESP32 正常重開機；就算沒做到，拔插電源也會恢復。
 * - 電腦端指令（其他一律忽略、不回應）：
 *     FD 7A 00 位移(3)  -> FD 7A AA 筆數 report 內容（每次最多 28 bytes）
 *     FD 7A 01 位移(3)  -> 同上，內容為 scan（只有 ESP_DUMP）
 *     FD 7A 02 位移(3)  -> 同上，內容為讀出的磁區資料（只有 ESP_DUMP）
 *
 * ESP_WRITE（TRIAL=esp_flash）：OTA 計畫的寫入工具，**會寫入 ESP32 快閃**。連上後等電腦下工作：
 *     FD 7A 11 位移(3) 長度 資料   載入緩衝區（不回應）
 *     FD 7A 12 長度(4)             -> FD 7A AA crc32(4) 緩衝區的校驗碼
 *     FD 7A 20 工作 位址(4) 抹除長度(4) 資料長度(4) -> FD 7A AA / 55    工作見 J_*
 *     FD 7A 01 / 02                 讀工作狀態 job / 緩衝區（收訊息時為 ESP32 的文字）
 *   看門狗：電腦 5 秒內有下指令、且總時間未滿 10 分鐘才延長；否則照樣自動返回。
 *   其他編譯選項不含任何寫入或抹除的程式碼。
 *
 * ESP_DUMP（TRIAL=esp_dump）：改為逐一計算前 512 KB 每個 4 KB 磁區的 MD5，再把有內容的磁區讀出來。
 */

#include "usbh_cdc.h"
#include "cm_misc.h"
#include "tusb.h"

#define BOOT_MAGIC  0x41544B42      // 進 bootloader 的記號
#define PKT         32

#ifdef ESP_WRITE
#define MAX_CYCLES  120
#else
#define MAX_CYCLES  14              // 匯流排重置總次數上限（空白的 ESP32 本來就約每 2.7 秒重開機）
#endif
#define MAX_ENTER   4               // 要求進下載模式的次數上限
#define T_START     1500
#ifdef ESP_WRITE
#define T_END       600000          // 總時間上限
#define T_HOST      5000            // 電腦多久沒下指令就不再延長看門狗
#define T_IDLE      10000           // 電腦多久沒下指令就結束
#else
#define T_END       25000           // 從開始算起，一定結束的時間（自動返回約 33 秒）
#endif
#define CHUNK       0x80000         // 每段 512 KB
#define MAX_CHUNKS  16

enum { PH_WAIT, PH_SETTLE, PH_FORCE, PH_CONNECT, PH_DEBOUNCE, PH_RESET, PH_ENABLE, PH_RECOVER, PH_SETUP,
       PH_DL1, PH_DL2, PH_DL3, PH_QUERY, PH_EXIT, PH_DONE, PH_LOG };
enum { RES_CONNECTED = 1, RES_ESP = 2, RES_SYNC = 4, RES_SECINFO = 8, RES_SECURE_DL = 16, RES_SIZE = 32, RES_MD5_ALL = 64,
       RES_CORE_FAIL = 256, RES_NOT_ESP = 512, RES_CMD_FAIL = 1024, RES_TIMEOUT = 2048, RES_EXITED = 4096 };

// 查詢步驟，依序執行
enum { Q_SYNC, Q_SECINFO, Q_WDT0, Q_WDT1, Q_WDT2, Q_WDT3, Q_SWD_READ, Q_SWD_WRITE, Q_WDT4, Q_CAP, Q_VENDOR,
       Q_ATTACH, Q_ID_OLD1, Q_ID_OLD2, Q_ID_LEN, Q_ID_USR, Q_ID_CMD, Q_ID_CLR, Q_ID_GO, Q_ID_WAIT, Q_ID_GET, Q_ID_REST1, Q_ID_REST2,
       Q_PARAMS, Q_SCAN, Q_DUMP, Q_READ0, Q_READ1, Q_READ2, Q_MD5, Q_END,
       Q_IDLE, Q_WBEGIN, Q_WDATA, Q_JMD5 };     // 這一行只有 ESP_WRITE 使用

static struct __attribute__((packed)) {
    uint8_t  ver, phase, q, enters;
    uint8_t  cycles, reenum, toggles, seclen;
    uint16_t result, text_len;
    uint32_t ms;
    uint8_t  err_op, err_status, err_code, xfer;    // 失敗的指令、狀態、原因（0xFF=沒有回應）
    uint8_t  sec[24];                               // GET_SECURITY_INFO 原文
    uint32_t efuse3, efuse4, size;                  // 快閃容量與廠牌所在的 eFuse、判定的大小
    uint8_t  chunks, done;
    uint16_t chunk_kb;
    uint8_t  sample[3][64];                         // 0x0、0x8000、0x10000 各 64 bytes
    uint8_t  md5[MAX_CHUNKS][16];
    uint16_t md5_ms[MAX_CHUNKS];
    char     text[400];                             // 指令回應以外的文字
    uint32_t id[2];                                 // 快閃型號：計算校驗碼之前、之後
} rep = {.ver = 2, .chunk_kb = CHUNK / 1024};

static const uint32_t sample_at[3] = {0x0, 0x8000, 0x10000};

// ESP32-C3 看門狗暫存器（RTC_CNTL 0x60008000 起），與官方工具 disable_watchdogs() 相同
#define SWD_CONF    0x600080AC
static const struct { uint32_t reg, val; } wdt_regs[] = {
    {0x600080A8, 0x50D83AA1},       // 解鎖 RTC 看門狗
    {0x60008090, 0},                // 關閉
    {0x600080A8, 0},                // 上鎖
    {0x600080B0, 0x8F1D312A},       // 解鎖超級看門狗
    {0x600080B0, 0},                // 上鎖
};

// ESP32-C3 快閃控制器 SPI1，步驟與官方工具 run_spiflash_command(0x9F) 相同
#define ESP_SPI1(off)   (0x60002000u + (off))
#define ESP_SPI1_USR    (1u << 18)

#ifdef ESP_DUMP
#define SECTOR      4096u
#define SECTORS     128             // 只看前 512 KB；其餘已確認空白
#define DUMP_MAX    20              // 一次最多讀出的磁區數（80 KB）
static struct __attribute__((packed)) {
    uint8_t  ver, scanned, used, stored;            // 已掃描、有內容、已完整讀出的磁區數
    uint32_t len;                                   // 已讀出的 bytes
    uint8_t  sector[DUMP_MAX];                      // 讀出的是哪些磁區
    uint8_t  md5[SECTORS][16];
} scan = {.ver = 1};
static uint8_t  dump[DUMP_MAX * SECTOR];
static const uint8_t md5_blank[16] = {0x6A, 0xE5, 0x9E, 0x64, 0x85, 0x03, 0x77, 0xEE, 0x54, 0x70, 0xC8, 0x54, 0x76, 0x15, 0x51, 0xEA};      // 4 KB 全 0xFF
#endif

#ifdef ESP_WRITE
#define REGION      0x10000u        // 一次最多處理 64 KB，位址必須對齊
#define BLOCK       1024u           // 下載程式每次寫入的大小
enum { J_NONE, J_MD5, J_WRITE, J_RUN, J_DOWNLOAD, J_BOOT };
enum { JS_NONE, JS_RUN, JS_OK, JS_FAIL };
static struct __attribute__((packed)) {
    uint8_t  ver, ready, op, state;     // ready：已進下載模式且檢查通過，可以接受工作
    uint32_t addr, erase, len;
    uint16_t seq;                       // 已寫入的區塊數
    uint8_t  restarts, logging;
    uint32_t log_len;
    uint8_t  md5[16];
} job = {.ver = 3};
static uint8_t  buf[REGION];
static uint32_t t_host, t_feed;
#endif

static bool     started, in_dl, id_again;
static uint32_t old_usr, old_usr2;
static uint32_t t0, t_phase, t_cmd, swd_conf;
static uint8_t  cur_op, cur_rlen, tries;
static bool     waiting;
static uint8_t  frame[160];
static uint16_t frame_len;
static bool     in_frame, esc;

static void enter(uint8_t p)
{
    rep.phase = p;
    t_phase   = timer_read32();
}

static bool op_allowed(uint8_t op)
{
    switch (op) {
    case 0x08:                      // SYNC
    case 0x14:                      // GET_SECURITY_INFO
    case 0x0A:                      // READ_REG
    case 0x09:                      // WRITE_REG（只由看門狗與 Q_ID_* 步驟使用）
    case 0x0D:                      // SPI_ATTACH
    case 0x0B:                      // SPI_SET_PARAMS（只在記憶體內）
    case 0x0E:                      // READ_FLASH_SLOW
    case 0x13:                      // SPI_FLASH_MD5
#ifdef ESP_WRITE
    case 0x02:                      // FLASH_BEGIN（會抹除）
    case 0x03:                      // FLASH_DATA
#endif
        return true;
    }
    return false;
}

static bool bulk_out(const uint8_t *p, uint32_t len)
{
    static uint8_t b[64];
    while (len) {
        uint32_t n = MIN(len, 64), got;
        memcpy(b, p, n);
        const uint8_t x = transact(lk.ep_out, 2, out_pid, false, b, n, &got, 100000);
        if (x != X_OK) { rep.xfer = x; return false; }
        out_pid = out_pid == PID_DATA0 ? PID_DATA1 : PID_DATA0;
        p += n;
        len -= n;
    }
    return true;
}

static uint32_t slip_put(uint8_t *out, uint32_t n, uint8_t c)
{
    if (c == 0xC0)      { out[n++] = 0xDB; out[n++] = 0xDC; }
    else if (c == 0xDB) { out[n++] = 0xDB; out[n++] = 0xDD; }
    else out[n++] = c;
    return n;
}

static void expect(uint8_t op, uint8_t rlen)
{
    cur_op    = op;
    cur_rlen  = rlen;
    waiting   = true;
    in_frame  = esc = false;
    frame_len = 0;
    t_cmd     = timer_read32();
}

#ifdef ESP_WRITE
// 寫入一個 1 KB 區塊；校驗值由下載程式核對
static bool send_block(uint32_t seq)
{
    static uint8_t out[2 * (8 + 16 + BLOCK) + 2];
    const uint8_t *d = buf + seq * BLOCK;
    const uint32_t a[4] = {BLOCK, seq, 0, 0};
    uint32_t n = 0, sum = 0xEF;

    for (uint32_t i = 0; i < BLOCK; i++) sum ^= d[i];
    const uint8_t h[8] = {0, 0x03, (16 + BLOCK) & 0xFF, (16 + BLOCK) >> 8, sum, 0, 0, 0};
    if (!op_allowed(h[1])) return false;
    out[n++] = 0xC0;
    for (uint32_t i = 0; i < 8; i++) n = slip_put(out, n, h[i]);
    for (uint32_t i = 0; i < 16; i++) n = slip_put(out, n, ((const uint8_t *)a)[i]);
    for (uint32_t i = 0; i < BLOCK; i++) n = slip_put(out, n, d[i]);
    out[n++] = 0xC0;
    expect(h[1], 0);
    return bulk_out(out, n);
}
#endif

// 送出一個指令（SLIP 封裝）。rlen=回應中狀態之前的資料長度
static bool send_cmd(uint8_t op, const void *data, uint16_t len, uint8_t rlen)
{
    static uint8_t out[2 * (8 + 36) + 2];
    uint8_t  raw[8 + 36] = {0, op, len & 0xFF, len >> 8};
    uint32_t n = 0;

    if (!op_allowed(op) || len > 36) return false;
    memcpy(&raw[8], data, len);
    out[n++] = 0xC0;
    for (uint32_t i = 0; i < 8u + len; i++) n = slip_put(out, n, raw[i]);
    out[n++] = 0xC0;

    expect(op, rlen);
    return bulk_out(out, n);
}

static bool write_reg(uint32_t reg, uint32_t val)
{
    const uint32_t a[4] = {reg, val, 0xFFFFFFFF, 0};
    return send_cmd(0x09, a, sizeof(a), 0);
}

static bool q_send(void)
{
    static const uint8_t sync[36] = {0x07, 0x07, 0x12, 0x20, [4 ... 35] = 0x55};
    uint32_t a[6] = {0};

    switch (rep.q) {
    case Q_SYNC:    return send_cmd(0x08, sync, sizeof(sync), 0);
    case Q_SECINFO: return send_cmd(0x14, a, 0, 20);
    case Q_WDT0: case Q_WDT1: case Q_WDT2: case Q_WDT3:
        return write_reg(wdt_regs[rep.q - Q_WDT0].reg, wdt_regs[rep.q - Q_WDT0].val);
    case Q_SWD_READ:  a[0] = SWD_CONF; return send_cmd(0x0A, a, 4, 0);
    case Q_SWD_WRITE: return write_reg(SWD_CONF, swd_conf | 1u << 31);      // 自動餵超級看門狗
    case Q_WDT4:      return write_reg(wdt_regs[4].reg, wdt_regs[4].val);
    case Q_CAP:       a[0] = 0x60008850; return send_cmd(0x0A, a, 4, 0);    // eFuse BLOCK1 第 3 字
    case Q_VENDOR:    a[0] = 0x60008854; return send_cmd(0x0A, a, 4, 0);    // 第 4 字
    case Q_ATTACH:    return send_cmd(0x0D, a, 8, 0);
    case Q_ID_OLD1:   a[0] = ESP_SPI1(0x18); return send_cmd(0x0A, a, 4, 0);
    case Q_ID_OLD2:   a[0] = ESP_SPI1(0x20); return send_cmd(0x0A, a, 4, 0);
    case Q_ID_LEN:    return write_reg(ESP_SPI1(0x28), 24 - 1);                 // 讀回 24 bits
    case Q_ID_USR:    return write_reg(ESP_SPI1(0x18), 1u << 31 | 1u << 28);    // 只有命令與讀取，沒有位址與寫出資料
    case Q_ID_CMD:    return write_reg(ESP_SPI1(0x20), 7u << 28 | 0x9F);        // 8-bit 命令 0x9F
    case Q_ID_CLR:    return write_reg(ESP_SPI1(0x58), 0);
    case Q_ID_GO:     return write_reg(ESP_SPI1(0x00), ESP_SPI1_USR);
    case Q_ID_WAIT:   a[0] = ESP_SPI1(0x00); return send_cmd(0x0A, a, 4, 0);
    case Q_ID_GET:    a[0] = ESP_SPI1(0x58); return send_cmd(0x0A, a, 4, 0);
    case Q_ID_REST1:  return write_reg(ESP_SPI1(0x18), old_usr);
    case Q_ID_REST2:  return write_reg(ESP_SPI1(0x20), old_usr2);
    case Q_PARAMS:
        a[1] = rep.size; a[2] = 64 * 1024; a[3] = 4 * 1024; a[4] = 256; a[5] = 0xFFFF;
        return send_cmd(0x0B, a, 24, 0);
#ifdef ESP_DUMP
    case Q_SCAN:
        a[0] = scan.scanned * SECTOR; a[1] = SECTOR;
        return send_cmd(0x13, a, 16, 32);
    case Q_DUMP:
        a[0] = scan.sector[scan.len / SECTOR] * SECTOR + scan.len % SECTOR; a[1] = 64;
        return send_cmd(0x0E, a, 8, 64);
#endif
    case Q_READ0: case Q_READ1: case Q_READ2:
        a[0] = sample_at[rep.q - Q_READ0]; a[1] = 64;
        return send_cmd(0x0E, a, 8, 64);
#ifdef ESP_WRITE
    case Q_WBEGIN:
        job.seq = 0;
        a[0] = job.erase; a[1] = job.len / BLOCK; a[2] = BLOCK; a[3] = job.addr; a[4] = 0;     // 最後一欄：不加密
        return send_cmd(0x02, a, 20, 0);
    case Q_WDATA: return send_block(job.seq);
    case Q_JMD5:
        a[0] = job.addr; a[1] = job.erase;
        return send_cmd(0x13, a, 16, 32);
#endif
    case Q_MD5:
        a[0] = (uint32_t)rep.done * CHUNK; a[1] = CHUNK;
        return send_cmd(0x13, a, 16, 32);
    }
    return false;
}

static uint32_t q_timeout(void) { return rep.q == Q_SYNC ? 150 : rep.q == Q_MD5 ? 6000 : rep.q == Q_WBEGIN ? 10000 : rep.q == Q_WDATA || rep.q == Q_JMD5 ? 3000 : 800; }
static uint8_t  q_tries(void)   { return rep.q == Q_SYNC ? 12 : rep.q == Q_WBEGIN || rep.q == Q_WDATA ? 1 : 3; }     // 寫入不可單獨重送，失敗就整段重來

static uint8_t hex(uint8_t c) { return c <= '9' ? c - '0' : (c | 0x20) - 'a' + 10; }

static void parse_md5(uint8_t *out, const uint8_t *d)
{
    for (uint32_t i = 0; i < 16; i++) out[i] = hex(d[2 * i]) << 4 | hex(d[2 * i + 1]);
}

static void q_next(void)
{
    rep.q++;
    tries = 0;
}

// 收到成功的回應
static void q_done(uint32_t value, const uint8_t *d)
{
    switch (rep.q) {
    case Q_SYNC:
        rep.result |= RES_SYNC;
        break;
    case Q_SECINFO:
        memcpy(rep.sec, d, 20);
        rep.seclen  = 20;
        rep.result |= RES_SECINFO;
        if (d[0] & 1 << 2) {                                // 安全下載模式：禁止讀取，不再往下問
            rep.result |= RES_SECURE_DL;
            rep.q = Q_END;
            return;
        }
        break;
    case Q_SWD_READ: swd_conf = value; break;
    case Q_CAP: {
        static const uint8_t mb[8] = {0, 4, 2, 1, 8};
        const uint8_t m = mb[value >> 27 & 7];
        rep.efuse3 = value;
        rep.size   = (m ? m : 4) * 1024 * 1024;             // 沒標示容量時先當 4 MB
        rep.chunks = rep.size / CHUNK;
        if (m) rep.result |= RES_SIZE;
        break;
    }
    case Q_VENDOR: rep.efuse4 = value; break;
    case Q_ID_OLD1: old_usr = value; break;
    case Q_ID_OLD2: old_usr2 = value; break;
    case Q_ID_WAIT:
        if (value & ESP_SPI1_USR) return;                       // 還沒完成：同一步驟再問一次
        break;
    case Q_ID_GET: {
        const uint8_t cap = value >> 16 & 0xFF;             // 第 3 個 byte 是容量（2 的次方）
        rep.id[id_again] = value & 0xFFFFFF;
        if (!(rep.result & RES_SIZE) && cap >= 0x14 && cap <= 0x17) {
            rep.size    = 1u << cap;
            rep.chunks  = rep.size / CHUNK;
            rep.result |= RES_SIZE;
        }
        break;
    }
    case Q_ID_REST2:
        if (id_again) { rep.q = Q_END; return; }
        break;
    case Q_PARAMS:
#ifdef ESP_WRITE
        tries = 0;
        // 檢查通過才接受工作：型號有正常回報、4 MB、沒有任何保護
        if (rep.id[0] == 0 || rep.id[0] == 0xFFFFFF || rep.size != 0x400000 || !(rep.result & RES_SECINFO) || rep.sec[0] || rep.sec[1] || rep.sec[4]) {
            rep.result |= RES_CMD_FAIL;
            rep.q = Q_END;
            return;
        }
        job.ready = 1;
        rep.q     = Q_IDLE;
        if (job.state == JS_RUN) {                          // 中途重新連線：整段重做
            if (job.op == J_WRITE) rep.q = Q_WBEGIN;
            else if (job.op == J_MD5) rep.q = Q_JMD5;
            else job.state = JS_OK;                         // J_DOWNLOAD 完成
        }
        return;
#endif
#ifndef ESP_DUMP
        rep.q = Q_READ0 - 1;                                // 跳過 ESP_DUMP 專用步驟
#endif
        break;
#ifdef ESP_WRITE
    case Q_WBEGIN:
        tries = 0;
        rep.q = job.len ? Q_WDATA : Q_JMD5;                 // 只抹除時沒有資料
        return;
    case Q_WDATA:
        tries = 0;
        if (++job.seq >= job.len / BLOCK) rep.q = Q_JMD5;
        return;
    case Q_JMD5:
        parse_md5(job.md5, d);
        tries     = 0;
        job.state = JS_OK;                                  // 內容對不對由電腦比對 MD5
        rep.q     = Q_IDLE;
        return;
#endif
#ifdef ESP_DUMP
    case Q_SCAN:
        parse_md5(scan.md5[scan.scanned], d);
        if (memcmp(scan.md5[scan.scanned], md5_blank, 16)) {
            if (scan.used < DUMP_MAX) scan.sector[scan.used] = scan.scanned;
            scan.used++;
        }
        tries = 0;
        if (++scan.scanned < SECTORS) return;
        break;
    case Q_DUMP:
        memcpy(dump + scan.len, d, 64);
        scan.len   += 64;
        scan.stored = scan.len / SECTOR;
        tries = 0;
        return;
#endif
    case Q_READ0: case Q_READ1: case Q_READ2:
        memcpy(rep.sample[rep.q - Q_READ0], d, 64);
        break;
    case Q_MD5:
        parse_md5(rep.md5[rep.done], d);
        rep.md5_ms[rep.done] = timer_elapsed32(t_cmd);
        tries = 0;
        if (++rep.done < rep.chunks) return;                // 同一步驟，下一段
        rep.result |= RES_MD5_ALL;
        id_again = true;                                    // 再讀一次型號，確認快閃全程都有回應
        rep.q    = Q_ID_OLD1;
        return;
    }
    q_next();
}

static void q_fail(uint8_t status, uint8_t code)
{
    rep.err_op     = cur_op;
    rep.err_status = status;
    rep.err_code   = code;
#ifdef ESP_WRITE
    if (rep.q > Q_IDLE && job.state == JS_RUN) {
        tries = 0;
        if (job.op == J_WRITE && job.restarts < 3) { job.restarts++; rep.q = Q_WBEGIN; return; }
        job.state = JS_FAIL;
        rep.q     = Q_IDLE;
        return;
    }
#endif
    if (rep.q == Q_SECINFO) { q_next(); return; }           // 查不到保護狀態不影響後續
    rep.result |= RES_CMD_FAIL;
    rep.q = Q_END;
}

static void on_frame(void)
{
    if (!waiting || frame_len < 10 || frame[0] != 1 || frame[1] != cur_op) return;
    uint32_t value;
    memcpy(&value, &frame[4], 4);
    const uint8_t *d = &frame[8];
    const uint16_t n = frame_len - 8;
    waiting = false;
    // 狀態在資料之後；資料不足時，前兩個 byte 就是狀態
    const uint8_t *st = n >= cur_rlen + 2 ? d + cur_rlen : d;
    if (st[0] || n < cur_rlen + 2) q_fail(st[0], st[1]);
    else q_done(value, d);
}

static void on_byte(uint8_t c)
{
    if (c == 0xC0) {
        if (in_frame && frame_len) { in_frame = false; on_frame(); frame_len = 0; }
        else { in_frame = true; frame_len = 0; }
        esc = false;
    } else if (!in_frame) {
        if (rep.text_len < sizeof(rep.text)) rep.text[rep.text_len++] = c;
    } else if (c == 0xDB) {
        esc = true;
    } else {
        if (esc) { c = c == 0xDC ? 0xC0 : 0xDB; esc = false; }
        if (frame_len < sizeof(frame)) frame[frame_len++] = c;
    }
}

static void pump(bool keep)
{
    static uint8_t p[64];
    for (uint32_t k = 0; k < 16; k++) {
        uint32_t n = 0;
        const uint8_t x = transact(lk.ep_in, 2, in_pid, true, p, sizeof(p), &n, 0);
        if (x == X_TOGGLE) { rep.toggles++; continue; }     // 這包被丟棄，裝置會換邊
        if (x != X_OK) return;
        in_pid = in_pid == PID_DATA0 ? PID_DATA1 : PID_DATA0;
        if (keep) for (uint32_t i = 0; i < n; i++) on_byte(p[i]);
    }
}

#ifdef ESP_WRITE
// 收下 ESP32 正常執行時送出的文字
static void pump_log(void)
{
    static uint8_t p[64];
    for (uint32_t k = 0; k < 16; k++) {
        uint32_t n = 0;
        const uint8_t x = transact(lk.ep_in, 2, in_pid, true, p, sizeof(p), &n, 0);
        if (x == X_TOGGLE) { rep.toggles++; continue; }
        if (x != X_OK) return;
        in_pid = in_pid == PID_DATA0 ? PID_DATA1 : PID_DATA0;
        n = MIN(n, REGION - job.log_len);
        memcpy(buf + job.log_len, p, n);
        job.log_len += n;
    }
}
#endif

static void finish(void)
{
#ifdef ESP_WRITE
    job.ready = 0;
    if (job.state == JS_RUN) job.state = JS_FAIL;
#endif
    host_stop();
    rep.ms = timer_elapsed32(t0);
    enter(PH_DONE);
}

// 讓 ESP32 正常重開機，離開下載模式（與官方工具的 hard reset 相同）
static void leave(void)
{
    if (port_up() && lk.step == 6 && set_lines(false, true)) enter(PH_EXIT);
    else finish();
}

static void retry(void)
{
    if (rep.cycles < MAX_CYCLES) enter(PH_CONNECT);
    else finish();
}

static bool lost(void)
{
    if (port_up()) return false;
    rep.reenum++;
    retry();
    return true;
}

static void query(void)
{
    if (rep.q == Q_END) { leave(); return; }
#ifdef ESP_WRITE
    if (rep.q == Q_IDLE) {
        pump(false);
        if (job.state != JS_RUN) return;
        tries = 0;
        if (job.op == J_WRITE)    rep.q = Q_WBEGIN;
        else if (job.op == J_MD5) rep.q = Q_JMD5;
        else if (job.op == J_RUN) leave();                  // 重開機後改收訊息，見 PH_EXIT
        else job.state = JS_OK;                             // 已在下載模式
        return;
    }
#endif
#ifdef ESP_DUMP
    if (rep.q == Q_SCAN && scan.scanned >= SECTORS) q_next();               // 重新連線前就掃完了
    if (rep.q == Q_DUMP && !waiting && scan.stored >= MIN(scan.used, DUMP_MAX)) {
        rep.result |= RES_MD5_ALL;
        id_again = true;
        rep.q    = Q_ID_OLD1;
        tries    = 0;
    }
#endif
    if (rep.q == Q_MD5 && rep.done >= rep.chunks) { id_again = true; rep.q = Q_ID_OLD1; tries = 0; }   // 重新連線前就算完了
    if (waiting) {
        pump(true);
        if (waiting && timer_elapsed32(t_cmd) < q_timeout()) return;
        if (!waiting) return;                               // 已處理回應，下一圈送下一個
        waiting = false;
    }
    if (tries >= q_tries()) {
        if (rep.q == Q_SYNC && rep.enters < MAX_ENTER) { in_dl = false; enter(PH_DL1); set_lines(true, false); return; }
        q_fail(0xFF, 0xFF);
        return;
    }
    tries++;
    if (!q_send()) waiting = false;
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

#ifdef ESP_WRITE
    if (job.op == J_BOOT && job.state == JS_RUN) {          // 立刻回 bootloader（記號已在）
        if (rep.phase != PH_DONE) finish();
        wait_ms(20);
        NVIC_SystemReset();
    }
#endif
    if (rep.phase == PH_DONE) return;
    const uint32_t run = timer_elapsed32(t0), el = timer_elapsed32(t_phase);
    if (run >= T_END) { finish(); return; }
#ifdef ESP_WRITE
    const uint32_t quiet = timer_elapsed32(t_host);
    if (quiet < T_HOST && timer_elapsed32(t_feed) > 500) {  // 電腦還在下指令才延長看門狗
        t_feed   = timer_read32();
        IWDG->KR = 0xAAAA;
    }
    if (quiet > T_IDLE && (rep.phase == PH_LOG || (rep.phase == PH_QUERY && rep.q >= Q_IDLE && !waiting))) {
        if (rep.phase == PH_LOG) finish();
        else { job.op = J_NONE; leave(); }
        return;
    }
#endif
    if (run >= T_END - 1000 && rep.phase >= PH_DL1 && rep.phase <= PH_QUERY) {
        rep.result |= RES_TIMEOUT;
        leave();
        return;
    }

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
    case PH_CONNECT:
        if (FS_HPRT & USB_OTG_HPRT_PCSTS) enter(PH_DEBOUNCE);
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
        if (FS_HPRT & USB_OTG_HPRT_PENA) {
            if ((FS_HPRT >> 17 & 3) != 1) { rep.result |= RES_NOT_ESP; finish(); break; }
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
        if (!setup_device()) {
            if (lk.not_esp) { rep.result |= RES_NOT_ESP; finish(); }
            else retry();
            break;
        }
        rep.result |= RES_ESP;
        waiting = false;
        tries   = 0;
        if (rep.q != Q_END) rep.q = Q_SYNC;                 // 重新連線後從頭建立連線；已完成的分段不重做
        id_again = false;
#ifdef ESP_WRITE
        if (job.logging) { enter(PH_LOG); break; }
        job.ready = 0;
#endif
        if (in_dl) enter(PH_QUERY);
        else if (set_lines(true, false)) enter(PH_DL1);     // DTR=1：選擇下載模式
        else retry();
        break;

    // 控制線順序與官方工具 USBJTAGSerialReset 相同：(1,0) -> (1,1) -> (0,1) -> (0,0)
    case PH_DL1:
        if (lost()) break;
        pump(false);
        if (el < 100) break;
        if (rep.enters >= MAX_ENTER) { q_fail(0xFF, 0xFF); leave(); break; }
        rep.enters++;
        in_dl = true;                                       // 之後若離線，視為正在進入下載模式
        tries = 0;
        set_lines(true, true);
        set_lines(false, true);
        enter(PH_DL2);
        break;
    case PH_DL2:
        if (lost()) break;
        if (el < 100) break;
        set_lines(false, false);
        enter(PH_DL3);
        break;
    case PH_DL3:
        if (lost()) break;
        pump(true);
        if (el < 200) break;
        rep.q = rep.q == Q_END ? Q_END : Q_SYNC;
        enter(PH_QUERY);
        break;
    case PH_QUERY:
        if (lost()) break;
        query();
        break;
    case PH_EXIT:
        if (el < 200) break;
        if (port_up()) set_lines(false, false);
#ifdef ESP_WRITE
        if (job.op == J_RUN && job.state == JS_RUN) {
            job.state   = JS_OK;
            job.logging = 1;
            job.ready   = 0;
            job.log_len = 0;
            in_dl       = false;
            enter(PH_LOG);
            break;
        }
#endif
        rep.result |= RES_EXITED;
        finish();
        break;
#ifdef ESP_WRITE
    case PH_LOG:
        if (lost()) break;
        pump_log();
        if (job.state != JS_RUN) break;
        if (job.op == J_DOWNLOAD) {
            job.logging = 0;
            rep.enters  = 0;
            rep.q       = Q_SYNC;
            tries       = 0;
            waiting     = false;
            id_again    = false;
            if (set_lines(true, false)) enter(PH_DL1);
            else retry();
        } else job.state = JS_FAIL;                         // 收訊息時不能寫入
        break;
#endif
    default:
        break;
    }
}

// 取代 AMK 的空函式。一律回傳 true：其他電腦指令全部忽略，不會改到任何設定。
bool vial_process_kb(uint8_t *data, uint8_t length)
{
    static uint8_t out[PKT];

    if (length < 5 || data[0] != 0xFD || data[1] != 0x7A) return true;
#ifdef ESP_WRITE
    t_host = timer_read32();
    if (data[2] == 0x11 && length >= 31) {                  // 載入緩衝區
        const uint32_t o = data[3] | data[4] << 8 | data[5] << 16;
        if (!job.logging && job.state != JS_RUN && data[6] <= 24 && o + data[6] <= REGION) memcpy(buf + o, data + 7, data[6]);
        return true;
    }
    if (data[2] == 0x12 || data[2] == 0x20) {
        uint32_t a[3];
        memset(out, 0, sizeof(out));
        out[0] = 0xFD;
        out[1] = 0x7A;
        out[2] = 0x55;
        memcpy(a, data + (data[2] == 0x20 ? 4 : 3), sizeof(a));
        if (data[2] == 0x12 && a[0] <= REGION) {
            uint32_t c = 0xFFFFFFFF;
            for (uint32_t i = 0; i < a[0]; i++) {
                c ^= buf[i];
                for (uint32_t k = 0; k < 8; k++) c = c >> 1 ^ (0xEDB88320 & -(c & 1));
            }
            c = ~c;
            out[2] = 0xAA;
            memcpy(out + 3, &c, 4);
        } else if (data[2] == 0x20 && job.state != JS_RUN && data[3] >= J_MD5 && data[3] <= J_BOOT) {
            const uint8_t op = data[3];
            bool ok = op == J_BOOT || op == J_DOWNLOAD || op == J_RUN;
            // 範圍檢查：對齊 64 KB、不超過 4 MB、抹除範圍涵蓋資料
            if (op == J_MD5)   ok = a[1] && a[0] + a[1] <= 0x400000 && a[0] < 0x400000 && a[1] <= CHUNK;
            if (op == J_WRITE) ok = a[0] % REGION == 0 && a[0] < 0x400000 && a[1] && a[1] <= REGION && a[1] % 4096 == 0 && a[2] <= a[1] && a[2] % BLOCK == 0;
            if (op != J_BOOT && op != J_DOWNLOAD && !job.ready) ok = false;
            if (op == J_DOWNLOAD && !job.logging && !job.ready) ok = false;
            if (ok) {
                job.op       = op;
                job.addr     = a[0];
                job.erase    = a[1];
                job.len      = a[2];
                job.seq      = 0;
                job.restarts = 0;
                memset(job.md5, 0, sizeof(job.md5));
                job.state    = JS_RUN;
                out[2]       = 0xAA;
            }
        }
        tud_hid_n_report(ITF_NUM_VIAL, 0, out, sizeof(out));
        return true;
    }
#endif
    if (data[2] > 2) return true;
    const uint32_t off = data[3] | data[4] << 8 | (length > 5 ? data[5] << 16 : 0);
    const uint8_t *src = (const uint8_t *)&rep;
    uint32_t       end = sizeof(rep);
#ifdef ESP_WRITE
    if (data[2] == 1) { src = (const uint8_t *)&job; end = sizeof(job); }
    if (data[2] == 2) { src = buf; end = job.logging ? job.log_len : 0; }
#elif defined(ESP_DUMP)
    if (data[2] == 1) { src = (const uint8_t *)&scan; end = sizeof(scan); }
    if (data[2] == 2) { src = dump; end = scan.len; }
#else
    if (data[2]) end = 0;
#endif

    if (rep.phase != PH_DONE && started) rep.ms = timer_elapsed32(t0);
    memset(out, 0, sizeof(out));
    out[0] = 0xFD;
    out[1] = 0x7A;
    out[2] = 0xAA;
    if (off < end) {
        out[3] = MIN(end - off, PKT - 4);
        memcpy(&out[4], src + off, out[3]);
    }
    tud_hid_n_report(ITF_NUM_VIAL, 0, out, sizeof(out));
    return true;
}
