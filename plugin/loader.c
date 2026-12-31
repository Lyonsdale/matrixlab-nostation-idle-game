/**
 * 經 A11/A12 的 USB 讓 ESP32-C3 進內建的下載模式，寫快閃並核對。
 * 指令與步驟和 keyboards/nostation/esp_query.c 相同（2026-12-24 起在實機用過多次），差別：一次一個 4 KB 磁區、MD5 在這裡算、
 * 指令改成「送出後等回應」。USB 主機程式是 usbh_cdc.h 的另一份副本，和 link.c 不會同時使用。
 * 只送下面用到的指令，不含燒錄 eFuse；看門狗與快閃控制器的暫存器設定斷電即恢復。
 */
#include "usbh_cdc.h"
#include "espdisk.h"
#include "stock.h"

#define SECTOR 4096u
#define BLOCK  1024u
#define ESP_SPI(off)  (0x60002000u + (off))
#define ESP_SPI_USR   (1u << 18)

enum { S_WAIT, S_SETTLE, S_FORCE, S_CONNECT, S_DEBOUNCE, S_RESET, S_ENABLE, S_RECOVER, S_SETUP, S_DL1, S_DL2, S_DL3, S_SYNC, S_INIT, S_READY, S_OFF };
enum { C_OK, C_FAIL, C_SILENT, C_LOST };
static uint8_t  ph, enters, syncs;
static bool     in_dl;
static uint32_t t_ph, flash_size;
static uint8_t  frame[80];
static uint16_t frame_len;
static bool     in_frame, esc, got;
static uint8_t  want_op;

static void go(uint8_t p) { ph = p; t_ph = stock_millis(); }

// ---- MD5 ----
static uint32_t rol(uint32_t v, uint32_t n) { return v << n | v >> (32 - n); }
static void md5(const uint8_t *d, uint32_t len, uint8_t out[16])      // len 必須是 64 的倍數
{
    static const uint32_t K[64] = {
        0xd76aa478,0xe8c7b756,0x242070db,0xc1bdceee,0xf57c0faf,0x4787c62a,0xa8304613,0xfd469501,0x698098d8,0x8b44f7af,0xffff5bb1,0x895cd7be,0x6b901122,0xfd987193,0xa679438e,0x49b40821,
        0xf61e2562,0xc040b340,0x265e5a51,0xe9b6c7aa,0xd62f105d,0x02441453,0xd8a1e681,0xe7d3fbc8,0x21e1cde6,0xc33707d6,0xf4d50d87,0x455a14ed,0xa9e3e905,0xfcefa3f8,0x676f02d9,0x8d2a4c8a,
        0xfffa3942,0x8771f681,0x6d9d6122,0xfde5380c,0xa4beea44,0x4bdecfa9,0xf6bb4b60,0xbebfbc70,0x289b7ec6,0xeaa127fa,0xd4ef3085,0x04881d05,0xd9d4d039,0xe6db99e5,0x1fa27cf8,0xc4ac5665,
        0xf4292244,0x432aff97,0xab9423a7,0xfc93a039,0x655b59c3,0x8f0ccc92,0xffeff47d,0x85845dd1,0x6fa87e4f,0xfe2ce6e0,0xa3014314,0x4e0811a1,0xf7537e82,0xbd3af235,0x2ad7d2bb,0xeb86d391};
    static const uint8_t R[4][4] = {{7, 12, 17, 22}, {5, 9, 14, 20}, {4, 11, 16, 23}, {6, 10, 15, 21}};
    uint32_t h[4] = {0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476}, w[16];
    for (uint32_t o = 0; o <= len; o += 64) {
        if (o < len) memcpy(w, d + o, 64);
        else { memset(w, 0, 64); w[0] = 0x80; w[14] = len << 3; w[15] = len >> 29; }
        uint32_t a = h[0], b = h[1], c = h[2], e = h[3];
        for (uint32_t i = 0; i < 64; i++) {
            const uint32_t r = i >> 4;
            const uint32_t f = r == 0 ? (b & c) | (~b & e) : r == 1 ? (e & b) | (~e & c) : r == 2 ? b ^ c ^ e : c ^ (b | ~e);
            const uint32_t g = (r == 0 ? i : r == 1 ? 5 * i + 1 : r == 2 ? 3 * i + 5 : 7 * i) & 15;
            const uint32_t t = e;
            e = c; c = b;
            b += rol(a + f + K[i] + w[g], R[r][i & 3]);
            a = t;
        }
        h[0] += a; h[1] += b; h[2] += c; h[3] += e;
    }
    memcpy(out, h, 16);
}

// ---- 指令 ----
static uint32_t slip(uint8_t *o, uint32_t n, uint8_t c)
{
    if (c == 0xC0 || c == 0xDB) { o[n++] = 0xDB; o[n++] = c == 0xC0 ? 0xDC : 0xDD; }
    else o[n++] = c;
    return n;
}

static bool bulk(const uint8_t *p, uint32_t len)
{
    static uint8_t b[64];
    while (len) {
        uint32_t n = MIN(len, 64), x;
        memcpy(b, p, n);
        if (transact(lk.ep_out, 2, out_pid, false, b, n, &x, 100000) != X_OK) return false;
        out_pid = out_pid == PID_DATA0 ? PID_DATA1 : PID_DATA0;
        p += n;
        len -= n;
    }
    return true;
}

static void on_byte(uint8_t c)
{
    if (c == 0xC0) {
        if (in_frame && frame_len) {
            in_frame = false;
            if (frame_len >= 10 && frame[0] == 1 && frame[1] == want_op) got = true;
            else frame_len = 0;
        } else { in_frame = true; frame_len = 0; }
        esc = false;
    } else if (in_frame) {
        if (c == 0xDB) { esc = true; return; }
        if (esc) { c = c == 0xDC ? 0xC0 : 0xDB; esc = false; }
        if (frame_len < sizeof(frame)) frame[frame_len++] = c;
    }
}

static void pump(bool keep)
{
    static uint8_t p[64];
    for (uint32_t k = 0; k < 16 && !(keep && got); k++) {
        uint32_t n = 0;
        const uint8_t x = transact(lk.ep_in, 2, in_pid, true, p, sizeof(p), &n, 0);
        if (x == X_TOGGLE) continue;
        if (x != X_OK) return;
        in_pid = in_pid == PID_DATA0 ? PID_DATA1 : PID_DATA0;
        for (uint32_t i = 0; keep && i < n; i++) on_byte(p[i]);
    }
}

// 送一個指令並等回應。head 與 body 依序送出；rlen＝回應裡狀態之前的資料長度，放進 out；val＝回應的數值
static uint8_t cmd(uint8_t op, const void *head, uint32_t hlen, const uint8_t *body, uint32_t blen, uint32_t rlen, uint8_t *out, uint32_t *val, uint32_t ms)
{
    static uint8_t o[2 * (8 + 36 + BLOCK) + 2];
    const uint32_t len = hlen + blen;
    uint32_t n = 0, sum = 0;
    if (body) { sum = 0xEF; for (uint32_t i = 0; i < blen; i++) sum ^= body[i]; }
    const uint8_t h[8] = {0, op, len & 0xFF, len >> 8, sum};
    o[n++] = 0xC0;
    for (uint32_t i = 0; i < 8; i++)    n = slip(o, n, h[i]);
    for (uint32_t i = 0; i < hlen; i++) n = slip(o, n, ((const uint8_t *)head)[i]);
    for (uint32_t i = 0; i < blen; i++) n = slip(o, n, body[i]);
    o[n++] = 0xC0;
    want_op  = op;
    in_frame = esc = got = false;
    frame_len = 0;
    if (!bulk(o, n)) return port_up() ? C_FAIL : C_LOST;
    const uint32_t t = stock_millis();
    while (!got) {
        plugin_beat();
        if (!port_up()) return C_LOST;
        pump(true);
        if (!got && stock_millis() - t > ms) return C_SILENT;
    }
    const uint32_t dn = frame_len - 8;
    if (dn < rlen + 2 || frame[8 + rlen]) return C_FAIL;    // 狀態在資料之後；失敗時沒有資料，長度就不夠
    if (out) memcpy(out, &frame[8], rlen);
    if (val) memcpy(val, &frame[4], 4);
    return C_OK;
}

static bool rd(uint32_t reg, uint32_t *v) { return cmd(0x0A, &reg, 4, 0, 0, 0, 0, v, 800) == C_OK; }
static bool wr(uint32_t reg, uint32_t v)
{
    const uint32_t a[4] = {reg, v, 0xFFFFFFFF, 0};
    return cmd(0x09, a, 16, 0, 0, 0, 0, 0, 800) == C_OK;
}

// 同步之後的準備：確認沒有任何保護、關看門狗（否則燒到一半會重開機）、讀快閃型號與容量
static uint8_t init(void)
{
    uint8_t  sec[20];
    uint32_t v, usr, usr2, id = 0;
    if (cmd(0x14, 0, 0, 0, 0, 20, sec, 0, 800) != C_OK) return C_SILENT;
    if (sec[0] || sec[1] || sec[4]) return C_FAIL;
    if (!wr(0x600080A8, 0x50D83AA1) || !wr(0x60008090, 0) || !wr(0x600080A8, 0) || !wr(0x600080B0, 0x8F1D312A)) return C_SILENT;
    if (!rd(0x600080AC, &v) || !wr(0x600080AC, v | 1u << 31) || !wr(0x600080B0, 0)) return C_SILENT;
    const uint32_t z[2] = {0};
    if (cmd(0x0D, z, 8, 0, 0, 0, 0, 0, 800) != C_OK) return C_SILENT;
    if (!rd(ESP_SPI(0x18), &usr) || !rd(ESP_SPI(0x20), &usr2)) return C_SILENT;
    if (!wr(ESP_SPI(0x28), 23) || !wr(ESP_SPI(0x18), 1u << 31 | 1u << 28) || !wr(ESP_SPI(0x20), 7u << 28 | 0x9F) || !wr(ESP_SPI(0x58), 0) || !wr(ESP_SPI(0), ESP_SPI_USR)) return C_SILENT;
    for (uint32_t i = 0;; i++) {
        if (i > 50 || !rd(ESP_SPI(0), &v)) return C_SILENT;
        if (!(v & ESP_SPI_USR)) break;
    }
    if (!rd(ESP_SPI(0x58), &id) || !wr(ESP_SPI(0x18), usr) || !wr(ESP_SPI(0x20), usr2)) return C_SILENT;
    const uint32_t cap = id >> 16 & 0xFF;                   // 容量＝2 的幾次方
    if (cap < 0x16 || cap > 0x18) return C_FAIL;            // 讀不到型號，或不到 4 MB
    const uint32_t a[6] = {0, 1u << cap, 64 * 1024, 4 * 1024, 256, 0xFFFF};
    if (cmd(0x0B, a, 24, 0, 0, 0, 0, 0, 800) != C_OK) return C_SILENT;
    flash_size = 1u << cap;
    return C_OK;
}

uint32_t loader_size(void) { return flash_size; }

// 進下載模式的控制線順序與官方工具 USBJTAGSerialReset 相同：(1,0) -> (1,1) -> (0,1) -> (0,0)
uint8_t loader_task(void)
{
    const uint32_t el = stock_millis() - t_ph;
    if (ph >= S_DL1 && ph <= S_READY && !port_up()) go(S_CONNECT);      // 離線：重新連線（重開機進下載模式時本來就可能離線一下）
    switch (ph) {
    case S_WAIT:     if (el >= 1500) go(core_reset() ? S_SETTLE : S_OFF); break;
    case S_SETTLE:   if (el >= 100) { force_host(); go(S_FORCE); } break;
    case S_FORCE:
        if (el < 60) break;
        if (FS->GINTSTS & USB_OTG_GINTSTS_CMOD) go(host_start() ? S_CONNECT : S_OFF);
        else if (el > 500) go(S_OFF);
        break;
    case S_CONNECT:  if (FS_HPRT & USB_OTG_HPRT_PCSTS) go(S_DEBOUNCE); break;
    case S_DEBOUNCE:
        if (!(FS_HPRT & USB_OTG_HPRT_PCSTS)) go(S_CONNECT);
        else if (el >= 100) { hprt_modify(0, USB_OTG_HPRT_PRST); go(S_RESET); }
        break;
    case S_RESET:    if (el >= 60) { hprt_modify(USB_OTG_HPRT_PRST, 0); go(S_ENABLE); } break;
    case S_ENABLE:
        if (FS_HPRT & USB_OTG_HPRT_PENA) {
            if ((FS_HPRT >> 17 & 3) != 1) { go(S_CONNECT); break; }
            FS_HOST->HCFG = USB_OTG_HCFG_FSLSPCS_0;
            FS_HOST->HFIR = 48000;
            hprt_modify(0, USB_OTG_HPRT_PENCHNG | USB_OTG_HPRT_PCDET);
            go(S_RECOVER);
        } else if (el > 200) go(S_CONNECT);
        break;
    case S_RECOVER:  if (el >= 50) go(S_SETUP); break;
    case S_SETUP:
        syncs = 0;
        if (!setup_device()) go(S_CONNECT);
        else if (in_dl) go(S_SYNC);
        else go(set_lines(true, false) ? S_DL1 : S_CONNECT);
        break;
    case S_DL1:
        pump(false);
        if (el < 100) break;
        if (++enters > 6) { go(S_OFF); break; }
        in_dl = true;
        set_lines(true, true);
        set_lines(false, true);
        go(S_DL2);
        break;
    case S_DL2:      if (el >= 100) { set_lines(false, false); go(S_DL3); } break;
    case S_DL3:      pump(false); if (el >= 200) { syncs = 0; go(S_SYNC); } break;
    case S_SYNC: {
        static const uint8_t s[36] = {0x07, 0x07, 0x12, 0x20, [4 ... 35] = 0x55};
        const uint8_t r = cmd(0x08, s, sizeof(s), 0, 0, 0, 0, 0, 150);
        if (r == C_OK) { pump(false); go(S_INIT); }
        else if (r != C_LOST && ++syncs >= 12) { in_dl = false; go(set_lines(true, false) ? S_DL1 : S_CONNECT); }
        break;
    }
    case S_INIT: {
        const uint8_t r = init();
        if (r == C_OK) { enters = 0; go(S_READY); }
        else if (r == C_FAIL) go(S_OFF);
        else { syncs = 0; go(S_SYNC); if (++enters > 6) go(S_OFF); }
        break;
    }
    default: break;
    }
    return ph == S_READY ? LD_READY : ph == S_OFF ? LD_OFF : LD_BUSY;
}

static uint8_t hex(uint8_t c) { return c <= '9' ? c - '0' : (c | 0x20) - 'a' + 10; }
static uint8_t flash_md5(uint32_t addr, const uint8_t *want, bool *same)
{
    const uint32_t a[4] = {addr, SECTOR, 0, 0};
    uint8_t t[32];
    const uint8_t r = cmd(0x13, a, 16, 0, 0, 32, t, 0, 3000);
    *same = r == C_OK;
    for (uint32_t i = 0; *same && i < 16; i++) *same = (hex(t[2 * i]) << 4 | hex(t[2 * i + 1])) == want[i];
    return r;
}

bool loader_write(uint32_t addr, const uint8_t *d)
{
    uint8_t want[16];
    bool same;
    if (addr % SECTOR) return false;
    md5(d, SECTOR, want);
    const uint32_t t = stock_millis();
    for (uint32_t tries = 0; tries < 5; tries++) {
        while (loader_task() != LD_READY) {                 // 還沒連上，或寫到一半離線：等它重新連上，再從這個磁區的開頭寫
            plugin_beat();
            if (ph == S_OFF || stock_millis() - t > 20000) return false;
        }
        if (addr + SECTOR > flash_size) return false;
        uint8_t r = flash_md5(addr, want, &same);
        if (r == C_OK && same) return true;                 // 原本就一樣（重拖一次、中斷後接著寫），不必再抹
        if (r != C_OK) continue;
        const uint32_t b[5] = {SECTOR, SECTOR / BLOCK, BLOCK, addr, 0};
        r = cmd(0x02, b, 20, 0, 0, 0, 0, 0, 10000);
        for (uint32_t i = 0; r == C_OK && i < SECTOR / BLOCK; i++) {
            const uint32_t h[4] = {BLOCK, i, 0, 0};
            r = cmd(0x03, h, 16, d + i * BLOCK, BLOCK, 0, 0, 0, 3000);
        }
        if (r == C_OK && flash_md5(addr, want, &same) == C_OK && same) return true;
    }
    return false;
}

void loader_run(void)
{
    if (ph == S_OFF || !port_up() || !set_lines(false, true)) return;
    const uint32_t t = stock_millis();
    while (stock_millis() - t < 200) plugin_beat();
    set_lines(false, false);
    host_stop();
    go(S_OFF);
}
