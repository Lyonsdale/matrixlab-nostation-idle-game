/**
 * 掛機打怪畫面（純觀賞）。game/ 的 Python 示意動畫改寫成 C，畫面逐點相同；不依賴 ESP-IDF，可在電腦上編譯（tools/test_game.sh）。
 * 圖資與數值由 tools/gen_game_data.py 產生成 game_data.h。
 * 為了和示意動畫每一點都相同：
 * - 亂數用和 Python random.Random 相同的 Mersenne Twister，取數的方法也照 Python（randint、choice、sample、random）。
 * - 怪物位置、捲動量、打中的效果用 double，運算順序照示意程式（加減乘除在哪裡結果都一樣）。編譯時不可合併乘加（-ffp-contract=off）。
 * - 只跟第幾格有關的畫面（主角、集氣、大招特效、閃光、冰刺、火球、大劍劈砍）是事先畫好的，這裡只貼圖。
 * - 場景遠景的 sin、cos、1.2 次方用整數算（與 tools/detmath.py 相同），這是唯一和原版示意程式算法不同的地方。
 * 函式名稱盡量和示意程式相同，方便對照。
 * 時間（示意程式的 tempo.py）：每次 game_frame() 前進一格，鍵盤每秒要約 30 張，所以一格約 1/30 秒。
 * 註解裡的「拍」就是那時的一格：1 拍＝1.5 格。固定節拍換圖的用 tick_of(格)（整數的拍），連續移動的用 beat_of(格)（帶小數的拍）。
 * 計時器（camp.py）是另一個模式：進行中不打怪，見「計時器」那一段。
 * 招式（一顆按鍵的小招＋它的大招）對應示意程式 idle.py 最後的招式表（Move 類別與 MOVES）：
 * - 每一招的編號、大招每一格的圖層、主角姿勢、怪物畫不畫、震動、閃光、集氣的姿勢、飛行中的小招扣幾點血…都由工具問招式表後寫進 game_data.h（GD_SKILL_*、GD_ULT_*、GD_SHOT_*、GD_FX_LIFE）。
 * - 這裡只寫每一招「要看遊戲狀態、不能事先畫好」的部分：各招自己的函式集中在「各招自己的函式」那一段，再登記到 SKILL[]。
 * 加一招：在那一段寫這一招的函式（沒有的不必寫），在 SKILL[] 加一筆；key()、step()、draw()、draw_fx()、draw_ult() 都不必改。
 */
#include <math.h>
#include <string.h>
#include "game.h"
#include "game_data.h"

#define W 128
#define H 56
#define G GD_G                              // 地面列
#define MAX_MOB 16                          // 畫面上最多 11 隻（補滿到排出畫面右邊時）
#define MAX_MOVE 48                         // 飛行中的小招：月牙波最多飛 23 格，兩顆鍵每格輪流各按一下也放得下
#define MAX_FX 128
#define MAX_BY 4
#define MAX_GONE 32                         // 正被黑洞吸走的怪：最後一口連成一串時最多
#define MAX_CONE 8                          // 飛行中的冰錐
#define MAX_FALL 12                         // 正在掉進缺口的怪（最多約 7 隻）
#define MAX_FLAT 32                         // 壓路機壓扁的怪：同時最多留一趟，大約 15 隻
#define MAX_KEYS 16                         // 一格之內最多記幾次按鍵

enum { K_SLIME, K_SHROOM, K_STUMP, K_GHOST, K_BOSS };
enum { FX_POP, FX_SHARDS, FX_WHITE, FX_SQUASH, FX_SKILL };  // 打中的效果：怪倒下、冰塊爆開、變白消失（側揮、光弓）、壓扁（直劈）是共用的，後兩種 n＝哪種怪；FX_SKILL + 第幾招＝那一招自己留下的效果
enum { SNOW, DESERT, FOREST, TOWN };
enum { DAY, DUSK, NIGHT };
enum { CAMP_OFF, CAMP_WAVE, CAMP_BUILD, CAMP_SET, CAMP_RUN, CAMP_PAUSE, CAMP_RING, CAMP_OUT };      // 計時器在哪一段；CAMP_OFF＝在打怪
enum { CAMP_UP, CAMP_MAIN, CAMP_DOWN };                     // 計時器的三顆鍵

// ---- 亂數：和 Python 的 random.Random 相同 ----
typedef struct { uint32_t mt[624]; int i; } mt_t;

static void mt_seed(mt_t *r, uint64_t seed)
{
    uint32_t *mt = r->mt;
    const uint32_t key[2] = {(uint32_t)seed, (uint32_t)(seed >> 32)};
    const int klen = key[1] ? 2 : 1;
    mt[0] = 19650218u;
    for (int i = 1; i < 624; i++) mt[i] = 1812433253u * (mt[i - 1] ^ (mt[i - 1] >> 30)) + (uint32_t)i;
    int i = 1, j = 0;
    for (int k = 624; k; k--) {
        mt[i] = (mt[i] ^ ((mt[i - 1] ^ (mt[i - 1] >> 30)) * 1664525u)) + key[j] + (uint32_t)j;
        if (++i >= 624) { mt[0] = mt[623]; i = 1; }
        if (++j >= klen) j = 0;
    }
    for (int k = 623; k; k--) {
        mt[i] = (mt[i] ^ ((mt[i - 1] ^ (mt[i - 1] >> 30)) * 1566083941u)) - (uint32_t)i;
        if (++i >= 624) { mt[0] = mt[623]; i = 1; }
    }
    mt[0] = 0x80000000u;
    r->i = 624;
}

static uint32_t mt_u32(mt_t *r)
{
    uint32_t *mt = r->mt;
    if (r->i >= 624) {
        for (int k = 0; k < 624; k++) {
            const uint32_t y = (mt[k] & 0x80000000u) | (mt[(k + 1) % 624] & 0x7fffffffu);
            mt[k] = mt[(k + 397) % 624] ^ (y >> 1) ^ (y & 1 ? 0x9908b0dfu : 0);
        }
        r->i = 0;
    }
    uint32_t y = mt[r->i++];
    y ^= y >> 11; y ^= (y << 7) & 0x9d2c5680u; y ^= (y << 15) & 0xefc60000u; y ^= y >> 18;
    return y;
}

static uint32_t mt_below(mt_t *r, uint32_t n)               // 0 <= 結果 < n，n >= 1
{
    const int k = 32 - __builtin_clz(n);
    uint32_t v;
    do v = mt_u32(r) >> (32 - k); while (v >= n);
    return v;
}
static int mt_randint(mt_t *r, int a, int b) { return a + (int)mt_below(r, (uint32_t)(b - a + 1)); }
static double mt_random(mt_t *r)
{
    const uint32_t a = mt_u32(r) >> 5, b = mt_u32(r) >> 6;
    return (a * 67108864.0 + b) * (1.0 / 9007199254740992.0);
}

// ---- 狀態 ----
typedef struct { uint8_t kind; int8_t age; uint8_t state, side; double x; } mval_t;              // 一個飛行中的小招：第幾招的、飛了幾格、打傷幾隻了、月牙波用（0 下劈、1 上撈）、位置
typedef struct { uint16_t id; bool live; mval_t v; } byref_t;               // 「被哪個小招打過」：live=那個小招還在，值看它現在的樣子
typedef struct {
    double   x;
    uint16_t id, cold;                      // cold＝在暴風雪裡待了幾格
    int16_t  hp;
    uint8_t  kind, hit, ice, nby;           // hit＝被打後閃幾格；ice＝凍成冰塊，還有幾格爆掉
    byref_t  by[MAX_BY];
} mob_t;
typedef struct { uint16_t id; bool gone; mval_t v; } move_t;
typedef struct { double x, y; uint8_t kind, age; int n; } fx_t;
typedef struct { int16_t x, y; uint8_t spr; } ghost_t;
typedef struct { uint8_t gate, ang; int16_t out, f; } sword_t;              // 劍雨的一把劍：哪個門、角度（度）、劍尖離門多遠、第幾格發射或插到地上
typedef struct { double x, y, v, vy; uint8_t what; bool hit; } blown_t;     // 進計時器時被衝擊波吹走的怪或小物：位置（y＝離地幾點）、速度、哪一種、掃到了沒
typedef struct { uint8_t spr; bool step; int n; double from, x, y; int64_t c0, t0; } fall_t;     // 掉進地面缺口的怪：當下的圖、是不是自己踏出來的、第幾隻、從哪一欄踏出來、中心、第幾格開始懸空、第幾格起掉
typedef struct { uint8_t spot, age; } cone_t;                               // 飛行中的冰錐：落在第幾個落點、第幾格
typedef struct { uint8_t kind; int16_t at; double turn, dist; } gone_t;     // 被黑洞吸走的怪：第幾格開始飛、從黑洞看過去的方向與距離
typedef struct { uint8_t kind; int16_t at; double x; } flat_t;              // 被壓路機壓扁的怪：第幾格壓到、中心在哪一欄
typedef struct { double x, y; int16_t f; } spark_t;                         // 劍打中怪的火花：位置、第幾格

// 招式表的一筆：這一招要看遊戲狀態的部分（對應 idle.py 的 Move 類別裡同名的函式）。沒有的填 NULL（不寫就是 NULL）。c＝大招效果開始後第幾格
typedef struct {
    void (*cast)(void);                     // 按下小招（已經算過按鍵數，主角往前指 GD_CAST 格）
    void (*shot_fly)(move_t *v);            // 飛行中的小招走一格（扣幾點血在 GD_SHOT_DMG）
    void (*shot_draw)(int x, int age);      // 畫一個飛行中的小招
    void (*fx_draw)(const fx_t *f);         // 畫這一招留下的效果（FX_SKILL + 這一招的編號；活幾格在 GD_FX_LIFE）
    void (*fx_aged)(const fx_t *f);         // 效果每長一格（一般畫面）
    void (*tick)(void);                     // 每格（一般畫面）：其他東西都算完之後、畫之前
    int  (*over)(void);                     // 畫在最上面的東西；回傳整個畫面要左右移幾點（0＝不移）
    void (*done)(void);                     // 每格（一般畫面）畫完之後
    void (*ult_step)(int c);                // 大招：這一格的邏輯（怪物怎麼動、誰受傷）
    void (*ult_back)(int c);                // 大招：主角後面要即時畫的東西（畫在事先畫好的那一層 GD_ULT_BACK 之後）
    int  (*ult_front)(int c, const uint32_t *art);      // 大招：主角前面的全部。art＝事先畫好的那一層（GD_ULT_FRONT；沒有就是 NULL），
                                            // 要自己在適當的順序貼上 layer(art[c])；回傳畫面要多震幾點。NULL＝只貼 art
} skill_t;
static const skill_t SKILL[GD_SKILLS];      // 內容在「各招自己的函式」之後

static struct {
    bool     inited;
    mt_t     rnd;
    uint32_t t, kills, made, scene, dropped;
    uint32_t area, base, since;             // 現在的場景、進來時的擊殺數、進來時是第幾格：打倒 100 隻而且待滿一分鐘才換
    double   s;                             // 地面捲動量
    mob_t    mob[MAX_MOB];   int nmob;
    move_t   move[MAX_MOVE]; int nmove;
    fx_t     fx[MAX_FX];     int nfx;
    ghost_t  ghost[MAX_MOB]; int nghost;    // 被光束吞沒的怪
    int      cast, wipe, ult, kind;
    int      tap; uint32_t tap_at;          // 上一下按的是哪一招（-1＝沒有）、在第幾格：同一顆 GD_DOUBLE 格內連按兩下就放大招
    bool     in_ult, embers;
    int64_t  swing;                         // 這一下是第幾格開始揮的
    bool     horizontal;                    // 直揮或橫揮
    int      chop, bow, arrow;              // 大劍劈砍、光弓、飛出去的光箭進行到第幾格，-1＝沒有
    bool     again;                         // 這一次拉弓是不是接著上一箭
    struct { uint8_t skill; uint32_t at, last; } hold[GD_SKILLS]; int nhold;        // 按住的招式鍵（照按下的先後）：第幾招、按下的格、上一發的格
    int      pose;                          // 這一格畫的是主角的哪個姿勢
    int      by;                            // 最近一發是第幾招（-1＝還沒放過）：決定主角用哪一套動作
    int      side, zap;                     // 月牙波這一刀是下劈（0）還是上撈（1）；閃電再幾格劈下來（-1＝沒有）
    int64_t  last_moon;                     // 上一發月牙波是第幾格放的
    int64_t  fired;                         // 最近一發小招是第幾格放的（身體與法杖跟著晃）
    mt_t     rnd2;                          // 冰錐的落點用自己的亂數，不影響怪的順序
    cone_t   cone[MAX_CONE]; int ncone, spot;       // 飛行中的冰錐、上一支落在第幾個落點（-1＝還沒有）
    fall_t   fall[MAX_FALL]; int nfall;     // 正在掉進缺口的怪、被黑洞吸走的怪、被壓扁的怪
    gone_t   gone[MAX_GONE]; int ngone;
    flat_t   flat[MAX_FLAT]; int nflat;
    struct {                                // 劍雨連射：還在飛的劍、這一格要畫的劍、插在地上的劍、火花、這一格有沒有劍落地（畫面震一下）
        sword_t shot[GD_SW_SHOTS], fly[GD_SW_SHOTS], stuck[GD_SW_SHOTS];
        spark_t spark[GD_SW_SHOTS];
        int     nshot, nfly, nstuck, nspark, amp;
    } sw;
    int      ember_life;
    double   ember_s;
    uint16_t next_id;
    uint8_t  keys[MAX_KEYS]; int nkeys;     // 下一格要處理的按下
    uint32_t late;                          // 其中又已經放開的（每招一個位元）：按下還沒處理就先放開，要等處理完才算放開，不然會變成一直按著
    int      hour, min;
    bool     synced;
    struct {                                                // 計時器
        int      state, c, mins, bump;                      // 哪一段、這一段的第幾格、設定的分鐘（下次沿用）、上次按增減鍵時是第幾格
        double   left, total, end, rang, due[3];            // 暫停時還剩幾秒、這次倒數總共幾秒（算火勢）、倒數到什麼時候、時間到的時候、按住的鍵下一次該觸發的時間
        bool     held[3], sat, want;                        // 哪些鍵按著、收場時是不是還坐著、打怪時按了計時器鍵還沒處理
        uint32_t slept;                                     // 倒數了幾格（打瞌睡與探頭的動畫）
        blown_t  fly[MAX_MOB], prop[4];
        int      nfly;
    } camp;
    uint8_t  icons;                                         // 左上角的圖示：WiFi（0 沒連上、1 弱、2 強）* 2 + 持續喚醒（0 關、1 開）
} s;

static uint32_t s_fbw[H][W / 4], s_oldw[H][W / 4];          // 工作用的畫面：一點一個 byte（0 或 1），畫完再轉成螢幕的格式。
#define s_fb  ((uint8_t (*)[W])s_fbw)                       // 宣告成 32 位元是為了轉換時一次處理 4 點
#define s_old ((uint8_t (*)[W])s_oldw)
static uint8_t s_raw[2 * H * 24];           // 解壓縮一層畫面用（最寬的是壓路機，約 175 點）
static mt_t    s_tmp;                       // 臨時的亂數（決定直揮或橫揮）
static double  s_xd[W];                     // 0–127 的 double（整數轉浮點在 ESP32-C3 上不便宜，先轉好）
static int8_t  s_sky[W];                    // 這一格每一欄天上的東西最低能畫到第幾列（遠景輪廓線上面）

// ---- 畫點 ----
static inline __attribute__((always_inline)) void px(int x, int y, int v)       // v 只能是 0 或 1
{
    if ((unsigned)x < W && (unsigned)y < H) s_fb[y][x] = (uint8_t)v;
}
static void pxf(double x, double y, int v) { px((int)x, (int)y, v); }       // 同 Python 的 int()：往 0 捨去
static void box(int x, int y, int w, int h, int v)
{
    for (int j = 0; j < h; j++)
        for (int i = 0; i < w; i++) px(x + i, y + j, v);
}

// 示意程式常算 int(x + i)：x 是小數（怪物的位置），i 是整數。浮點的加法在 ESP32-C3 上很慢，所以先取 int(x)，之後只做整數加法。
// 只有加完跨到更大的 2 的次方區間（浮點會捨入）或變成負的（int() 往 0 捨去）才照示意程式用浮點算，結果因此完全相同；
// 測試時加上 GAME_SELFCHECK，每一點都拿浮點的結果核對
typedef struct { double v; int b, top; } fbase_t;           // v、int(v)、和 v 同一個 2 的次方區間裡最大的整數（v < 1 時是 -1）
#define NOFAST (-32768)
static fbase_t fbase(double v)
{
    const int b = (int)v;
    int t = b | b >> 1;
    t |= t >> 2; t |= t >> 4; t |= t >> 8;
    return (fbase_t){v, b, v >= 1 ? t : -1};
}
static int fsum(const fbase_t *f, int i) { const int r = f->b + i; return r < 0 || r > f->top ? NOFAST : r; }
#ifdef GAME_SELFCHECK
static int fcheck(int fast, double slow, uint32_t *bad) { *bad += fast != NOFAST && fast != (int)slow; return (int)slow; }
#define FAT(f, i, slow) fcheck(fsum(f, i), slow, &s.dropped)
#else
#define FAT(f, i, slow) (fsum(f, i) == NOFAST ? (int)(slow) : fsum(f, i))      // int(f.v + i)
#endif

// Python 的 %、//、round()
static double pymod(double a, double b)
{
    double m = fmod(a, b);
    if (m != 0 && ((b < 0) != (m < 0))) m += b;
    return m;
}
static int pyround(double x)                                // 四捨六入五成雙
{
    double f = floor(x);
    const double d = x - f;
    if (d > 0.5 || (d == 0.5 && fmod(f, 2.0) != 0)) f += 1.0;
    return (int)f;
}
static uint32_t tick_of(uint32_t t) { return t / 3 * 2 + t % 3 * 2 / 3; }   // 第幾格 → 第幾拍（整數）；同 t * 2 / 3，但不會溢位
static double beat_of(uint32_t t) { return t / 1.5; }                       // 第幾格 → 第幾拍（帶小數）
static int imod(int a, int b) { const int m = a % b; return m < 0 ? m + b : m; }
static void fbox(double x, int y, int w, int v)             // 高 1 點的橫條，左緣是小數（示意程式的 box）
{
    const fbase_t f = fbase(x);
    for (int i = 0; i < w; i++) px(FAT(&f, i, x + i), y, v);
}

// ---- 定點數學（同 tools/detmath.py）：場景的遠景只用整數算，ESP32-C3 沒有浮點運算器 ----
typedef struct { uint64_t m; int e; } num_t;                // 一個 double 拆開：值 = m * 2^e。負數、無限大、不是數字都當成 0

static num_t split(double u)
{
    uint64_t b;
    memcpy(&b, &u, sizeof(b));
    const int x = (int)(b >> 52);
    if (x >= 2047) return (num_t){0, 0};
    return (num_t){(b & 0xfffffffffffffull) | (x ? 1ull << 52 : 0), (x ? x : 1) - 1075};
}

static uint64_t ifloor(num_t u, bool *frac)                 // 整數部分；frac=有沒有小數
{
    const int sh = -u.e;
    *frac = false;
    if (sh <= 0) return sh > -11 ? u.m << -sh : UINT64_MAX;
    if (sh >= 64) { *frac = u.m != 0; return 0; }
    *frac = (u.m & ((1ull << sh) - 1)) != 0;
    return u.m >> sh;
}

static uint32_t phase(num_t u, uint64_t k)                  // u 除以週期後的小數部分，乘上 2^32 取整數（k = 2^64 / 週期）
{
    const uint64_t a0 = (uint32_t)u.m, a1 = u.m >> 32, b0 = (uint32_t)k, b1 = k >> 32;
    const uint64_t p00 = a0 * b0, p01 = a0 * b1, p10 = a1 * b0, mid = (p00 >> 32) + (uint32_t)p01 + (uint32_t)p10;
    const uint64_t lo = mid << 32 | (uint32_t)p00, hi = a1 * b1 + (p01 >> 32) + (p10 >> 32) + (mid >> 32);       // m * k = hi:lo
    const int sh = 32 - u.e;
    if (sh < 0 || sh >= 128) return 0;
    if (sh >= 64) return (uint32_t)(hi >> (sh - 64));
    return (uint32_t)(sh ? lo >> sh | hi << (64 - sh) : lo);
}

static int32_t isin(uint32_t p)                             // sin：輸入一圈 2^32，輸出 Q30
{
    const uint32_t q = p >> 30;
    uint32_t r = p & 0x3fffffffu;
    if (q & 1) r = 0x40000000u - r;
    const uint32_t i = r >> 20;
    const uint64_t d = r & 0xfffffu, D = (d * GD_K2PI) >> 28, D2 = (D * D) >> 32;
    const uint64_t cosd = (1ull << 32) - (D2 >> 1), sind = D - (uint32_t)((D2 * D) >> 32) / 6;
    const int32_t v = (int32_t)(((uint64_t)GD_SIN[i] * cosd + (uint64_t)GD_SIN[1024 - i] * sind) >> 32);
    return q >= 2 ? -v : v;
}
static int32_t icos(uint32_t p) { return isin(p + 0x40000000u); }

static uint32_t pow12(uint32_t n)                           // n 的 1.2 次方：輸入、輸出都是 Q30（0–1）
{
    const uint32_t i = n >> 20;
    const uint64_t f = n & 0xfffffu, a = (uint64_t)GD_POW[i], b = (uint64_t)GD_POW[i + 1], c = (uint64_t)GD_POW[i + 2];
    return (uint32_t)(a + (((b - a) * f) >> 20) - (((c - 2 * b + a) * f * ((1u << 20) - f)) >> 41));
}

// 雪地的山是三角波，示意程式的結果常常剛好落在 x.5，四捨五入往哪邊由浮點的最後一個位元決定，所以要和 Python 的浮點運算完全相同。
// 下面用整數（Q52）模擬那幾步浮點運算；rne53 就是浮點每算一步所做的捨入（留 53 個有效位元，剛好一半時取偶數）
static uint64_t rne53(uint64_t x)
{
    int k = 0;
    for (uint32_t h = (uint32_t)(x >> 53); h; h >>= 1) k++;     // 超過 53 位元幾位
    if (!k) return x;
    const uint64_t half = 1ull << (k - 1), rem = x & ((1ull << k) - 1);
    return ((x >> k) + (rem > half || (rem == half && (x >> k & 1)))) << k;
}
static uint64_t tri52(num_t v)                              // 示意程式的 1 - abs(v % 1 * 2 - 1)，v >= 1；輸出 Q52。這幾步在浮點裡都沒有捨入
{
    const int sh = -v.e;
    const uint64_t f2 = sh > 0 ? (v.m & ((1ull << sh) - 1)) << (53 - sh) : 0;       // 小數部分的兩倍
    return f2 <= 1ull << 52 ? f2 : (2ull << 52) - f2;
}
static double tri(double u, double period) { return 1 - fabs(pymod(u / period, 1.0) * 2 - 1); }     // 同上，直接用浮點算（v < 1 時用）

static int round_q31(int64_t v)                             // Q31 的正數四捨六入五成雙
{
    const uint32_t r = (uint32_t)v & 0x7fffffffu;
    return (int)(v >> 31) + (r > 0x40000000u || (r == 0x40000000u && (v >> 31 & 1)));
}
static uint32_t umod(uint64_t v, uint32_t m) { return v >> 32 ? (uint32_t)(v % m) : (uint32_t)v % m; }      // 32 位元的除法快很多

// ---- 事先畫好的一層畫面（game_data.h 的 GD_BLOB）----
static void unlz(const uint8_t *in, unsigned n, uint8_t *out, unsigned cap)
{
    unsigned o = 0;
    for (unsigned i = 0; i < n;) {
        const unsigned c = in[i++];
        if (c < 128) {
            for (unsigned k = 0; k <= c && o < cap && i < n; k++) out[o++] = in[i++];
        } else {
            const unsigned d = in[i++];
            for (unsigned k = 0; k < c - 128 + 3 && o < cap && d && d <= o; k++, o++) out[o] = out[o - d];
        }
    }
    if (o < cap) memset(out + o, 0, cap - o);
}

static void layer(uint32_t off)
{
    const uint8_t *p = GD_BLOB + off;
    const int x0 = p[0], y0 = p[1], w = p[2], h = p[3], stride = (w + 7) >> 3;
    const bool dark = p[4] & 1;
    if (!w || x0 + w > W || y0 + h > H) return;
    unlz(p + 7, p[5] | p[6] << 8, s_raw, (unsigned)(stride * h * (dark ? 2 : 1)));
    const uint8_t *mask = s_raw, *val = dark ? s_raw + stride * h : s_raw;
    for (int j = 0; j < h; j++)
        for (int b = 0; b < stride; b++) {
            uint8_t *d = &s_fb[y0 + j][x0 + b * 8];
            for (unsigned mb = mask[j * stride + b], vb = val[j * stride + b]; mb; mb >>= 1, vb >>= 1, d++)
                if (mb & 1) *d = vb & 1;
        }
}

// 怪物的圖案：先把外圍 1 點與內部清空（和背景分開），再畫亮點；flash=整隻反白
static void spr(int x, int y, int id, bool flash)
{
    const int w = GD_SPR[id][0], h = GD_SPR[id][1], o = GD_SPR[id][2];
    if (x > W || x + w < 0) return;                         // 連外圍那 1 點都在畫面外
    for (int r = 0; r < h; r++) {
        const int lo = GD_SPR_LO[o + r], x0 = x + lo - 1 > 0 ? x + lo - 1 : 0, x1 = x + GD_SPR_HI[o + r] + 1 < W - 1 ? x + GD_SPR_HI[o + r] + 1 : W - 1;
        for (int yy = y + r - 1; lo >= 0 && x0 <= x1 && yy <= y + r + 1; yy++)
            if ((unsigned)yy < H) memset(&s_fb[yy][x0], 0, (size_t)(x1 - x0 + 1));
    }
    for (int r = 0; r < h; r++) {
        const int lo = GD_SPR_LO[o + r], hi = GD_SPR_HI[o + r];
        uint32_t bits = GD_SPR_ROW[o + r];
        if ((unsigned)(y + r) >= H) continue;
        if (flash && lo >= 0) bits |= (2u << hi) - (1u << lo);
        for (int c = x; bits; bits >>= 1, c++)
            if (bits & 1 && (unsigned)c < W) s_fb[y + r][c] = 1;
    }
}
// 一隻怪：照上面畫完，身體右下角再挖成半網點的陰影。網點固定在螢幕的格子上（看螢幕座標的奇偶），不跟著怪移動；
// 哪些點算右下在 game_data.h（GD_SPR_SHADE）。被打中的那一格（flash）整隻亮，沒有陰影
static void draw_mob(int x, int y, int id, bool flash)
{
    spr(x, y, id, flash);
    if (flash) return;
    const int h = GD_SPR[id][1], o = GD_SPR[id][2];
    for (int r = 0; r < h; r++)
        for (uint32_t bits = GD_SPR_SHADE[o + r]; bits; bits &= bits - 1) {
            const int c = x + __builtin_ctz(bits);
            if ((c + y + r) & 1) px(c, y + r, 0);
        }
}
// 背景讓開：怪物每一列左右、上下各 GD_MOB_MARGIN 點塗暗，只清地面線以上（idle.py 的 clear）。
// 塗暗的範圍事先合併成每一列的幾段（GD_WIDE_RUN，從圖案上面 GD_MOB_MARGIN 列算起），這裡一段清一次
static void clear_mob(int x, int y, int id)
{
    const int rows = GD_SPR[id][1] + 2 * GD_MOB_MARGIN, o = GD_WIDE[id];
    for (int j = 0; j < rows; j++) {
        const int yy = y - GD_MOB_MARGIN + j;
        if (yy < 0 || yy >= G) continue;
        for (int i = GD_WIDE_ROW[o + j]; i < GD_WIDE_ROW[o + j + 1]; i++) {
            const int x0 = x + GD_WIDE_RUN[i][0] > 0 ? x + GD_WIDE_RUN[i][0] : 0, x1 = x + GD_WIDE_RUN[i][1] < W - 1 ? x + GD_WIDE_RUN[i][1] : W - 1;
            if (x0 <= x1) memset(&s_fb[yy][x0], 0, (size_t)(x1 - x0 + 1));
        }
    }
}
static int kind_w(int kind) { return GD_SPR[GD_KIND_SPR[kind]][0]; }
static int kind_h(int kind) { return GD_SPR[GD_KIND_SPR[kind]][1]; }

// 變形的怪（示意程式的 warp）：先用整隻的剪影蓋掉後面的東西，再畫亮點。每種倍率與角度各一張事先畫好的小圖（GD_WARP_*，中心在 32, 32）；
// edge＝外圍加一圈暗邊、low＝第幾列以下不畫；地面線以下只畫在 lo、hi 兩欄之間（掉進缺口裡的那一段）
static void warp(uint32_t off, double cx, double cy, bool edge, int low, int lo, int hi)
{
    const uint8_t *p = GD_BLOB + off;
    const int w = p[2], h = p[3], stride = (w + 7) >> 3, x0 = pyround(cx) + p[0] - 32, y0 = pyround(cy) + p[1] - 32;
    const bool dark = p[4] & 1;
    uint64_t body[66] = {0}, lit[66] = {0};                 // 每列一個，第 c + 1 位元＝第 c 欄；第 j + 1 個＝第 j 列
    if (!w || h > 64 || w > 40) return;
    unlz(p + 7, p[5] | p[6] << 8, s_raw, (unsigned)(stride * h * (dark ? 2 : 1)));
    for (int j = 0; j < h; j++) {
        if (pyround(cy + (p[1] - 32 + j)) >= low) continue;
        for (int b = 0; b < stride; b++) {
            body[j + 1] |= (uint64_t)s_raw[j * stride + b] << (b * 8 + 1);
            lit[j + 1] |= (uint64_t)s_raw[(dark ? h * stride : 0) + j * stride + b] << (b * 8 + 1);
        }
    }
    for (int j = -1; j <= h; j++) {
        const int y = y0 + j;
        const uint64_t b = body[j + 1], side = edge && y < low ? ((b << 1 | b >> 1 | (j >= 0 ? body[j] : 0) | (j < h ? body[j + 2] : 0)) & ~b) : 0;
        for (uint64_t r = b | side; r; r &= r - 1) {
            const int c = __builtin_ctzll(r), x = x0 + c - 1;
            if (y < G || (lo < x && x < hi)) px(x, y, b >> c & 1 && lit[j + 1] >> c & 1);
        }
    }
}
#define ANYWHERE (-1000), 1000
#define GD_LEN(a) ((int)(sizeof(a) / sizeof((a)[0])))

static void stamp(uint32_t off, int dx)                      // 貼一張位置會變的小圖（存的時候欄加了 GD_FAR）：擺到第 dx 欄，超出畫面的裁掉
{
    const uint8_t *p = GD_BLOB + off;
    const int w = p[2], h = p[3], stride = (w + 7) >> 3, val = p[4] & 1 ? h * stride : 0;
    if (!w) return;
    unlz(p + 7, p[5] | p[6] << 8, s_raw, (unsigned)(stride * h + val));
    for (int j = 0; j < h; j++)
        for (int b = 0; b < stride; b++)
            for (unsigned mb = s_raw[j * stride + b], vb = s_raw[val + j * stride + b], x = 0; mb; mb >>= 1, vb >>= 1, x++)
                if (mb & 1) px(dx + p[0] + b * 8 + (int)x - GD_FAR, p[1] + j, vb & 1);
}

// ---- 場景（stage.py）----
// 天上的東西只畫在遠景輪廓線上面：示意程式是 y < 輪廓線 - 1，這裡先算好每一欄最低能畫到第幾列
static void dotv(int x, int y, int v) { if ((unsigned)x < W && (unsigned)y < H && y <= s_sky[x]) s_fb[y][x] = (uint8_t)v; }
static void dot(int x, int y) { dotv(x, y, 1); }

// 壞天氣的烏雲：螢幕上緣一排下緣起伏、慢慢飄的雲，裡面是稀疏的網點。下緣是 4 + int(2.2 sin(u/7) + 1.3 sin(u/2.9) + sin(u/17))
static void storm_clouds(double beat)
{
    const double t5 = beat * .05;
    for (int x = 0; x < W; x++) {
        const num_t n = split(s_xd[x] + t5);
        bool frac;
        const int64_t v = 22ll * isin(phase(n, GD_K_SIN_7)) + 13ll * isin(phase(n, GD_K_SIN_2_9)) + 10ll * isin(phase(n, GD_K_SIN_17));
        const int h = 4 + (int)(v / (10ll << 30));          // C 的整數除法和 Python 的 int() 一樣往 0 捨去
        if (umod(ifloor(n, &frac), 3) == 0) px(x, h - 1, 1);
        for (int y = x & 1 ? h : 0; y <= h; y += 2) px(x, y, 1);        // 網點：偶數欄的偶數列
        px(x, h, 1);
    }
}

static void rain(uint32_t t)                                // 下雨：烏雲、往左下斜落的雨絲、地上零星的水花
{
    const uint32_t n = tick_of(t);
    const double beat = beat_of(t);
    storm_clouds(beat);
    for (int i = 0; i < 52; i++) {
        const int x0 = (i * 37 + 11) % 160;
        int y3 = (int)((i * 87 + (uint64_t)t * 10) % 210) - 24;             // 高度的 3 倍：每格落 10/3 點
        for (int k = 0; k < 6; k++, y3 += 3) {
            if (y3 < 21 || y3 >= G * 3) continue;
            if (y3 % 20 || y3 % 3 == 0) { px((20 * x0 - 3 * y3) / 20, y3 / 3, 1); continue; }           // int(x0 - y * .45)
            const double y = pymod(i * 29 + beat * 5, 70.0) - 8 + k;        // 高度帶小數、左右的位置卻剛好是整數：浮點可能多或少一點點，照示意程式用浮點算
            pxf(x0 - y * .45, y, 1);
        }
    }
    for (int i = 0; i < 10; i++)
        if ((n / 2 + (uint32_t)i * 3) % 5 == 0) {
            const int x = (int)((i * 53 + (uint64_t)(n / 10) * 29) % W);
            px(x - 1, G - 2, 1); px(x + 1, G - 2, 1);
            if (n / 2 % 2) { px(x - 2, G - 3, 1); px(x + 2, G - 3, 1); }
        }
}

static int mod64(int64_t a, int b) { const int m = (int)(a % b); return m < 0 ? m + b : m; }
static void snowfall(uint32_t t)                            // 下大雪：烏雲、三種大小的雪片（都往左飄，大的落得快）、幾道橫的風痕
{
    static const double fall[3] = {1.2 + 0 * .7, 1.2 + 1 * .7, 1.2 + 2 * .7};
    static const uint8_t fall30[3] = {24, 38, 52};
    const uint32_t n = tick_of(t);
    const double beat = beat_of(t);
    storm_clouds(beat);
    for (int i = 0; i < 70; i++) {
        const int size = i % 3, y30 = (int)((i * 870 + (uint64_t)t * fall30[size]) % 1800) - 120;     // 高度的 30 倍
        int y = y30 / 30, y1 = y + 1;
        if (y30 % 30) { if (y30 < 210 || y30 >= (G - 1) * 30) continue; }
        else {                                              // 剛好是整數：浮點可能捨成少一點點，照示意程式用浮點算
            const double v = pymod(i * 29 + beat * fall[size], 60.0) - 4;
            if (!(v >= 7 && v < G - 1)) continue;
            y = (int)v; y1 = (int)(v + 1);
        }
        const int x3 = mod64(3 * (i * 37 + 5) - (int64_t)t * (2 + size), 420) - 18, x = x3 / 3, x1 = (x3 + 3) / 3;        // 位置的 3 倍（剛好是整數時浮點也沒有誤差）
        px(x, y, 1);
        if (size >= 1) px(x1, y, 1);
        if (size == 2) { px(x, y1, 1); px(x1, y1, 1); }
    }
    for (int i = 0; i < 5; i++) {
        const int x = mod64(i * 61 - (int64_t)t * 4, 170) - 20, y = 12 + i * 8 + i * 5 % 4;
        for (int k = 0; k < 8 + i % 3 * 3; k++)
            if ((k + n) % 5) px(x + k, y, 1);
    }
}

static void stars(uint32_t n)                               // 閃爍的星星。n＝第幾拍
{
    static const uint8_t star[13][2] = {{38, 3}, {23, 14}, {52, 10}, {69, 5}, {84, 15}, {97, 4}, {60, 19}, {15, 21}, {44, 16}, {33, 9}, {76, 22}, {8, 12}, {90, 24}};
    for (int i = 0; i < 13; i++)
        if ((n / 7 + i * 5) % 9) dot(star[i][0], star[i][1]);
}

static void sky(int place, int time, uint32_t t)            // 太陽、月亮、星星；有些場地的傍晚改成天氣（不看遠景的輪廓，雨雪落在遠景前面）
{
    if (time == DUSK && GD_WEATHER[place]) {
        if (GD_WEATHER[place] == 1) rain(t); else snowfall(t);
        return;
    }
    const uint32_t n = tick_of(t);
    const double beat = beat_of(t);
    if (time == DAY) {
        const uint8_t *q = GD_SUN[n / 12 % 2];              // 太陽與輪流伸縮的光芒
        for (unsigned i = 0; i < sizeof(GD_SUN[0]); i += 2) dot(q[i], q[i + 1]);
        for (unsigned k = 0; k < sizeof(GD_CLOUD) / sizeof(GD_CLOUD[0]); k++) {     // 慢慢飄的空心雲：裡面塗暗，飄到太陽前面會擋住它
            const int x = (int)(150 - pymod(beat * GD_CLOUD_SPEED[k] + GD_CLOUD[k][2], 190.0));
            for (int j = 0; j < GD_CLOUD[k][1]; j++) {
                const uint32_t *r = GD_CLOUD_ROW[GD_CLOUD[k][0] + j];
                for (uint32_t bits = r[1]; bits; bits &= bits - 1) { const int i = __builtin_ctz(bits); dotv(x + i, GD_CLOUD[k][3] + j, r[0] >> i & 1); }
            }
        }
    } else if (time == DUSK) {
        for (int y = -8; y <= 8; y++)                       // 夕陽沉到遠景後面
            for (int x = -8; x <= 8; x++)
                if (x * x + y * y <= 66 && !(y > 1 && y % 3 == 0)) dot(98 + x, 33 + y);
        static const uint8_t haze[4][2] = {{31, 4}, {27, 7}, {23, 12}, {18, 19}};       // 越往上越疏的晚霞
        for (int k = 0; k < 4; k++) {
            const int y = haze[k][0], gap = haze[k][1];
            for (int x = y * 5 % gap; x < W; x += gap)
                if ((x - 98) * (x - 98) + (y - 33) * (y - 33) > 110) dot(x, y);
        }
        for (int k = 0; k < 3; k++) {                       // 歸鳥
            const int x = (int)(40 + k * 9 + beat * .15) % 150 - 10, y = 7 + k * 3 + (int)((n / 6 + k) % 2);
            dot(x, y); dot(x + 1, y + 1); dot(x + 2, y);
        }
    } else {
        for (unsigned i = 0; i < sizeof(GD_ORB_MOON); i += 2) dot(GD_ORB_MOON[i], GD_ORB_MOON[i + 1]);
        stars(n);
    }
}

// 遠景（示意程式的 skyline 與 far）：一欄一欄算輪廓線的高度並畫出來，順便記下這一欄天上的東西最低能畫到第幾列。
// 輪廓線用 Q31 的整數算（top），和改過的示意程式（tools/game_ref.py）的浮點結果完全相等，因為那邊每一步都沒有捨入
static void backdrop_far(int place, int time, double s25)
{
    for (int x = 0; x < W; x++) {
        const double u = s_xd[x] + s25;
        const num_t n = split(u);
        bool frac;
        const uint64_t fu = ifloor(n, &frac);               // int(u)
        int64_t top = 38ll << 31;
        int y = 38;
        if (place == FOREST) {                              // 29 + 6 sin(u/13) + 3 sin(u/5.3)
            top = (29ll << 31) + 12ll * isin(phase(n, GD_K_SIN_13)) + 6ll * isin(phase(n, GD_K_SIN_5_3));
            y = round_q31(top);
            if (x % 2 == 0) px(x, y, 1);
        } else if (place == SNOW) {                         // 37 - max(19 * 三角波^1.2, 10 * 另一個三角波 + 2)
            const num_t v1 = split(u / 46), v2 = split((u + 19) / 29);
            bool cap;                                       // 山頂有沒有積雪
            if (v1.e >= -52 && v2.e >= -52) {               // 兩個都 >= 1（開機十幾秒後一直是這樣）：用整數模擬浮點
                const uint64_t peak = tri52(v1), a = (uint64_t)19 * pow12((uint32_t)(peak >> 22)) << 22;
                const uint64_t b = rne53(rne53(10 * tri52(v2)) + (2ull << 52)), v = rne53((37ull << 52) - (a > b ? a : b));
                const uint64_t r = v & ((1ull << 52) - 1);
                y = (int)(v >> 52) + (r > 1ull << 51 || (r == 1ull << 51 && (v >> 52 & 1)));
                s_sky[x] = (int8_t)((int)(v >> 52) + (r != 0) - 2);
                cap = peak > GD_SNOWCAP;
            } else {
                const double peak = tri(u, 46), w = !(peak > 0) ? 0 : peak >= 1 ? 1 : pow12((uint32_t)(peak * 1073741824.0)) / 1073741824.0;
                const double a = 19 * w, b = 10 * tri(u + 19, 29) + 2, v = 37 - (b > a ? b : a);
                double c = floor(v - 1);
                if (v - 1 > c) c += 1;
                y = pyround(v);
                s_sky[x] = (int8_t)(c - 1);
                cap = peak > .68;
            }
            px(x, y, 1);
            for (int q = 1; cap && q < 3 + (umod(fu, 3) == 0); q++) px(x, y + q, 1);
            continue;
        } else if (place == DESERT) {                       // 35 + 3 sin(u/21) + 1.5 sin(u/8)，偶爾一座金字塔
            const uint32_t m = umod(fu, 170);               // u % 170 的整數部分；金字塔在 48 < u % 170 < 72
            top = (35ll << 31) + 6ll * isin(phase(n, GD_K_SIN_21)) + 3ll * isin(phase(n, GD_K_SIN_8));
            y = round_q31(top);
            if ((m > 48 || (m == 48 && frac)) && m < 72) {
                const double side = 25 + fabs(pymod(u, 170.0) - 60), dune = (double)top / 2147483648.0, v = side < dune ? side : dune;
                double c = floor(v - 1);
                if (v - 1 > c) c += 1;
                y = pyround(v);
                s_sky[x] = (int8_t)(c - 1);
                px(x, y, 1);
                if (m > 60 || (m == 60 && frac))            // 金字塔背光的一面
                    for (int q = y + 1; q < 37; q++)
                        if ((x + q) % 2 == 0) px(x, q, 1);
                continue;
            }
            if (x % 2 == 0) px(x, y, 1);
            if (umod(fu, 3) == 0 && icos(phase(split(u / 21), GD_K_TURN)) <= GD_SHADE) px(x, y + 2, 1);        // 沙丘的陰影
        } else {                                            // 城鎮：每 18 點一棟，牆高三種
            const uint32_t o = umod(fu, 18), nth = (uint32_t)((fu >> 32 ? fu / 18 : (uint32_t)fu / 18) % 6);
            const int h = 9 + (int)(nth % 3) * 3;
            const int8_t *roof = GD_TOWN[nth % 3 * 18 + o];
            y = roof[0];
            s_sky[x] = roof[1];
            if (2 <= o && o <= 15) {                        // 屋頂、牆、房子之間的底線都是虛線：橫的線偶數欄才亮，直的線偶數列才亮
                if (x % 2 == 0) px(x, y, 1);
                if (o == 2 || o == 15)
                    for (int q = y + (y & 1); q < 39; q += 2) px(x, q, 1);
                if (o >= 5 && o <= 7 && (time == NIGHT || (time == DUSK && nth % 2 == 0))) {       // 一扇窗：晚上亮燈（實心）
                    px(x, 38 - h + 2, 1); px(x, 38 - h + 3, 1);
                }
            } else if (x % 2 == 0) px(x, 38, 1);
            continue;
        }
        s_sky[x] = (int8_t)((int)((top + 0x7fffffff) >> 31) - 2);          // 最大的 y 使得 y < top - 1
    }
}

static int mid_x(int k, double sc) { return (int)pymod(k * 47 - sc * .5, 188.0) - 20; }     // 近景的第 k 個小物在第幾欄
static void mid(int place, int time, double sc, uint32_t t)
{
    static const int8_t glow[5][2] = {{-2, 1}, {6, 1}, {-1, -2}, {5, -2}, {2, -3}};
    for (int k = 0; k < 4; k++) {
        int name = GD_MID[place][k % 2];
        const int x = mid_x(k, sc);
        if (name == GD_SC_LAMP && time != DAY) {
            name = GD_SC_LAMP_ON;
            for (int i = 0; i < 5; i++)                     // 燈光
                if (imod((int)(tick_of(t) / 5 % 3) + glow[i][0], 3)) px(x + glow[i][0], G - 14 + glow[i][1] + 1, 1);
        }
        const int w = GD_SC[name][0], h = GD_SC[name][1], o = GD_SC[name][2], y = G - h;
        for (int j = 0; j < h; j++)
            for (int i = 0; i < w; i++)
                if (GD_SC_ROW[(o + j) * 2] >> i & 1) px(x + i, y + j, GD_SC_ROW[(o + j) * 2 + 1] >> i & 1);
    }
}

// swept＝計時器的衝擊波掃了多遠（-1＝沒有）：離中心這麼近的小草、雪堆、石板縫、飄雪都不畫，只留地面線
static void gpx(int x, int y, int swept) { if (y == G || (x > GD_CAMP_CX ? x - GD_CAMP_CX : GD_CAMP_CX - x) > swept) px(x, y, 1); }
static void ground(int place, double sc, uint32_t t, int swept)
{
    for (int x = 0; x < W; x++) {
        bool frac;
        const uint64_t u = ifloor(split(s_xd[x] + sc), &frac);          // int(x + s)
        px(x, G, 1);
        if (place == FOREST) {
            if (umod(u, 17) == 9) { gpx(x, G - 1, swept); gpx(x + 1, G - 2, swept); }
        } else if (place == SNOW) {
            const uint32_t a = umod(u, 23);
            if (a < 6) gpx(x, 1 <= a && a <= 4 ? G - 1 : G, swept);              // 雪堆
        } else if (place == TOWN) {                         // 石板路：每 8 點一道縫
            if (((uint32_t)u & 7) == 0) gpx(x, G + 1, swept);
        }                                                   // 地面下只剩第 55 列
    }
    if (place == SNOW) {                                    // 飄雪
        const double beat = beat_of(t);
        for (int i = 0; i < 16; i++) {
            const double x = pymod(i * 37 - beat * (.3 + i % 3 * .15), W);
            if (swept < 0 || fabs(x - GD_CAMP_CX) > swept) pxf(x, pymod(i * 23 + beat * (.5 + i % 4 * .12), 51.0), 1);
        }
    }
}

static void stage_draw(double sc, uint32_t t, uint32_t idx, int swept)        // swept 見 ground()；近景的小物那時由計時器自己畫（要飛走）
{
    const int place = (int)(idx % 4), time = (int)(idx % 3);
    backdrop_far(place, time, sc * .25);                    // 示意程式先畫天空再畫遠景。天空只有雲的裡面會畫暗點，而且只畫在輪廓線上面，那裡沒有遠景的點，所以先後不影響結果
    sky(place, time, t);
    if (swept < 0) mid(place, time, sc, t);
    ground(place, sc, t, swept);
}

// ---- 遊戲（idle.py 的 class Game）----
static uint32_t where(void) { return s.area; }
static void moving_on(void)                                 // 打倒 100 隻、而且在這裡待滿一分鐘，才換下一個場景（用格數算，遊戲停住時也跟著停）
{
    if (s.kills - s.base >= GD_PER && s.t - s.since >= GD_STAY) { s.area++; s.base = s.kills; s.since = s.t; }
}

static void backdrop(void)                                  // 背景。換場時新場景從右邊進來
{
    if (where() != s.scene && !s.wipe) s.wipe = GD_WIPE;
    if (s.wipe && !--s.wipe) s.scene = where();
    memset(s_fbw, 0, sizeof(s_fbw));
    stage_draw(s.s, s.t, s.scene, -1);
    if (s.wipe) {
        memcpy(s_oldw, s_fbw, sizeof(s_fbw));
        memset(s_fbw, 0, sizeof(s_fbw));
        stage_draw(s.s, s.t, where(), -1);
        const int cut = W * s.wipe / GD_WIPE;
        for (int y = 0; y < H; y++) memcpy(s_fb[y], s_old[y], (size_t)cut);
        for (int y = 0; y < G; y += 2) px(cut, y, 1);
    }
}

static void fx_add(int kind, double x, double y, int n)
{
    if (s.nfx >= MAX_FX) { s.dropped++; return; }
    s.fx[s.nfx++] = (fx_t){.kind = (uint8_t)kind, .x = x, .y = y, .n = (uint8_t)n};
}
static void fx_fade(void)                                   // 效果活滿格數就消失：各招自己的效果活幾格看 GD_FX_LIFE，其餘 GD_FX_SHARED 格
{
    int n = 0;
    for (int i = 0; i < s.nfx; i++)
        if (s.fx[i].age < (s.fx[i].kind >= FX_SKILL ? GD_FX_LIFE[s.fx[i].kind - FX_SKILL] : GD_FX_SHARED)) s.fx[n++] = s.fx[i];
    s.nfx = n;
}

static void add(int kind, double x)
{
    if (s.nmob >= MAX_MOB) { s.dropped++; return; }
    s.mob[s.nmob++] = (mob_t){.kind = (uint8_t)kind, .x = x, .hp = GD_KIND_HP[kind], .id = s.next_id++};
}
static void mob_remove(int i)
{
    memmove(&s.mob[i], &s.mob[i + 1], (size_t)(s.nmob - i - 1) * sizeof(mob_t));
    s.nmob--;
}
static int mob_find(uint16_t id)
{
    for (int i = 0; i < s.nmob; i++)
        if (s.mob[i].id == id) return i;
    return -1;
}

static void hurt_as(int i, int n, int how)                  // how＝打倒時的樣子：FX_POP 散開成小點、FX_WHITE 整隻變白就消失、FX_SQUASH 壓扁
{
    if (i < 0) return;
    mob_t *e = &s.mob[i];
    if (e->ice) return;                                     // 已經凍成冰塊的不再受傷，等它自己爆掉
    e->hp = (int16_t)(e->hp - n); e->hit = GD_HIT;
    if (e->hp <= 0) {
        s.kills++;
        if (how == FX_SQUASH) fx_add(FX_SQUASH, e->x + kind_w(e->kind) / 2.0, 0, e->kind);
        else if (how == FX_WHITE) fx_add(FX_WHITE, (int)e->x + 2, G - GD_KIND_LIFT[e->kind] - kind_h(e->kind), e->kind);      // 往後頓 2 點
        else fx_add(FX_POP, e->x + kind_w(e->kind) / 2.0, G - GD_KIND_LIFT[e->kind] - kind_h(e->kind) / 2.0, e->kind == K_BOSS ? 16 : 8);
        mob_remove(i);
    }
}

static void hurt(int i, int n) { hurt_as(i, n, FX_POP); }

static bool firing(void);
static bool holding(int skill);
static int pick(void)                                       // 下一隻要出哪種怪：每 40 隻出一個寶箱
{
    return ++s.made % 40 == 0 ? K_BOSS : (int)mt_below(&s.rnd, 4);
}

static void march(void)                                     // 怪物往前擠、補上新的怪。凍成冰塊的不動，時間到就連冰塊一起爆掉
{
    for (int i = 0; i < s.nmob;) {
        mob_t *e = &s.mob[i];
        if (e->ice && !--e->ice) {
            s.kills++;
            fx_add(FX_SHARDS, e->x + kind_w(e->kind) / 2.0, G - GD_KIND_LIFT[e->kind] - kind_h(e->kind) / 2.0, kind_w(e->kind));
            mob_remove(i);
        } else i++;
    }
    const int64_t after = (int64_t)s.t - s.swing - GD_SWING_HIT;            // 揮擊打中後第幾格：白痕還亮著，後面的怪先不動（大招期間不管）
    if (!s.in_ult && 0 <= after && after < GD_HIT_WAIT) return;
    const bool fast = firing();                             // 按住連發時怪往前補得快一點
    double limit = GD_FRONT;                                // 後面的怪緊貼前一隻，空出來就往前擠
    for (int i = 0; i < s.nmob; i++) {
        mob_t *e = &s.mob[i];
        if (e->x > limit && !e->ice) {
            const double b = e->x - (e->x < 60 ? GD_RUSH : GD_RUSH_FAR) * (fast ? GD_HURRY : 1);
            e->x = b > limit ? b : limit;
        }
        limit = e->x + GD_KIND_ROOM[e->kind];
    }
    while (s.nmob < 9) {
        double far_x = 0;
        for (int i = 0; i < s.nmob; i++)
            if (s.mob[i].x + GD_KIND_ROOM[s.mob[i].kind] > far_x) far_x = s.mob[i].x + GD_KIND_ROOM[s.mob[i].kind];
        const int kind = pick();
        const double x = far_x + mt_randint(&s.rnd, 0, 5);
        add(kind, x > W + 2 ? x : W + 2);
    }
}

static void fill(void)                                      // 放大招時趁臉部特寫蓋住畫面把怪補滿：原有的往前排緊，後面補到排出畫面右邊
{
    int limit = GD_FRONT;
    for (int i = 0; i < s.nmob; i++) {
        s.mob[i].x = limit; s.mob[i].hit = 0;
        limit += GD_KIND_ROOM[s.mob[i].kind];
    }
    while (limit < W) {
        const int k = pick();
        add(k, limit);
        limit += GD_KIND_ROOM[k];
    }
}

static void hits_fade(void)
{
    for (int i = 0; i < s.nmob; i++)
        if (s.mob[i].hit) s.mob[i].hit--;
}

static void wipe_out(void)                                  // 畫面上的怪一次全滅（光束、隕石）：沒有倒下的效果；畫面外的也一起清掉，但不算進擊殺數
{
    for (int i = 0; i < s.nmob; i++) s.kills += s.mob[i].x < W;
    s.nmob = 0;
}

static void strike(int c)                                   // 雷雲落雷的第 c 格：每道閃電劈到哪裡，哪裡的怪就倒；接著補怪進場，最後一道全部清掉
{
    uint16_t ids[MAX_MOB];
    for (int k = 0; k < GD_BOLTS; k++) {
        if (c != GD_BOLT[k][0]) continue;
        int n = 0;
        for (int i = 0; i < s.nmob; i++)
            if (fabs(s.mob[i].x + kind_w(s.mob[i].kind) / 2.0 - GD_BOLT[k][1]) <= 8) ids[n++] = s.mob[i].id;
        for (int i = 0; i < n; i++) hurt(mob_find(ids[i]), 99);
    }
    if (GD_BOLT[GD_BOLTS - 1][0] + 3 < c && c < GD_FINAL_AT) march();
    if (c == GD_FINAL_AT) {
        int n = 0;
        for (int i = 0; i < s.nmob; i++)
            if (s.mob[i].x < W) ids[n++] = s.mob[i].id;
        for (int i = 0; i < n; i++) hurt(mob_find(ids[i]), 99);
    }
    hits_fade();
}

static void storm(int c)                                    // 暴風雪的第 c 格：怪物照常走進畫面，進畫面後每 0.5 秒扣 1 點；血扣完就凍成冰塊
{
    march();
    for (int i = 0; c < GD_STORM && i < s.nmob; i++) {
        mob_t *e = &s.mob[i];
        if (e->x < W - 4 && !e->ice && ++e->cold % GD_STORM_EVERY == 0) {
            e->hp--; e->hit = GD_HIT;
            if (e->hp <= 0) e->ice = GD_ICE_HOLD;
        }
    }
    hits_fade();
}

// 小招。示意程式用「內容相同」判斷是不是同一個小招（Python 的 list 比較），這裡照做
static bool same(const mval_t *a, const mval_t *b) { return a->kind == b->kind && a->x == b->x && a->age == b->age && a->state == b->state && a->side == b->side; }
static const mval_t *by_value(const byref_t *r)
{
    for (int i = 0; r->live && i < s.nmove; i++)
        if (s.move[i].id == r->id) return &s.move[i].v;
    return &r->v;
}
static bool in_by(const mob_t *e, const move_t *v)
{
    for (int i = 0; i < e->nby; i++)
        if (same(by_value(&e->by[i]), &v->v)) return true;
    return false;
}
static void by_add(mob_t *e, const move_t *v)
{
    if (e->nby >= MAX_BY) { s.dropped++; return; }
    e->by[e->nby++] = (byref_t){.id = v->id, .live = true, .v = v->v};
}
static void moves_remove(const move_t *v)
{
    for (int i = 0; i < s.nmove; i++)
        if (!s.move[i].gone && same(&s.move[i].v, &v->v)) { s.move[i].gone = true; return; }
}
static void moves_sweep(bool all)                           // 把消失的小招從表上拿掉；打過的怪記下它最後的樣子
{
    int n = 0;
    for (int i = 0; i < s.nmove; i++) {
        if (!all && !s.move[i].gone) { s.move[n++] = s.move[i]; continue; }
        for (int k = 0; k < s.nmob; k++)
            for (int b = 0; b < s.mob[k].nby; b++)
                if (s.mob[k].by[b].live && s.mob[k].by[b].id == s.move[i].id) s.mob[k].by[b] = (byref_t){.v = s.move[i].v};
    }
    s.nmove = n;
}
static void move_add(int kind, double x)
{
    if (s.nmove >= MAX_MOVE) { s.dropped++; return; }
    s.move[s.nmove++] = (move_t){.id = s.next_id++, .v = {.kind = (uint8_t)kind, .x = x}};
}

// 按住連發：按下先放一發，按住超過連按兩下的時間才開始算連發，所以不會和放大招混在一起；連發的每一發不算「按一下」。
// 放大招、進計時器時清掉按住的，結束後要重新按。同時按住幾顆就幾招一起連發，各照自己的節奏（照按下的先後處理）
static int hold_find(int skill) { for (int i = 0; i < s.nhold; i++) if (s.hold[i].skill == skill) return i; return -1; }
static bool holding(int skill) { const int i = hold_find(skill); return i >= 0 && s.t - s.hold[i].at > GD_DOUBLE; }
static bool firing(void) { for (int i = 0; i < s.nhold; i++) if (s.t - s.hold[i].at > GD_DOUBLE) return true; return false; }
static void hold_drop(int skill)                            // 放開
{
    const int i = hold_find(skill);
    if (i >= 0) memmove(&s.hold[i], &s.hold[i + 1], (size_t)(--s.nhold - i) * sizeof(s.hold[0]));
}
static void drop_all(void)                                  // 放大招、進計時器時：還沒消失的小招一律清掉，按住的也要重新按才會再連發
{
    moves_sweep(true); s.nfx = s.ncone = s.nhold = s.cast = 0; s.chop = s.bow = s.arrow = s.zap = -1;
}

static void key(int skill)                                  // 每顆獨立的按鈕各放一招，不加碼；按下時做什麼看招式表
{
    if (s.in_ult) return;
    if (s.tap == skill && s.t - s.tap_at <= GD_DOUBLE) {    // 同一顆連按兩下：放這一招的大招（第一下的小招已經放出去了）
        s.kind = skill; s.tap = -1; s.ult = -1; s.in_ult = true;
        drop_all();
        return;
    }
    s.tap = skill; s.tap_at = s.t;
    int i = hold_find(skill);
    if (i < 0) { i = s.nhold++; s.hold[i].skill = (uint8_t)skill; }
    s.hold[i].at = s.hold[i].last = s.t; s.fired = s.t; s.by = skill;
    s.cast = GD_CAST;
    if (SKILL[skill].cast) SKILL[skill].cast();
}

static void repeat(void)
{
    for (int i = 0; !s.in_ult && i < s.nhold; i++) {
        const int k = s.hold[i].skill;
        if (!holding(k)) continue;
        const int64_t t = s.t, idle = t - GD_SWING_HIT - 6;
        s.swing = t - s.swing > GD_SWING_HIT ? (s.swing < idle ? s.swing : idle) : t - 99;     // 按住時不做平常的揮擊
        if (!GD_EVERY[k]) continue;                         // 大劍、地面打開、光弓自己接著做
        if (s.cast < 2) s.cast = 2;
        if (s.t - s.hold[i].last < GD_EVERY[k]) continue;
        s.hold[i].last = s.t; s.fired = s.t; s.by = k; s.cast = GD_CAST;
        SKILL[k].cast();
    }
}

static void moves_step(void)
{
    const int n0 = s.nmove;
    for (int a = 0; a < n0; a++) SKILL[s.move[a].v.kind].shot_fly(&s.move[a]);
    moves_sweep(false);
}

// ---- 畫面 ----
static int ult_pose(int c)                                  // 大招效果的第 c 格主角用哪個姿勢；有的每 3 拍和下一個輪流（高舉法杖時一上一下）
{
    const int pose = GD_ULT_POSE[s.kind][c];
    return (pose & 0x7fff) + (pose & 0x8000 ? (int)(tick_of(s.t) / 3 % 2) : 0);
}
static void hero(int pose) { layer(GD_HERO[pose][s.t / GD_STEP_LEN % GD_STEPS]); }      // 主角：每個姿勢、走到第幾步各一張事先畫好的圖

// 背景讓開：主角和法杖周圍塗暗（主角模組的 clear）。形狀跟姿勢與走到第幾步有關，事先畫好、存成一列一列的橫段
// （GD_CLEAR_RUN：列、第一欄、最後一欄，都在畫面內），這裡一段清一次
static void clear_runs(int k)
{
    for (int i = GD_CLEAR_AT[k]; i < GD_CLEAR_AT[k + 1]; i++)
        memset(&s_fb[GD_CLEAR_RUN[i][0]][GD_CLEAR_RUN[i][1]], 0, (size_t)(GD_CLEAR_RUN[i][2] - GD_CLEAR_RUN[i][1] + 1));
}
static void clear_hero(int pose) { clear_runs(GD_HERO_CLEAR[pose][s.t / GD_STEP_LEN % GD_STEPS]); }

static void draw_embers(double shift, double power)        // 隕石留下的餘火：一撮一撮跳動的小火苗，跟著地面往後退
{
    const uint32_t t3 = s.t / 3;
    for (int n = 0; n < GD_EMBERS; n++) {
        const double x0 = GD_EMBER_X[n] - shift;
        if (!(-3 < x0 && x0 < 131)) continue;
        const int h = pyround(power * (3 + (int)((n * 5 + (uint64_t)t3 * 3 + n * n) % 5))), x = pyround(x0);
        for (int j = 0; j < h; j++) {
            const int half = (h - j) / 3, lean = j > 1 ? (int)((t3 + j + n) % 3) - 1 : 0;
            for (int i = -half; i <= half; i++) px(x + i + lean, G - 1 - j, 1);
        }
        if (h >= 5) { px(x, G - 1, 0); px(x, G - 2, 0); }   // 火苗中心的暗芯
    }
}

// 一隻怪這一格畫在哪裡、用哪一張圖（idle.py 的 layout）；回傳圖的編號。*x 已含被打中時往後的 2 點
static int place(const mob_t *e, int *x, int *y)
{
    static const uint8_t hop[4] = {0, 1, 2, 1};
    const int ice = e->ice;
    const uint32_t n = tick_of(s.t) + (uint32_t)((int)e->x / 40);         // 第幾拍；錯開每隻的動作
    int id = GD_KIND_SPR[e->kind], lift = GD_KIND_LIFT[e->kind];
    if (ice) {}                                             // 凍住了就不動
    else if (e->kind == K_GHOST) { id = n / 5 % 2 ? GD_SPR_GHOST1 : GD_SPR_GHOST0; lift += hop[n / 4 % 4]; }
    else if (e->kind == K_BOSS) id = n / 6 % 2 ? GD_SPR_CHEST1 : GD_SPR_CHEST0;
    else if (e->kind == K_SLIME) id = n / 5 % 2 ? GD_SPR_SLIME2 : GD_SPR_SLIME;
    else if (e->kind == K_SHROOM) lift += hop[n / 3 % 4];
    else if (e->kind == K_STUMP) lift += (int)(n / 6 % 2);
    *x = (int)(e->x + (e->hit && !ice ? 2 : 0));
    *y = G - GD_SPR[id][1] - lift;
    return id;
}

static void clear_mobs(void)                                // 每隻怪周圍的背景先讓開（在畫任何一隻怪之前做，所以只擋背景，不會吃掉旁邊的怪）
{
    for (int m = 0; GD_MOB_MARGIN > 1 && m < s.nmob; m++) {
        int x, y;
        const int id = place(&s.mob[m], &x, &y);
        clear_mob(x, y, id);
    }
}

static void draw_mobs(bool shake)                           // 畫所有的怪。shake＝每隻左右亂抖 1 點（大招集氣、光束剛射出、隕石落下時；每隻用一次亂數）
{
    for (int m = s.nmob - 1; m >= 0; m--) {                 // 從最後面畫到最前面：前面的怪蓋住後面的
        const mob_t *e = &s.mob[m];
        int x, y;
        const int ice = e->ice, ex = (int)e->x, id = place(e, &x, &y), w = GD_SPR[id][0], h = GD_SPR[id][1];
        if (shake) x = (int)(e->x + (e->hit && !ice ? 2 : 0) + ((int)mt_below(&s.rnd, 3) - 1));
        draw_mob(x, y, id, e->hit > 1);
        if (ice) {                                          // 冰塊：外框、反光，快爆之前出現裂痕
            const int x0 = ex - 2, x1 = ex + w + 1, y0 = y - 2, y1 = y + h + 1 < G - 1 ? y + h + 1 : G - 1;
            for (int x = x0; x <= x1; x++) { px(x, x0 < x && x < x1 ? y0 : y0 + 1, 1); px(x, y1, 1); }
            for (int yy = y0 + 1; yy <= y1; yy++) { px(x0, yy, 1); px(x1, yy, 1); }
            for (int i = 0; i < 4; i++) px(x0 + 3 + i, y0 + 5 - i, 1);
            for (int i = 0; i < 3; i++) px(x0 + 6 + i, y0 + 6 - i, 1);
            for (int i = 0; ice <= 5 && i < y1 - y0 - 1; i++) {
                const int zig = (x0 + x1) / 2 + (i % 6 < 3 ? 2 : -1);
                px(zig, y0 + 1 + i, 0); px(zig + 1, y0 + 1 + i, 1);
            }
        }
    }
}

static void draw_moves(void)                                // 冰錐與飛行中的小招：畫法看招式表
{
    for (int i = 0; i < s.ncone; i++) layer(GD_SHARD_SHOT[s.cone[i].spot][s.cone[i].age]);
    for (int m = 0; m < s.nmove; m++)
        if (SKILL[s.move[m].v.kind].shot_draw) SKILL[s.move[m].v.kind].shot_draw((int)s.move[m].v.x, s.move[m].v.age);
}

static void draw_fx(void)                                   // 打中的效果：怪倒下、變白、壓扁、冰塊爆開是共用的，其餘看招式表。和位置無關的部分查表（GD_POP8 等），這裡只加上位置
{
    for (int m = 0; m < s.nfx; m++) {
        const double fx = s.fx[m].x, fy = s.fx[m].y;
        const int age = s.fx[m].age, n = s.fx[m].n, kind = s.fx[m].kind;
        if (kind == FX_WHITE) {                             // 畫在白痕前面，外圍的暗邊讓牠和白痕分得開
            if (age <= GD_WHITE) draw_mob((int)fx, (int)fy, GD_KIND_SPR[n], true);
        } else if (kind == FX_SQUASH) {                     // 由上往下壓成 3 點高的薄片（飄著的幽靈也一路壓到地上），兩旁濺一點塵
            const int a = age - 1, q = a < GD_SQUASH_SQ - 1 ? a : GD_SQUASH_SQ - 1;
            if (a < 0 || a >= GD_SQUASH) continue;
            warp(GD_WARP_SQUASH[n][q], fx, GD_SQUASH_Y[n][q], true, G, ANYWHERE);
            for (int k = -1; k <= 1 && a >= 1; k += 2)
                for (int d = 0; d < 3; d++) px(pyround(fx + k * (kind_w(n) * .62 + a * 1.6 + d * 2)), G - 2 - (d * 2 + a) % 4, 1);
        } else if (kind == FX_POP) {                               // 怪被打倒：一圈散開的點
            for (int k = 0; k < n; k++) {
                const double *a = (n == 16 ? GD_POP16 : GD_POP8) + (k * GD_FX_SHARED + age) * 2;
                fbox(fx + a[0], (int)(fy + a[1]), age < 9 ? 2 : 1, 1);
            }
        } else if (kind == FX_SHARDS) {                     // 冰塊爆開的碎片
            int wi = 0;
            while (wi + 1 < (int)sizeof(GD_SHARD_W) && GD_SHARD_W[wi] != n) wi++;
            for (int k = 0; k < 12; k++) {
                const double *a = GD_SHARD + ((wi * 12 + k) * GD_FX_SHARED + age) * 2, x = fx + a[0], y = fy + a[1] + GD_SHARD_G[age];
                if (!(y < G)) continue;
                const fbase_t bx = fbase(x), by = fbase(y);
                px(FAT(&bx, 0, x), FAT(&by, 0, y), 1); px(FAT(&bx, 1, x + 1), FAT(&by, -1, y - 1), 1);
                if (k % 3 == 0) px(FAT(&bx, 1, x + 1), FAT(&by, 0, y), 1);
            }
        } else if (SKILL[kind - FX_SKILL].fx_draw) SKILL[kind - FX_SKILL].fx_draw(&s.fx[m]);
    }
}

static void small(int x, int y, const uint8_t *g)           // 4x6 的小字
{
    for (int j = 0; j < 6; j++)
        for (int i = 0; i < 4; i++)
            if (g[j] >> (3 - i) & 1) px(x + i, y + j, 1);
}

// 最上面一排。右上角：打倒了幾隻怪，數字靠右、前面一個小骷髏，暗底從骷髏左邊到螢幕右緣（寬度跟著位數變）；
// 左上角：時間與兩個小圖示。後面都墊暗底。位置與圖案都來自示意程式（game_data.h）。
static void top(bool kills)                                 // kills＝要不要畫右上角
{
    uint8_t digit[10];
    int n = 0;
    for (uint32_t v = s.kills; !n || v; v /= 10) digit[n++] = (uint8_t)(v % 10);
    const int kx = GD_KILL_X[n - 1];
    if (kills) box(kx, 0, W - kx, GD_KILL_H, 0);
    for (int j = 0; kills && j < GD_KILL_H; j++)
        for (unsigned r = GD_KILL_ICON[j]; r; r &= r - 1) px(kx + __builtin_ctz(r), j, 1);
    for (int k = 0; kills && k < n; k++) small(kx + GD_KILL_DIGIT + GD_KILL_STEP * k, GD_KILL_Y, GD_DIGIT[digit[n - 1 - k]]);
    box(0, 0, GD_TOP_W, GD_TOP_H, 0);
    const uint64_t *icon = GD_TOP_ICON[s.icons];            // 圖示的形狀與位置都來自示意程式（WiFi 三種 x 持續喚醒兩種）
    for (int j = 0; j < GD_TOP_H; j++)
        for (uint64_t r = icon[j]; r; r &= r - 1) px(__builtin_ctzll(r), j, 1);
    const uint8_t *dash = GD_SIGN[0];
    small(2, 1, s.synced ? GD_DIGIT[s.hour / 10] : dash); small(7, 1, s.synced ? GD_DIGIT[s.hour % 10] : dash);
    small(12, 1, GD_SIGN[1]);
    small(17, 1, s.synced ? GD_DIGIT[s.min / 10] : dash); small(22, 1, s.synced ? GD_DIGIT[s.min % 10] : dash);
}

static void shake(int dx, int dy)                           // 畫面震動：每一點取 (x + dx, y + dy) 的值，超出畫面就取邊緣
{
    memcpy(s_oldw, s_fbw, sizeof(s_fbw));
    for (int y = 0; y < H; y++) {
        const uint8_t *from = s_old[y + dy < 0 ? 0 : y + dy > H - 1 ? H - 1 : y + dy];
        if (dx >= 0) { memcpy(s_fb[y], from + dx, (size_t)(W - dx)); memset(s_fb[y] + W - dx, from[W - 1], (size_t)dx); }
        else { memset(s_fb[y], from[0], (size_t)-dx); memcpy(s_fb[y] - dx, from, (size_t)(W + dx)); }
    }
}

static int sway(int n)                                      // 放小招時身體跟著晃到第幾個姿勢：晃完之後停在最後兩個輪流，輕輕起伏
{
    const int k = (int)((int64_t)s.t - s.fired);
    return k < n ? k : n - 1 - (k - n) / 5 % 2;
}

static int slash_pose(void);
static int body_pose(int swing)                             // 一般畫面裡主角這一格的姿勢。swing＝平常的揮擊進行到第幾格（-1＝沒有在揮）：照時間表 GD_SWING 換姿勢
{
    const int64_t k = (int64_t)s.t - s.fired;
    if (s.chop >= 0) return GD_POSE_BLADE0 + s.chop;
    if (holding(GD_SKILL_BLIZZARD) || s.ncone) return GD_POSE_ICE0 + sway(GD_POSE_ICE11 - GD_POSE_ICE0 + 1);         // 聚冰
    if (s.by == GD_SKILL_THUNDER && holding(GD_SKILL_THUNDER)) return GD_POSE_SPIN0;           // 閃電按住：法杖在身前旋轉（杖由 bolt_over() 畫）
    if (s.by == GD_SKILL_THUNDER && s.cast && k < GD_LEN(GD_TAP)) return GD_TAP[k];            // 閃電按一下：高舉、杖尾點地
    const int slash = slash_pose();
    if (slash >= 0) return GD_POSE_SLASH0 + slash;
    if (s.bow >= 0 && s.bow < GD_BOW_REST) return GD_POSE_BOW0 + GD_BOW_POSE[s.bow];           // 拉光弓（手上沒有法杖）
    if (s.cast) return GD_POSE_KICK0 + sway(GD_POSE_KICK8 - GD_POSE_KICK0 + 1);
    return swing >= 0 ? (s.horizontal ? GD_POSE_H0 : GD_POSE_V0) + GD_SWING[swing] : GD_POSE_REST;
}

static void draw(bool bar)
{
    const int64_t tick = (int64_t)s.t - s.swing;
    const bool swing = !(s.chop >= 0 || holding(GD_SKILL_BLIZZARD) || s.ncone || (s.bow >= 0 && s.bow < GD_BOW_REST) || s.cast || (s.by == GD_SKILL_THUNDER && holding(GD_SKILL_THUNDER))) && tick >= 0 && tick < GD_SWING_LEN;
    const int pose = s.pose = body_pose(swing ? (int)tick : -1);
    backdrop();
    clear_hero(pose);                                       // 人與怪物周圍的背景先讓開（加寬的暗邊只擋背景）
    clear_mobs();
    if (s.embers) draw_embers(s.s - s.ember_s, s.ember_life / 30.0 < 1 ? s.ember_life / 30.0 : 1);
    draw_mobs(false);
    hero(pose);
    const int trail = swing ? (int)tick - GD_SWING_HIT : -1;                // 揮擊的白痕：從打中的那一格起留幾格，畫在主角與法杖前面
    if (trail >= 0 && trail < GD_TRAIL_LEN) layer(GD_TRAIL[s.horizontal][trail]);
    draw_moves();
    draw_fx();
    int dx = 0;                                             // 各招畫在最上面的東西（大劍劈砍）；有的會讓畫面左右震一下，時間和擊殺數不跟著震
    for (int k = 0; k < GD_SKILLS; k++)
        if (SKILL[k].over) { const int d = SKILL[k].over(); if (d) dx = d; }
    if (dx) shake(dx, 0);
    if (bar) top(true);
}

// ---- 大招（ult.py）----
static int art(int x, int y, bool shut)                     // 特寫圖上的一點
{
    if (shut && x >= GD_SHUT_X0 && x <= GD_SHUT_X1 && y >= GD_SHUT_Y0 && y <= GD_SHUT_Y1)
        return GD_SHUT[(y - GD_SHUT_Y0) * GD_SHUT_STRIDE + ((x - GD_SHUT_X0) >> 3)] >> ((x - GD_SHUT_X0) & 7) & 1;
    return GD_ART[y * 32 + (x >> 3)] >> (x & 7) & 1;
}

// 臉部特寫：每一點都照原圖，只移動鏡頭。開頭先是整個畫面的圖，然後上下往中間收成一條橫幅（上下留黑），定格後眨眼，
// 招式名稱（橫排的符文）在橫幅下面一個一個出現，最後整條往左衝出去。每一格的鏡頭、橫幅的範圍與符文的每個點都在 game_data.h
// （產生時確認過不會超出畫面與原圖，所以這裡直接寫畫面，不逐點檢查）
static void band(int t, int kind)
{
    const int16_t *c = GD_CUT[t];
    const int off = c[0], y0 = c[1], h = c[2], cx = c[3] + off, cy = c[4], n = W - off;
    const bool shut = c[5];
    for (int y = y0; n > 0 && y < y0 + h; y++) {
        const uint8_t *row = GD_ART + (y + cy) * 32;
        uint8_t *d = s_fb[y];
        if (shut && y + cy >= GD_SHUT_Y0 && y + cy <= GD_SHUT_Y1)           // 閉眼時眼睛那幾列：有一塊要換成閉眼的圖
            for (int x = 0; x < n; x++) d[x] = (uint8_t)art(x + cx, y + cy, true);
        else
            for (int x = 0, sx = cx; x < n; x++, sx++) d[x] = row[sx >> 3] >> (sx & 7) & 1;
    }
    if (c[6]) { box(0, y0 - 1, n, 1, 1); box(0, y0 + h, n, 1, 1); }         // 橫幅上下各一條亮線（全圖時沒有），最後跟著橫幅一起往左衝出去
    const int nx = GD_NAME_X[kind][t] - off;                // 名稱這一格的左緣：放得下的靠右不動，太長的整串從右往左捲；最後都跟著橫幅衝出去
    for (int i = GD_RUNE_AT[kind]; i < GD_RUNE_AT[kind + 1]; i++)
        if (t >= GD_RUNE[i][2]) px(nx + GD_RUNE[i][0], GD_RUNE[i][1], 1);
}

static void ghosts(int c)                                   // 光束裡的怪：只剩斷斷續續的外輪廓，被往後推、越來越碎，最後沖散
{
    const double t = beat_of((uint32_t)c), fade = t < 2 ? 0 : t < 6 ? 1 : t < 18 ? 1 - (t - 6) / 12 : 0, push = (t > 4 ? t - 4 : 0) * 1.3;
    const int8_t *core = GD_BEAM_CORE[c];
    if (!(fade > 0)) return;
    // 示意程式每一點都算 int(整數 + push)。push 的小數部分離 0 和 1 夠遠時（實際上都是），浮點加法的捨入不會跨過整數，直接加 int(push) 就好
    const int whole = (int)push;
    const bool safe = push - whole == 0 || (push - whole > 1e-6 && push - whole < 1 - 1e-6);
    int dense = (int)(11 * fade);                           // 外圈的點有幾成要畫：示意程式的「< 11 * fade」，換成整數比較
    if (dense < 11 * fade) dense++;
    for (int n = 0; n < s.nghost; n++) {
        const int gx = s.ghost[n].x, gy = s.ghost[n].y, id = s.ghost[n].spr, h = GD_SPR[id][1], o = GD_SPR[id][2];
        for (int pass = 0; pass < 2; pass++)                // 先畫整個剪影在光束實心部分裡的點，再畫外圈
            for (int j = 0; j < h; j++) {
                const int lo = GD_SPR_LO[o + j], hi = GD_SPR_HI[o + j], y = gy + j, lean = pass && c >= 8 ? (c + j) % 3 - 1 : 0;
                if (lo < 0 || y < 0 || y >= H) continue;
                const int up_lo = j ? GD_SPR_LO[o + j - 1] : -1, up_hi = j ? GD_SPR_HI[o + j - 1] : -1;
                const int dn_lo = j + 1 < h ? GD_SPR_LO[o + j + 1] : -1, dn_hi = j + 1 < h ? GD_SPR_HI[o + j + 1] : -1;
                const int dy = y - GD_BEAM_CY < 0 ? GD_BEAM_CY - y : y - GD_BEAM_CY;
                for (int i = lo; i <= hi; i++) {
                    const int x = safe ? gx + i + whole + lean : pass ? (int)(gx + i + push + lean) : (int)(gx + i + push);
#ifdef GAME_SELFCHECK
                    s.dropped += x != (pass ? (int)(gx + i + push + lean) : (int)(gx + i + push));
#endif
                    if (x < 0 || x >= W) continue;
                    if (!pass) {
                        if (dy <= core[x]) s_fb[y][x] = 1;
                        continue;
                    }
                    const bool rim = i == lo || i == hi || up_lo < 0 || i < up_lo || i > up_hi || dn_lo < 0 || i < dn_lo || i > dn_hi;
                    if (rim && (i * 7 + j * 13 + n * 5 + c / 3 * 3) % 16 < dense) s_fb[y][x] = dy > core[x];
                }
            }
    }
}

// ---- 劍雨連射（swords.py 與 idle.py 的 volley）----
// 門、探出來的劍尖、大波紋、巨劍、聖光只跟第幾格有關，事先畫好。射出去的劍瞄準哪隻怪是亂數，所以飛行、碰撞、插地在這裡算。
// 劍上每一點的位置示意程式用浮點算（門的位置 + 方向 × 距離，再往 0 捨去）；這裡用 Q40 的整數（GD_SW_COS、GD_SW_SIN 是 cos、sin 的一半放大 2^40），
// 產生 game_data.h 時已經把所有的門、角度、距離都算過一遍，確認和浮點的結果相同；加上 GAME_SELFCHECK 時每一點再核對一次
#define Q40(v) ((int64_t)(v) << 40)
static int trunc40(int64_t v) { return (int)(v >= 0 ? v >> 40 : -(-v >> 40)); }     // 同 Python 的 int()：往 0 捨去

static void sw_px(const sword_t *b, int a2, int w2, bool floor)             // 劍上的一點：沿著方向 a2 / 2 點、往旁邊 w2 / 2 點
{
    const int64_t ch = GD_SW_COS[b->ang], sh = GD_SW_SIN[b->ang];
    const int64_t tx = Q40(GD_SW_GATE[b->gate][0]) + ch * a2 - sh * w2, ty = Q40(GD_SW_GATE[b->gate][1]) + sh * a2 + ch * w2;
#ifdef GAME_SELFCHECK
    const double x = GD_SW_GATE[b->gate][0] + GD_SW_COSD[b->ang] * (a2 / 2.0) - GD_SW_SIND[b->ang] * (w2 / 2.0);
    const double y = GD_SW_GATE[b->gate][1] + GD_SW_SIND[b->ang] * (a2 / 2.0) + GD_SW_COSD[b->ang] * (w2 / 2.0);
    s.dropped += (int)x != trunc40(tx) || (int)y != trunc40(ty) || (y < G) != (ty < Q40(G));
#endif
    if (!floor || ty < Q40(G)) px(trunc40(tx), trunc40(ty), 1);             // floor＝插在地上的劍，地面以下不畫
}

static void blade(const sword_t *b, bool floor)             // 畫一把劍：劍尖離門 out 點，還在門後面的部分不畫。每點多取半點，轉了角度才不會有洞
{
    for (unsigned i = 0; i < sizeof(GD_SW_SHAPE) / sizeof(GD_SW_SHAPE[0]); i++) {
        const int a2 = 2 * (b->out - GD_SW_L + GD_SW_SHAPE[i][0]), w2 = 2 * GD_SW_SHAPE[i][1];
        for (int du = a2 < 0 ? -a2 : 0; du < 2; du++) {
            sw_px(b, a2 + du, w2, floor);
            if (w2) sw_px(b, a2 + du, w2 + 1, floor);
        }
    }
}

static void swords_draw(int c)                              // 這一格飛行中的劍（和拖在後面的虛線）、插在地上的劍、打中怪的火花；都只畫亮點
{
    for (int i = 0; i < s.sw.nfly; i++) {
        blade(&s.sw.fly[i], false);
        for (int a = 0; a < s.sw.fly[i].out - GD_SW_L - 2; a += 2) sw_px(&s.sw.fly[i], 2 * a, 0, false);
    }
    for (int i = 0; i < s.sw.nstuck; i++) {                 // 插在地上的劍停一下就消失，最後 4 格閃爍
        const int k = c - s.sw.stuck[i].f;
        if (0 < k && k < GD_SW_STUCK && (k < GD_SW_STUCK - 4 || k % 2)) blade(&s.sw.stuck[i], true);
    }
    for (int i = 0; i < s.sw.nspark; i++) {                 // 一顆小星
        const int k = c - s.sw.spark[i].f;
        const double x = s.sw.spark[i].x, y = s.sw.spark[i].y;
        for (int r = 1; 0 <= k && k < 5 && r < 5 - k * 2 / 3; r++) { pxf(x + r, y, 1); pxf(x - r, y, 1); pxf(x, y + r, 1); pxf(x, y - r, 1); }
    }
}

// 瞄準：示意程式是 round(degrees(atan2(dy, dx)))，之後還要加 -3..3 的亂數再夾在 1..GD_SW_MAXA 之間，所以只要分得出 -3 以下、-2..26、27 以上。
// 用「dy 比 dx × tan(k + 0.5 度) 大」數出是第幾度，不必算 atan2（GD_SW_TAN 是 -2.5 度到 26.5 度的 tan）
static int aim(double dy, double dx)
{
    int lo = 0, hi = (int)(sizeof(GD_SW_TAN) / sizeof(GD_SW_TAN[0]));       // 有幾個門檻比 dy / dx 小：在 lo..hi 之間
    if (!(dx > 0)) lo = hi = dx == 0 && dy == 0 ? 3 : dy >= 0 ? hi : 0;     // 目標在門的正上下或後面：90 度以上（或以下）；兩個都是 0 時 atan2 給 0
    while (lo < hi) {
        const int mid = (lo + hi) / 2;
        if (dy > GD_SW_TAN[mid] * dx) lo = mid + 1;
        else hi = mid;
    }
#ifdef GAME_SELFCHECK
    const int ref = pyround(atan2(dy, dx) * (180.0 / 3.141592653589793));
    s.dropped += (ref < -3 ? -3 : ref > 27 ? 27 : ref) != lo - 3;
#endif
    return lo - 3;
}

typedef struct { uint16_t id; bool dead; int y, w, h; double x; int64_t lo, hi; } target_t;     // 這一格畫面上的一隻怪：位置、大小，以及左右邊界的 Q40

// 劍尖在（門 + 方向 × a）時有沒有碰到這隻怪：示意程式是 x + 1 <= tx <= x + w - 1 且 y + 1 <= ty <= y + h（浮點）。
// 先用 Q40 的整數比；離邊界不到百萬分之一點時才照示意程式用浮點算
#define SW_NEAR (1 << 20)
static bool touch_slow(const target_t *t, const sword_t *b, int a)
{
    const double tx = GD_SW_GATE[b->gate][0] + GD_SW_COSD[b->ang] * a, ty = GD_SW_GATE[b->gate][1] + GD_SW_SIND[b->ang] * a;
    return t->x + 1 <= tx && tx <= t->x + t->w - 1 && t->y + 1 <= ty && ty <= t->y + t->h;
}
static bool touch(const target_t *t, const sword_t *b, int a, int64_t tx, int64_t ty)
{
    const int64_t y0 = Q40(t->y + 1), y1 = Q40(t->y + t->h);
    bool hit;
    if (tx < t->lo - SW_NEAR || tx > t->hi + SW_NEAR || ty < y0 - SW_NEAR || ty > y1 + SW_NEAR) hit = false;
    else if (tx > t->lo + SW_NEAR && tx < t->hi - SW_NEAR && ty > y0 + SW_NEAR && ty < y1 - SW_NEAR) hit = true;
    else return touch_slow(t, b, a);
#ifdef GAME_SELFCHECK
    s.dropped += hit != touch_slow(t, b, a);
#endif
    return hit;
}
static bool grounded(const sword_t *b, int a, int64_t ty)   // 劍尖到地面了沒：示意程式是 ty >= G - 1（浮點）
{
    if (ty > Q40(G - 1) - SW_NEAR && ty < Q40(G - 1) + SW_NEAR) return GD_SW_GATE[b->gate][1] + GD_SW_SIND[b->ang] * a >= G - 1;
#ifdef GAME_SELFCHECK
    s.dropped += (GD_SW_GATE[b->gate][1] + GD_SW_SIND[b->ang] * a >= G - 1) != (ty >= Q40(G - 1));
#endif
    return ty >= Q40(G - 1);
}

static void volley(int c)                                   // 劍雨連射的第 c 格
{
    target_t live[MAX_MOB];
    int n = 0;
    if (c == 0) s.sw.nshot = s.sw.nstuck = s.sw.nspark = 0;
    s.sw.amp = s.sw.nfly = 0;
    march();
    for (int m = s.nmob - 1; m >= 0; m--) {                 // 這一格畫面上的怪（和畫的順序相同：從最後面到最前面）
        const mob_t *e = &s.mob[m];
        const double x = e->x + (e->hit && !e->ice ? 2 : 0);
        int ix, y;
        const int id = place(e, &ix, &y), w = GD_SPR[id][0];
        if (x < W) live[n++] = (target_t){.id = e->id, .x = x, .y = y, .w = w, .h = GD_SPR[id][1], .lo = (int64_t)((x + 1) * 0x1p40), .hi = (int64_t)((x + w - 1) * 0x1p40)};
    }
    for (unsigned p = 0; p < GD_SW_SHOTS; p++) {            // 輪到的門射出一把劍，瞄準畫面上隨機一隻怪的身體，角度壓在 GD_SW_MAXA 以內
        if (GD_SW_PLAN[p][0] != c) continue;
        const int gate = GD_SW_PLAN[p][1];
        int ang = 12;
        if (n) {
            const target_t *t = &live[mt_below(&s.rnd, (uint32_t)n)];
            ang = aim(t->y + t->h / 2.0 - GD_SW_GATE[gate][1], t->x + t->w / 2.0 - GD_SW_GATE[gate][0]);
            ang += mt_randint(&s.rnd, -3, 3);
        }
        if (s.sw.nshot < GD_SW_SHOTS) s.sw.shot[s.sw.nshot++] = (sword_t){.gate = (uint8_t)gate, .ang = (uint8_t)(ang < 1 ? 1 : ang > GD_SW_MAXA ? GD_SW_MAXA : ang), .f = (int16_t)c};
    }
    int keep = 0;
    for (int q = 0; q < s.sw.nshot; q++) {                  // 飛行中的劍往前飛，每 2 點看一次：碰到怪就讓牠倒下、冒一顆火花；到地面就插住
        sword_t b = s.sw.shot[q];
        const int out0 = c > b.f ? 6 + GD_SW_SPEED * (c - b.f - 1) : 0, out = 6 + GD_SW_SPEED * (c - b.f);
        const int gx = GD_SW_GATE[b.gate][0], gy = GD_SW_GATE[b.gate][1];
        const int64_t cq = 2 * GD_SW_COS[b.ang], sq = 2 * GD_SW_SIN[b.ang];
        int end = -1;
        for (int a = out0; a <= out && end < 0; a += 2) {
            const int64_t tx = Q40(gx) + cq * a, ty = Q40(gy) + sq * a;
            int hit = -1;
            for (int i = 0; i < n && hit < 0; i++)
                if (!live[i].dead && touch(&live[i], &b, a, tx, ty)) hit = i;
            if (hit >= 0) {
                const int m = mob_find(live[hit].id);
                live[hit].dead = true;
                if (m >= 0) hurt(m, s.mob[m].hp);
                if (s.sw.nspark < GD_SW_SHOTS) s.sw.spark[s.sw.nspark++] = (spark_t){.x = gx + GD_SW_COSD[b.ang] * a, .y = gy + GD_SW_SIND[b.ang] * a, .f = (int16_t)c};
                end = a;
            } else if (grounded(&b, a, ty)) {
                if (s.sw.nstuck < GD_SW_SHOTS) s.sw.stuck[s.sw.nstuck++] = (sword_t){.gate = b.gate, .ang = b.ang, .out = (int16_t)(a + 7), .f = (int16_t)c};
                end = a;
            }
        }
        if (end >= 0) s.sw.amp = 1;
        b.out = (int16_t)(end < 0 ? out : end);
        s.sw.fly[s.sw.nfly++] = b;
        if (end < 0 && !(gx + GD_SW_COSD[b.ang] * (out - GD_SW_L) > W)) s.sw.shot[keep++] = s.sw.shot[q];      // 沒打到東西、也還沒飛出畫面右邊的繼續飛
    }
    s.sw.nshot = keep;
    const int k = c - GD_SW_BHIT;                           // 巨劍落地時畫面上的怪全滅，聖光還蓋著時走進來的也是
    if (0 <= k && k <= 17) {
        uint16_t ids[MAX_MOB];
        int m = 0;
        for (int i = 0; i < s.nmob; i++)
            if (s.mob[i].x < (k == 0 ? W : W - 2)) ids[m++] = s.mob[i].id;
        for (int i = 0; i < m; i++) { const int e = mob_find(ids[i]); if (e >= 0) hurt(e, s.mob[e].hp); }
    }
    hits_fade();
}

// ---- 各招自己的函式（對應 idle.py 的 Thorns、Fireball、Lightning、Crescent、Greatsword）----
static void scuff(int c, double x, int n, int back)         // 主角腳邊的塵土：從 x 往後（back＝-1 往前）散開 n 點
{
    for (int k = 0; k < n; k++) {
        const int a = (c * 2 + k * 5) % 14;
        px(pyround(x - back * a), G - 1 - pyround((k * 7 % 5) * a / 14.0), 1);
    }
}

// 冰刺 → 暴風雪
static void thorns_cast(void)                               // 頭上射出一支冰錐，插到前、中、後其中一處（自己的亂數，不連續兩次落在同一處）；穿過怪沒有傷害
{
    int pick_[3], n = 0;
    for (int k = 0; k < 3; k++) if (k != s.spot) pick_[n++] = k;
    s.spot = pick_[mt_below(&s.rnd2, (uint32_t)n)];
    if (s.ncone >= MAX_CONE) { s.dropped++; memmove(&s.cone[0], &s.cone[1], (size_t)(--s.ncone) * sizeof(s.cone[0])); }
    s.cone[s.ncone++] = (cone_t){.spot = (uint8_t)s.spot};
}
static void cones_step(void)                                // 冰錐往前飛一格；尖端碰到地面的那一格長出冰刺
{
    int n = 0;
    for (int i = 0; i < s.ncone; i++) {
        cone_t q = s.cone[i];
        if (++q.age >= GD_CONE_LIFE[q.spot]) fx_add(FX_SKILL + GD_SKILL_BLIZZARD, GD_SPOT[q.spot], 0, 0);
        else s.cone[n++] = q;
    }
    s.ncone = n;
}
static void thorns_aged(const fx_t *f)                      // 竄出來的第 3 格，範圍內的怪各受 2 點傷害
{
    uint16_t ids[MAX_MOB];
    int n = 0;
    if (f->age != 3) return;
    for (int m = 0; m < s.nmob; m++)
        if (fabs(s.mob[m].x + kind_w(s.mob[m].kind) / 2.0 - f->x - 6) <= 18 && s.mob[m].x < W - 4) ids[n++] = s.mob[m].id;
    for (int m = 0; m < n; m++) hurt(mob_find(ids[m]), 2);
}
static void thorns_draw(const fx_t *f)                      // 三個落點共用一套圖
{
    if (f->age < (int)(sizeof(GD_SPINES) / sizeof(GD_SPINES[0]))) stamp(GD_SPINES[f->age], (int)f->x);
}
static int blizzard_front(int c, const uint32_t *art) { draw_fx(); layer(art[c]); layer(GD_CONE[c]); return 0; }       // 由後到前：結冰爆開的碎片、風雪、手臂帶著法杖繞圈（繞到身體後面的那幾格在 GD_ULT_BACK）

// 火球 → 隕石
static void fire_cast(void) { move_add(GD_SKILL_METEOR, GD_FIRE_X0); }
static void fire_fly(move_t *v)                             // 打傷並穿過前兩隻，飛到當下排在第三的那隻正中央才炸開；沒有第三隻的話飛到底才炸
{
    uint16_t ids[MAX_MOB];
    int n = 0;
    v->v.x += GD_FIRE_V; v->v.age++;
    for (int i = 0; i < s.nmob; i++)
        if (s.mob[i].x + 3 <= v->v.x + 10 && s.mob[i].x < W - 4 && !in_by(&s.mob[i], v)) ids[n++] = s.mob[i].id;
    for (int b = 0; b < n; b++) {
        const int i = mob_find(ids[b]);
        if (v->v.state < GD_FIRE_PASS) { by_add(&s.mob[i], v); v->v.state++; hurt(i, GD_SHOT_DMG[GD_SKILL_METEOR]); }
    }
    const mob_t *third = s.nmob > 2 ? &s.mob[2] : NULL;     // 打倒前面的之後才看：後面的會馬上補上來，所以不能數碰到幾隻
    if (v->v.age >= GD_FIRE_FLY || (third && v->v.x + 8 >= third->x + kind_w(third->kind) / 2.0)) { moves_remove(v); fx_add(FX_SKILL + GD_SKILL_METEOR, pyround(v->v.x) + 8, 0, 0); }
}
static void fire_draw(int x, int age)                       // 位置只跟飛了幾格有關，每一格事先畫好
{
    (void)x;
    if (age < (int)(sizeof(GD_FIRE) / sizeof(GD_FIRE[0]))) layer(GD_FIRE[age]);
}
static void boom_draw(const fx_t *f)                        // 一團煙，擺在哪裡都是同一套圖
{
    if (f->age < (int)(sizeof(GD_BOOM) / sizeof(GD_BOOM[0]))) stamp(GD_BOOM[f->age], (int)f->x);
}
static void boom_aged(const fx_t *f)                        // 炸開的第 2 格，範圍內的怪都受傷
{
    uint16_t ids[MAX_MOB];
    int n = 0;
    if (f->age != 2) return;
    for (int m = 0; m < s.nmob; m++)
        if (fabs(s.mob[m].x + kind_w(s.mob[m].kind) / 2.0 - f->x) <= GD_BLAST_R && s.mob[m].x < W - 4) ids[n++] = s.mob[m].id;
    for (int m = 0; m < n; m++) hurt(mob_find(ids[m]), GD_SHOT_DMG[GD_SKILL_METEOR]);
}
static int boom_over(void)                                  // 炸開的頭三格畫面左右震
{
    int a = 9;
    for (int i = 0; i < s.nfx; i++)
        if (s.fx[i].kind == FX_SKILL + GD_SKILL_METEOR && s.fx[i].age < a) a = s.fx[i].age;
    return a == 1 ? 2 : a == 2 ? -2 : a == 3 ? 1 : 0;
}
static void meteor_step(int c)                              // 砸到地面：怪物全滅，地上留下餘火
{
    if (c != GD_KILL_METEOR) return;
    wipe_out();
    s.embers = true; s.ember_life = GD_EMBER_LIFE; s.ember_s = s.s;
}
static int meteor_front(int c, const uint32_t *art)
{
    const int e = c - (GD_KILL_METEOR - 1);                 // 砸到地面後第幾格
    layer(art[c]);
    if (e >= 12) draw_embers(0, (e - 12) / 12.0 < 1 ? (e - 12) / 12.0 : 1);      // 地上的餘火：擺動跟著遊戲的時間，所以不在事先畫好的那一層裡
    if (13 <= e && e < 61) scuff(c, 24, 5, 1);              // 壓低身體頂住爆風
    return 0;
}

// 閃電 → 雷雲落雷
static void bolt_cast(void)                                 // 按一下：杖尾點到地的那一格才劈下來；按住：馬上劈
{
    s.cast = GD_LEN(GD_TAP) + 1;
    s.zap = holding(GD_SKILL_THUNDER) ? 0 : GD_TAP_AT;
}
static void bolt_tick(void)                                 // 時間到了就隨機劈 3 隻（同 Python 的 random.sample）
{
    if (s.by == GD_SKILL_THUNDER && s.cast) s.swing = (int64_t)s.t - GD_SWING_HIT - 6;        // 點地、旋轉的時候不做平常的揮擊
    if (s.zap < 0 || s.zap-- > 0) return;
    uint16_t pool[MAX_MOB], got[3];
    int n = 0;
    for (int i = 0; i < s.nmob; i++)
        if (s.mob[i].x < W - 4) pool[n++] = s.mob[i].id;    // 畫面上看得到的都算
    const int k = n < 3 ? n : 3;
    for (int i = 0; i < k; i++) {
        const int j = (int)mt_below(&s.rnd, (uint32_t)(n - i));
        got[i] = pool[j]; pool[j] = pool[n - i - 1];
    }
    for (int i = 0; i < k; i++) {
        const int m = mob_find(got[i]);
        fx_add(FX_SKILL + GD_SKILL_THUNDER, s.mob[m].x + kind_w(s.mob[m].kind) / 2.0, 0, mt_randint(&s.rnd, 0, 99));
        hurt(m, 2);
    }
}
static void bolt_draw(const fx_t *f)                        // 一道折線：每個種子的折線位移事先算好（GD_ZIG）
{
    const double fx = f->x;
    const int age = f->age;
    if (age >= 11 || age == 4) return;                      // 亮 3 格、暗 1 格、再留 6 格細的殘影
    const int8_t *z = GD_ZIG[f->n % 100];
    const fbase_t foot = fbase(fx);
    double bx = fx + *z++;
    for (int y0 = -2; y0 < G; y0 += 6) {
        const double nx = y0 + 6 >= G ? fx : fx + *z++, dd = nx - bx;
        const int d = (int)dd;
        const double *sixth = d == dd && d >= -12 && d <= 12 ? GD_SIXTH + (d + 12) * 6 : NULL;      // 兩端相差整數點（幾乎都是）就查表
        for (int k = y0 < 0 ? -y0 : 0; k < 6 && y0 + k < G; k++) fbox(bx + (sixth ? sixth[k] : dd * k / 6), y0 + k, age < 4 ? 3 : 1, 1);
        bx = nx;
    }
    for (int k = -9; k < 10; k += 3) px(FAT(&foot, k, fx + k), G - 1 - (k < 0 ? -k : k) % 4, 1);
}
static int bolt_over(void)                                  // 按住：法杖在身前旋轉，轉到哪裡看按住了多久；按一下：杖尾點地濺起的塵
{
    if (s.by != GD_SKILL_THUNDER) return 0;
    if (holding(GD_SKILL_THUNDER)) { layer(GD_WHIRL[(s.t - s.hold[hold_find(GD_SKILL_THUNDER)].at - GD_DOUBLE) % GD_LEN(GD_WHIRL)]); return 0; }
    const int64_t k = (int64_t)s.t - s.fired - GD_TAP_AT;
    if (s.cast && k >= 0 && k < GD_LEN(GD_TAP_DUST)) layer(GD_TAP_DUST[k]);
    return 0;
}
static int thunder_front(int c, const uint32_t *art)        // 怪倒下的效果在烏雲與閃電前面
{
    const int k = c - GD_FINAL_AT;
    layer(art[c]); draw_fx();
    for (int d = -1; d <= 1 && 0 <= k && k < 8; d += 2)     // 最後一道劈下的同時杖尾敲地，濺起塵土
        for (int q = 0; q < 5; q++) px(pyround(38 + d * (3 + k * 1.6 + q * 2)), G - 1 - (q * 3 + k) % (6 - k / 2), 1);
    return 0;
}

// 月牙波 → 光束
static void moon_cast(void)                                 // 下劈與上撈輪流；停一陣子再放就從下劈開始。揮到底的那一格才離手，所以格數從負的算起
{
    s.side = (int64_t)s.t - s.last_moon < 24 ? 1 - s.side : 0; s.last_moon = s.t;
    const int n = s.nmove;
    move_add(GD_SKILL_BEAM, GD_MOON_X0);
    if (s.nmove > n) { s.move[n].v.age = -GD_MOON_WAIT; s.move[n].v.side = (uint8_t)s.side; }
}
static void moon_fly(move_t *v)                             // 往前飛，碰到的怪各扣一次血（同一個不重複扣），打傷 GD_MOON_PASS 隻就散掉
{
    uint16_t ids[MAX_MOB];
    int n = 0;
    if (++v->v.age < 0) return;
    v->v.x += GD_MOON_V;
    for (int i = 0; i < s.nmob && n < GD_MOON_PASS - v->v.state; i++)
        if (s.mob[i].x + 4 <= v->v.x + 9 && s.mob[i].x < W - 4 && !in_by(&s.mob[i], v)) ids[n++] = s.mob[i].id;
    for (int b = 0; b < n; b++) { const int i = mob_find(ids[b]); by_add(&s.mob[i], v); v->v.state++; hurt(i, GD_SHOT_DMG[GD_SKILL_BEAM]); }
    const bool gone = v->v.state >= GD_MOON_PASS;
    if (gone) { const int at = s.nfx; fx_add(FX_SKILL + GD_SKILL_BEAM, pyround(v->v.x), 0, 0); if (s.nfx > at) s.fx[at].age = 255; }             // 這一格稍後會加 1，變成第 0 格
    if (gone || v->v.x > W + 14) moves_remove(v);
}
static void moon_draw(int x, int age) { if (age >= 0) stamp(GD_MOON, x); }
static void moon_fade(const fx_t *f) { if (f->age < GD_LEN(GD_MOON_FADE)) stamp(GD_MOON_FADE[f->age], (int)f->x); }          // 散掉：整片碎開、繼續往前衝
static int slash_pose(void)                                 // 月牙波的姿勢，-1＝不是。下劈有兩種收尾：按住或剛按下不久＝沉下去準備撈，已經放開＝收回走路的姿勢
{
    const int64_t k = (int64_t)s.t - s.fired;
    if (s.by != GD_SKILL_BEAM || !s.cast || k >= 12) return -1;
    return (s.side ? 12 : hold_find(GD_SKILL_BEAM) >= 0 ? 0 : 24) + (int)k;                    // 還在清單裡＝還沒放開（不論按了多久）
}
static int moon_over(void)                                  // 揮出月牙波的白痕
{
    const int64_t k = (int64_t)s.t - s.fired;
    if (s.pose >= GD_POSE_SLASH0 && s.pose <= GD_POSE_SLASH35 && k >= 1 && k <= GD_LEN(GD_SLASH_TRAIL[0])) layer(GD_SLASH_TRAIL[s.side][k - 1]);
    return 0;
}
static void beam_step(int c)
{
    if (c == 0) {                                           // 記下被光束吞沒的怪，光束裡要留下牠們的輪廓
        s.nghost = 0;
        for (int m = s.nmob - 1; m >= 0; m--) {             // 用當下那一格的圖與高度（順序同畫怪：從最後面到最前面）
            int x, y;
            const int id = place(&s.mob[m], &x, &y);
            if (s.mob[m].x + (s.mob[m].hit && !s.mob[m].ice ? 2 : 0) < W) s.ghost[s.nghost++] = (ghost_t){.x = (int16_t)x, .y = (int16_t)y, .spr = (uint8_t)id};
        }
    }
    if (c == GD_KILL_BEAM) wipe_out();
}
static int beam_front(int c, const uint32_t *art)           // 法杖往前略朝下，光束下半超出地面與畫面沒關係
{
    layer(art[c]); ghosts(c);
    if (3 <= c && c < GD_EFFECT[GD_SKILL_BEAM] - 6) scuff(c, 34 - GD_BEAM_PUSH[c], 9, -1);     // 被後座力往後推，腳邊揚起塵土
    return 0;
}

// 大劍劈砍 → 劍雨連射
static void chop_cast(void)                                 // 法杖化成大劍，在手中長大後劈下去；上一下還沒劈到底就不重來
{
    if (s.chop < 0 || s.chop > GD_CHOP_HIT) s.chop = 0;
    s.cast = 0;
}
static void chop_tick(void)                                 // 劈到底的那一格：畫面上的怪各受傷害
{
    uint16_t ids[MAX_MOB];
    int n = 0;
    if (s.chop >= 0) s.swing = (int64_t)s.t - GD_SWING_HIT - 6;               // 揮大劍時不做平常的揮擊
    if (s.chop != GD_CHOP_HIT) return;
    for (int m = 0; m < s.nmob; m++)
        if (s.mob[m].x < W - 4) ids[n++] = s.mob[m].id;
    for (int m = 0; m < n; m++) hurt(mob_find(ids[m]), GD_CHOP_DMG);
}
static int chop_over(void)                                  // 大劍畫在最上面（每一格事先畫好）；劈到底的那幾格畫面左右震一下
{
    if (s.chop < 0) return 0;
    const int amp = GD_CHOP_AMP[s.chop];
    layer(GD_CHOP[s.chop]);
    return s.chop % 2 ? amp : -amp;
}
static void chop_done(void)                                 // 按住時停 4 格就直接再舉起來劈，不收
{
    const int k = s.chop;
    if (k < 0) return;
    if (k == GD_CHOP_OFF - 2 && holding(GD_SKILL_SWORDS)) s.chop = GD_CHOP_LIFE;
    else if (k == GD_CHOP_END - 1) s.chop = GD_CHOP_RISE;
    else s.chop = k + 1 != GD_CHOP_LIFE && k + 1 < GD_CHOP_END ? k + 1 : -1;
}
static int swords_front(int c, const uint32_t *art) { draw_fx(); layer(art[c]); return s.sw.amp; }     // art＝巨劍射出前在身前旋轉的法杖；有劍落地或打中怪的那一格也震一下

// 地面打開 → 黑洞
static fx_t *pit(void)                                      // 開著的缺口（同時最多一個）：x、y＝左右兩端、n＝還開著時又按了一次
{
    for (int i = 0; i < s.nfx; i++)
        if (s.fx[i].kind == FX_SKILL + GD_SKILL_HOLE && s.fx[i].age < GD_PIT_LIFE) return &s.fx[i];
    return NULL;
}
static void fall_add(fall_t f)
{
    if (s.nfall >= MAX_FALL) { s.dropped++; memmove(&s.fall[0], &s.fall[1], (size_t)(--s.nfall) * sizeof(s.fall[0])); }
    s.fall[s.nfall++] = f;
}
static void pit_open(int age)                               // 最前面三隻腳下的地面打開。age＝這一格畫的時候算裂開第幾格
{
    int n = 0, had = 0;
    fall_t got[3];
    for (int i = 0; i < s.nmob && i < 3; i++) n += s.mob[i].x < W - 12;           // 怪由左到右排，超出範圍的一定在後面
    if (!n) return;
    const mob_t *q = &s.mob[n - 1];
    const int x0 = (int)s.mob[0].x + 1, x1 = (int)q->x + GD_KIND_ROOM[q->kind] + 2;
    double left[3];
    for (int m = n - 1; m >= 0; m--) {                      // 掉下去的順序由左到右；同一欄時後面的先（同示意程式排序前的順序）
        const mob_t *e = &s.mob[m];
        const double x = e->x + (e->hit && !e->ice ? 2 : 0);
        int ix, y, at = had++;
        const int id = place(e, &ix, &y);
        for (; at > 0 && left[at - 1] > x; at--) { got[at] = got[at - 1]; left[at] = left[at - 1]; }
        left[at] = x; got[at] = (fall_t){.spr = (uint8_t)id, .x = x + GD_SPR[id][0] / 2.0, .y = y + GD_SPR[id][1] / 2.0};
    }
    s.nfall = 0;
    for (int k = 0; k < n; k++) {
        got[k].n = k; got[k].c0 = (int64_t)s.t - age; got[k].t0 = got[k].c0 + GD_PIT_CRACK + GD_PIT_HANG + GD_PIT_STEP * k;
        fall_add(got[k]);
    }
    while (n--) { mob_remove(0); s.kills++; }
    fx_add(FX_SKILL + GD_SKILL_HOLE, x0, x1, 0);
}
static void pit_cast(void)
{
    fx_t *f = pit();
    if (f) f->n = 1; else pit_open(1);                      // 還開著時又按：合起來之後馬上再開一次
}
static void pit_aged(const fx_t *f)
{
    if (f->age != GD_PIT_LIFE - 1 || !f->n) return;
    s.fx[f - s.fx].age = 255;                               // 這一個到此為止（馬上被 fx_fade 收掉）
    pit_open(0);
}
static void pit_tick(void)
{
    const bool hold = holding(GD_SKILL_HOLE);
    fx_t *f = pit();
    if (hold && s.cast < 2) s.cast = 2;
    if (hold && !f) pit_open(1);
    if (f && f->age >= GD_PIT_CRACK + GD_PIT_HANG + GD_PIT_STEP * 2 && f->age <= GD_PIT_CLOSE) {        // 按住時缺口不合，後面的怪一隻一隻踏出來
        if (hold && f->n <= 0 && s.nmob && s.mob[0].x <= f->y + 6) {
            static const int8_t side[3] = {8, -8, 0};
            const mob_t *e = &s.mob[0];
            const double x = e->x + (e->hit && !e->ice ? 2 : 0);
            const int n = s.nfall ? s.fall[s.nfall - 1].n + 1 : 0;
            int ix, y;
            const int id = place(e, &ix, &y);
            mob_remove(0); s.kills++; f->n = GD_PIT_EVERY; s.fired = s.t;
            fall_add((fall_t){.spr = (uint8_t)id, .step = true, .from = x + GD_SPR[id][0] / 2.0, .x = (f->x + f->y) / 2 + side[n % 3], .y = y + GD_SPR[id][1] / 2.0, .n = n,
                              .c0 = s.t, .t0 = (int64_t)s.t + GD_PIT_HOP + GD_PIT_WAIT});
        }
        if (hold) f->n--;
        bool falling = false;
        for (int i = 0; i < s.nfall; i++) falling |= (int64_t)s.t - s.fall[i].t0 < GD_PIT_FALL;
        if (hold || falling) {
            if (f->age > GD_PIT_CLOSE - 1) f->age = GD_PIT_CLOSE - 1;
            if (!hold) f->n = 0;
        }
    }
    int n = 0;
    for (int i = 0; i < s.nfall; i++)
        if ((int64_t)s.t - s.fall[i].t0 < GD_PIT_FALL + 8) s.fall[n++] = s.fall[i];
    s.nfall = n;
    f = pit();
    if (!f || f->age >= GD_PIT_CLOSE) return;
    double lim = f->y;                                      // 後面的怪停在缺口的右邊
    for (int i = 0; i < s.nmob; i++) {
        if (s.mob[i].x < lim) s.mob[i].x = lim;
        lim = s.mob[i].x + GD_KIND_ROOM[s.mob[i].kind];
    }
}
static int pit_over(void)                                   // 缺口與掉下去的怪：先懸在半空亂抖，再一隻接一隻彈起來、歪著拉長掉下去；每隻各自記得什麼時候起掉
{
    const fx_t *f = pit();
    if (!f) return 0;
    const int c = f->age;
    const double mid = (f->x + f->y) / 2, half = (f->y - f->x) / 2;
    const double shut = 1 - (c - GD_PIT_CLOSE + 1) / 4.0, open = (c + 1) / (double)GD_PIT_CRACK, o = c < GD_PIT_CLOSE ? (open < 1 ? open : 1) : shut > 0 ? shut : 0;
    const int a = pyround(mid - half * o), b = pyround(mid + half * o);
    box(a, G - 1, b - a + 1, H - G + 1, 0);
    if (o > 0) { px(a, G + 1, 1); px(b, G + 1, 1); px(a, G, 1); px(b, G, 1); }                 // 兩邊各往下折 1 點，看得出是斷口
    int order[MAX_FALL];                                    // 後掉的先畫
    for (int i = 0; i < s.nfall; i++) {
        int at = i;
        for (; at > 0 && s.fall[order[at - 1]].n < s.fall[i].n; at--) order[at] = order[at - 1];
        order[at] = i;
    }
    for (int i = 0; i < s.nfall; i++) {
        const fall_t *e = &s.fall[order[i]];
        const int t = (int)((int64_t)s.t - e->t0), n = e->n, h = GD_SPR[e->spr][1];
        const bool right = n % 3 != 1;                      // 歪向哪一邊
        if (t < 0) {
            int k = (int)((int64_t)s.t - e->c0) - (e->step ? 0 : GD_PIT_CRACK);
            const int way = (int)((s.t / 2 + (uint32_t)n) % 2);
            if (e->step && k < GD_PIT_HOP) {                // 從邊上踏出來：往前跳一小步
                const double u = k / (double)GD_PIT_HOP;
                warp(GD_WARP_HANG[e->spr][0], e->from + (e->x - e->from) * u, e->y - GD_PIT_LEAP[k], true, H, ANYWHERE);
                continue;
            }
            if (e->step) k -= GD_PIT_HOP;
            warp(GD_WARP_HANG[e->spr][k < 2 ? 0 : right == (way == 1) ? 1 : 2], e->x + (k < 0 ? 0 : (int)((s.t + (uint32_t)n) / 2 % 2) * 2 - 1), e->y - (k < 0 ? 0 : GD_PIT_UP[k]), true, k < 0 ? G : H, ANYWHERE);
            continue;
        }
        const double dy = .34 * t * t - 2.3 * t, cy = e->y - 1 + dy;                           // 輪到自己時先往上彈約 4 點，再越掉越快
        if (cy - h / 2.0 > H + 1) continue;
        const int step = t < 2 ? 0 : t < 9 ? t - 2 : 7;
        const double u = step / 7.0, cx = e->x + (mid - e->x) * .35 * u;                       // 往缺口中間靠一點，不會卡在邊上
        warp(GD_WARP_FALL[e->spr][step + (right ? 0 : 8)], cx, cy, true, H, a, b);
        for (int k = -5; k <= 5 && t > 5; k += 5) {         // 往下掉的速度線
            const double top = cy - h / 2.0 - 3 - n % 3;
            for (int q = 0; q < t / 2; q++)
                if (top - q < G - 1 && ((uint32_t)q + s.t) % 4) px(pyround(cx + k), pyround(top) - q, 1);
        }
    }
    for (int i = 0; i < s.nfall; i++) {                     // 每隻掉到底，缺口冒一小團塵
        const int t = (int)((int64_t)s.t - s.fall[i].t0) - 11, n = s.fall[i].n % 3;
        for (int k = -3; k <= 3 && 0 <= t && t < 7; k++)
            if ((k + t) & 1) px(pyround(mid + (n - 1) * 9 + k * (1 + t * .5)), G - 2 - pyround(t * (1.3 - (k < 0 ? -k : k) * .25)), 1);
    }
    return 0;
}

static void hole_take(int i, int at)                        // 吸走第 i 隻，第 at 格開始飛
{
    const mob_t *e = &s.mob[i];
    if (s.ngone < MAX_GONE) {
        const double x = e->x + kind_w(e->kind) / 2.0, y = G - GD_KIND_LIFT[e->kind] - kind_h(e->kind) / 2.0;
        s.gone[s.ngone++] = (gone_t){.kind = e->kind, .at = (int16_t)at, .turn = atan2(y - GD_HOLE_CY, x - GD_HOLE_CX), .dist = hypot(x - GD_HOLE_CX, y - GD_HOLE_CY)};
    } else s.dropped++;
    s.kills += e->x < W;
    mob_remove(i);
}
static void hole_step(int c)
{
    int n = 0;
    if (c == 0) s.ngone = 0;
    for (int i = 0; i < s.ngone; i++)                       // 已經被吞掉的不必留著
        if (c - s.gone[i].at < GD_HOLE_FLY) s.gone[n++] = s.gone[i];
    s.ngone = n;
    for (int i = 0; c < GD_HOLE_GULP && i < (c > 30 ? 2 : 1); i++) march();                  // 後面的怪也被吸力拖著，補得更快
    if (GD_HOLE_GRAB[c] && s.nmob && s.mob[0].x < GD_FRONT + 24) hole_take(0, c);
    if (c == GD_HOLE_GULP)                                  // 最後一口：由前到後連成一串
        for (int k = 0; s.nmob; k++) {
            if (s.mob[0].x < W) hole_take(0, c + k / 2); else mob_remove(0);
        }
    hits_fade();
}
static void hole_path(const gone_t *e, double u, double *x, double *y)        // 被吸到第 u 成時的位置：越來越快，繞著黑洞往裡轉
{
    const double v = u * u * .6 + u * .4, a = e->turn + 3.0 * v * v, r = e->dist * (1 - v);
    *x = GD_HOLE_CX + cos(a) * r; *y = GD_HOLE_CY + sin(a) * r;
}
static void hole_back(int c)                                // 由後到前：星星與沙塵 → 快被吞掉的怪 → 黑洞 → 站著的怪（一直抖） → 拖尾 → 飛起來的怪
{
    layer(GD_HOLE_STARS[0]); layer(GD_HOLE_DUST[c]);
    for (int pass = 0; pass < 2; pass++) {
        if (pass) {
            layer(GD_HOLE_DISK[c]); draw_mobs(c > 6);
            for (int i = 0; i < s.ngone; i++) {
                const int k = c - s.gone[i].at;
                for (int q = 1; 0 < k && k < GD_HOLE_FLY && q < 7; q++) {
                    const double u = k / (double)GD_HOLE_FLY - q * .045;
                    double x, y;
                    hole_path(&s.gone[i], u > 0 ? u : 0, &x, &y);
                    for (int d = q < 4 ? -3 : 0; d <= (q < 4 ? 3 : 0); d += 3)
                        if ((c + q + d) % 3 && y + d < G) px(pyround(x), pyround(y) + d, 1);
                }
            }
        }
        for (int i = 0; i < s.ngone; i++) {
            const int k = c > s.gone[i].at ? c - s.gone[i].at : 0;
            double x, y;
            if (k >= GD_HOLE_FLY || GD_HOLE_SMALL[k] != !pass) continue;
            hole_path(&s.gone[i], k / (double)GD_HOLE_FLY, &x, &y);
            warp(GD_WARP_SUCK[s.gone[i].kind][k], x, y, pass, G, ANYWHERE);
        }
    }
}

// 光弓 → 壓路機
static void bow_cast(void)                                  // 上一箭還沒射出去就不重來
{
    s.cast = 0;
    if (s.bow < 0 || s.bow > GD_BOW_SHOOT + 3) { s.bow = 0; s.again = false; }
}
static void bow_tick(void)
{
    if (s.arrow >= 0) s.arrow = s.arrow < GD_ARROWS - 1 ? s.arrow + 1 : -1;   // 飛出去的箭和弓分開算
    if (s.bow == GD_BOW_SHOOT) s.arrow = 0;
    if (s.bow >= 0 && s.bow < GD_BOW_REST) s.swing = (int64_t)s.t - GD_SWING_HIT - 6;         // 拉弓時不揮擊
    if (s.arrow < 0 || s.arrow >= (int)sizeof(GD_BOW_REACH)) return;
    uint16_t ids[MAX_MOB];                                  // 光箭飛到哪裡，碰到的怪就變白消失
    int n = 0;
    for (int m = 0; m < s.nmob; m++)
        if (s.mob[m].x < GD_BOW_REACH[s.arrow]) ids[n++] = s.mob[m].id;
    for (int m = 0; m < n; m++) { const int i = mob_find(ids[m]); if (i >= 0) hurt_as(i, 3, FX_WHITE); }
}
static int bow_over(void)                                   // 由後到前：法杖化成的光點（接著上一箭時不畫）、手臂與弓、飛出去的箭
{
    const int c = s.bow;
    if (c < 0) return 0;
    if (!(s.again && c < 10)) layer(GD_BOW_GLINT[c]);
    layer(GD_BOW[c]);
    if (s.arrow >= 0) {
        const int hand = GD_BOW_HAND[GD_BOW_POSE[c]];
        stamp(GD_ARROW[hand % 2 * GD_ARROWS + s.arrow][c * 3 % GD_ARROW_MOD[s.arrow]], hand);
    }
    return GD_BOW_DX[c];
}
static void bow_done(void)
{
    if (s.bow == GD_BOW_SHOOT + 2 && holding(GD_SKILL_ROLLER)) { s.bow = 7; s.again = true; }                   // 按住時弓不收，直接再拉弦
    else if (s.bow >= 0 && ++s.bow >= GD_BOW_LIFE) s.bow = -1;
}

static void roll_step(int c)
{
    const int x0 = GD_ROLL[c][0], left = GD_ROLL[c][1];
    int n = 0;
    if (c == 0) s.nflat = 0;
    if (GD_ROLL_FILL[c]) march();                           // 車開出去之後，怪補進來
    if (x0 != 999) {
        const int nose = x0 + (left ? GD_ROLL_CAR - 1 - GD_ROLL_NOSE : GD_ROLL_NOSE);        // 前輪壓到地面的位置
        for (int i = 0; i < s.nmob;) {
            const double lo = s.mob[i].x, hi = lo + kind_w(s.mob[i].kind);
            if (!(lo < W - 2 && (left ? hi >= nose - 20 && lo < nose + 32 : lo <= nose + 20 && hi > nose - 32))) { i++; continue; }
            if (s.nflat < MAX_FLAT) s.flat[s.nflat++] = (flat_t){.kind = s.mob[i].kind, .at = (int16_t)c, .x = lo + kind_w(s.mob[i].kind) / 2.0}; else s.dropped++;
            s.kills++; mob_remove(i);
        }
    }
    for (int i = 0; i < s.nflat; i++)
        if (c - s.flat[i].at < GD_ROLL_STAY) s.flat[n++] = s.flat[i];
    s.nflat = n;
    if (c == GD_EFFECT[GD_SKILL_ROLLER] - 1)
        for (int i = s.nmob - 1; i >= 0; i--)
            if (!(s.mob[i].x >= W)) mob_remove(i);
    hits_fade();
}
static void car_part(uint32_t off, int x0, bool left)       // 壓路機的一個零件：座標是離車尾幾點 + GD_ROLL_OFF、螢幕的列；left＝車頭朝左（左右翻面）
{
    const uint8_t *p = GD_BLOB + off;
    const int w = p[2], h = p[3], stride = (w + 7) >> 3;
    const int val = p[4] & 1 ? h * stride : 0;              // 有暗點的話亮暗接在後面，沒有就全部是亮的
    unlz(p + 7, p[5] | p[6] << 8, s_raw, (unsigned)(stride * h + val));
    for (int j = 0; j < h; j++)
        for (int b = 0; b < stride; b++)
            for (unsigned mb = s_raw[j * stride + b], vb = s_raw[val + j * stride + b], i = 0; mb; mb >>= 1, vb >>= 1, i++)
                if (mb & 1) { const int x = p[0] + b * 8 + (int)i - GD_ROLL_OFF; px(x0 + (left ? GD_ROLL_CAR - 1 - x : x), p[1] + j, vb & 1); }
}
static void roll_back(int c)                                // 由後到前：壓扁的怪 → 壓路機 → 主角外圍讓開 2 點
{
    for (int i = 0; i < s.nflat; i++) {                     // 幾格內壓到剩 3 點高、稍微變寬；最後幾格閃爍消失
        const flat_t *e = &s.flat[i];
        const int a = c - e->at, q = a < GD_FLAT_SQ - 1 ? a : GD_FLAT_SQ - 1;
        if (a > GD_ROLL_STAY - 6 && a % 2) continue;
        if (q == GD_FLAT_SQ - 1) { const int lo = (int)(e->x - GD_FLAT_HALF[e->kind]) - 1; box(lo, G - 5, (int)(e->x + GD_FLAT_HALF[e->kind]) + 2 - lo, 5, 0); }      // 每一片外圍留暗邊
        warp(GD_WARP_FLAT[e->kind][q], e->x, GD_FLAT_Y[e->kind][q], false, G, ANYWHERE);
    }
    const int x0 = GD_ROLL[c][0], left = GD_ROLL[c][1], d = left ? 1 : -1;
    if (x0 == 999) return;
    car_part(GD_CAR_BODY[c / 2 % 2], x0, left); car_part(GD_CAR_FRONT[GD_ROLL[c][2]], x0, left); car_part(GD_CAR_REAR[GD_ROLL[c][3]], x0, left);
    const int nose = x0 + (left ? GD_ROLL_CAR - 1 - GD_ROLL_NOSE : GD_ROLL_NOSE), tail = x0 + (left ? GD_ROLL_CAR - 1 - GD_ROLL_REAR : GD_ROLL_REAR);
    for (int k = 0; k < 10; k++) px(nose - d * (14 + (c * 3 + k * 5) % 13), G - 1 - (k * 7 + c * 2) % 9, 1);      // 前輪前面濺起的碎石
    for (int k = 0; k < 14; k++) { const int a = (c * 2 + k * 5) % 26; px(tail + d * (18 + a), G - 1 - pyround((k * 5 % 11) * a / 26.0 + k % 3), 1); }      // 後輪後面揚起的塵土
    if (x0 < 70) clear_runs(GD_HERO_NEAR[ult_pose(c)][s.t / GD_STEP_LEN % GD_STEPS]);
}

// 招式表：順序用 game_data.h 的 GD_SKILL_*（＝示意程式 MOVES 的順序＝按鍵由左到右）
static const skill_t SKILL[GD_SKILLS] = {
    [GD_SKILL_BLIZZARD] = {.cast = thorns_cast, .fx_draw = thorns_draw, .fx_aged = thorns_aged, .ult_step = storm, .ult_front = blizzard_front},
    [GD_SKILL_METEOR]   = {.cast = fire_cast, .shot_fly = fire_fly, .shot_draw = fire_draw, .fx_draw = boom_draw, .fx_aged = boom_aged, .over = boom_over, .ult_step = meteor_step, .ult_front = meteor_front},
    [GD_SKILL_THUNDER]  = {.cast = bolt_cast, .tick = bolt_tick, .fx_draw = bolt_draw, .over = bolt_over, .ult_step = strike, .ult_front = thunder_front},
    [GD_SKILL_BEAM]     = {.cast = moon_cast, .shot_fly = moon_fly, .shot_draw = moon_draw, .fx_draw = moon_fade, .over = moon_over, .ult_step = beam_step, .ult_front = beam_front},
    [GD_SKILL_SWORDS]   = {.cast = chop_cast, .tick = chop_tick, .over = chop_over, .done = chop_done, .ult_step = volley, .ult_back = swords_draw, .ult_front = swords_front},
    [GD_SKILL_HOLE]     = {.cast = pit_cast, .fx_aged = pit_aged, .tick = pit_tick, .over = pit_over, .ult_step = hole_step, .ult_back = hole_back},
    [GD_SKILL_ROLLER]   = {.cast = bow_cast, .tick = bow_tick, .over = bow_over, .done = bow_done, .ult_step = roll_step, .ult_back = roll_back},
};

// 大招的一格。流程每種大招都一樣：變暗 → 特寫 → 集氣 → 效果 → 淡出；效果那一段由後到前固定是
// 地面線 → 怪物 → 主角後面的特效 → 主角 → 主角前面的特效 → 閃光 → 最上層 → 畫面震動，每一層的內容查 game_data.h 的 GD_ULT_* 與招式表
static void draw_ult(void)
{
    const int u = s.ult, kind = s.kind, t4 = GD_T3 + GD_EFFECT[kind];
    int amp = 0, flash = -1;                                // flash＝這一格的閃光從哪裡放出來（GD_BURST 的第幾個），-1＝沒有
    if (u < GD_T1 || u >= t4) draw(u >= t4);
    else memset(s_fbw, 0, sizeof(s_fbw));
    if (u >= GD_T2 && u < t4) box(0, G, W, 1, 1);           // 集氣與效果期間是黑底，只留一條地面線
    if (u < GD_T1) {                                        // 觸發的那幾格杖頭閃一下，再變暗
        const int dark = (int)tick_of((uint32_t)u);
        for (int y = 0; dark && y < H; y++)
            for (int x = 0; x < W; x++)
                if ((x + y * 2) % 4 < dark) s_fb[y][x] = 0;
        if (u >= GD_FLASH) layer(GD_LINES[u - GD_FLASH]);                      // 往中心集中的速度線
        else flash = GD_BURST_REST;
    } else if (u < GD_T2) {                                 // 臉部特寫的橫幅，上下留黑
        band(u - GD_T1, kind);
    } else if (u < GD_T3) {                                 // 集氣：怪物後段開始發抖；光點在主角後面、光球在前面
        const int c = u - GD_T2, set = GD_ULT_CHARGE[kind];
        draw_mobs(c > 6);
        layer(GD_CHARGE_BACK[set][c]);
        hero(GD_ULT_CHARGE_POSE[kind] + c / 3 % 2);
        layer(GD_CHARGE_FRONT[set][c]);
    } else if (u < t4) {                                    // 效果
        const int c = u - GD_T3, info = GD_ULT_INFO[kind][c], pose = ult_pose(c);
        const skill_t *k = &SKILL[kind];
        amp = info & 3;
        if (info & 0x0c) draw_mobs(info & 0x08);            // 怪物：不畫、照常畫、每隻左右亂抖
        if (GD_ULT_BACK[kind]) layer(GD_ULT_BACK[kind][c]);
        if (k->ult_back) k->ult_back(c);
        hero(pose);
        if (k->ult_front) {
            const int more = k->ult_front(c, GD_ULT_FRONT[kind]);
            if (more > amp) amp = more;
        } else if (GD_ULT_FRONT[kind]) layer(GD_ULT_FRONT[kind][c]);
        if (info & 0x80) flash = GD_ULT_BURST[kind] + pose - (GD_ULT_POSE[kind][c] & 0x7fff);  // 姿勢會換的那一格，閃光跟著杖頭（第二種姿勢是下一個）
    } else {
        const int dark = 3 - (int)tick_of((uint32_t)(u - t4));
        for (int y = 0; dark > 0 && y < H; y++)
            for (int x = GD_FRONT; x < W; x++)             // 淡出的網點只蓋怪物那一邊，不蓋到主角
                if ((x + y * 2) % 4 < dark) s_fb[y][x] = 0;
    }
    if (flash >= 0) layer(GD_BURST[flash]);
    if (u >= GD_T3 && u < t4 && GD_ULT_TOP[kind]) layer(GD_ULT_TOP[kind][u - GD_T3]);       // 最上層（劍雨的聖光）：最後畫，蓋住全部
    if (amp) {                                              // 畫面震動（位移是亂數）
        const int lim = (amp < 2 ? amp : 2) - (amp < 2), dx = mt_randint(&s.rnd, -amp, amp), dy = mt_randint(&s.rnd, -lim, lim);
        shake(dx, dy);
    }
}

// ---- 計時器（camp.py 的 class Camp 與 idle.py 的 timer）----
// 流程：衝擊波 → 牌子與篝火落下、坐下 → 設定 → 倒數 ⇄ 暫停 → 時間到 → 收場 → 回去打怪。
// 倒數、長按、連續觸發、自動收場都看 now（秒，開機後的實際時間），不看格數：切到別的頁就不會要畫面，格數會停。動畫才看格數。
// 固定的圖（牌子、篝火、坐著的主角、泡泡、Z、探頭的怪、落下與收場的每一格）都事先畫好；這裡算狀態、火勢、數字，畫被吹走的東西與天色的過渡
static void camp_go(int state)
{
    s.camp.sat = s.camp.state == CAMP_SET || s.camp.state == CAMP_RUN || s.camp.state == CAMP_PAUSE;      // 收場時是不是還坐著
    s.camp.state = state; s.camp.c = -1; s.camp.bump = -99;
    if (state != CAMP_BUILD && state != CAMP_SET) memset(s.camp.held, 0, sizeof(s.camp.held));      // 開場的兩段之間按著的主鍵要留著
}

static void camp_add(int d, double now)                     // 加減 1 分鐘。設定時改的是分鐘；倒數與暫停時改剩餘時間，剩不到 1 分鐘就不能再減
{
    if (s.camp.state == CAMP_SET) {
        const int v = s.camp.mins + d;
        s.camp.mins = v < 1 ? 1 : v > GD_CAMP_MOST ? GD_CAMP_MOST : v;
    } else {
        const double left = s.camp.state == CAMP_RUN ? s.camp.end - now : s.camp.left, to = left + d * 60;
        if (0 < to && to <= GD_CAMP_MOST * 60 + 59) {
            if (s.camp.state == CAMP_RUN) s.camp.end += d * 60; else s.camp.left = to;
            if (to > s.camp.total) s.camp.total = to;
        }
    }
    s.camp.bump = s.camp.c;
}

static void camp_press(double now)                          // 主鍵短按：開始、暫停、繼續
{
    if (s.camp.state == CAMP_SET) {
        s.camp.total = s.camp.left = s.camp.mins * 60.0; s.camp.end = now + s.camp.left; s.camp.slept = 0;
        camp_go(CAMP_RUN);
    } else if (s.camp.state == CAMP_RUN) {
        const double left = s.camp.end - now;
        s.camp.left = left > 0 ? left : 0;
        camp_go(CAMP_PAUSE);
    } else if (s.camp.state == CAMP_PAUSE) { s.camp.end = now + s.camp.left; camp_go(CAMP_RUN); }
}

static void camp_key(int k, bool down, double now)
{
    if (s.camp.state == CAMP_OFF) { if (down) s.camp.want = true; return; }             // 打怪時按任何一顆都進計時器（放大招時等大招放完）
    if (!down) {
        const bool held = s.camp.held[k];
        s.camp.held[k] = false;
        if (held && k == CAMP_MAIN) camp_press(now);        // 主鍵放開時才動作，因為長按是停止
        return;
    }
    if (s.camp.state == CAMP_RING) { camp_go(CAMP_OUT); return; }
    if ((s.camp.state == CAMP_WAVE || s.camp.state == CAMP_BUILD) && k == CAMP_MAIN) { s.camp.held[k] = true; s.camp.due[k] = now + GD_CAMP_LONG; }      // 開場時就按住主鍵：先記著，一直按到設定時間就算長按
    if (s.camp.state != CAMP_SET && s.camp.state != CAMP_RUN && s.camp.state != CAMP_PAUSE) return;
    s.camp.held[k] = true; s.camp.due[k] = now + (k == CAMP_MAIN ? GD_CAMP_LONG : GD_CAMP_HOLD);
    if (k != CAMP_MAIN) camp_add(k == CAMP_UP ? 1 : -1, now);
}

static void camp_hold(double now)                           // 按住的鍵：主鍵滿 1 秒就停止；增減鍵連續觸發
{
    const bool sitting = s.camp.state == CAMP_SET || s.camp.state == CAMP_RUN || s.camp.state == CAMP_PAUSE;                 // 開場動畫會播完才收場
    if (sitting && s.camp.held[CAMP_MAIN] && s.camp.due[CAMP_MAIN] <= now) { camp_go(CAMP_OUT); return; }
    for (int k = CAMP_UP; k <= CAMP_DOWN; k += CAMP_DOWN - CAMP_UP)
        while (s.camp.held[k] && s.camp.due[k] <= now) { s.camp.due[k] += GD_CAMP_REPEAT; camp_add(k == CAMP_UP ? 1 : -1, now); }
}

static void camp_start(void)                                // 進計時器：記下畫面上的怪物與小物，準備吹走；還沒消失的小招與效果一律清掉，換場直接完成
{
    s.wipe = 0; s.scene = where();
    camp_go(CAMP_WAVE); s.camp.want = false; s.camp.nfly = 0;
    for (int i = 0; i < s.nmob; i++)
        if (s.mob[i].x < W + 4) s.camp.fly[s.camp.nfly++] = (blown_t){.what = s.mob[i].kind, .x = s.mob[i].x, .v = 7.5 + i * 5 % 7 * .2, .vy = 2.6 + i * 3 % 5 * .35};
    for (int k = 0; k < 4; k++) s.camp.prop[k] = (blown_t){.what = GD_MID[s.scene % 4][k % 2], .x = mid_x(k, s.s), .vy = 3.4};
    drop_all(); s.embers = false;
}

static void camp_blow(void)                                 // 衝擊波掃到的怪物往右飛；小物往兩邊飛
{
    const int front = (s.camp.c - GD_CAMP_HIT) * 7;
    for (int i = 0; i < s.camp.nfly; i++) {
        blown_t *e = &s.camp.fly[i];
        if (!e->hit && front > 0 && GD_CAMP_CX + front >= e->x + kind_w(e->what) / 2.0) e->hit = true;
        if (!e->hit) continue;
        e->x += e->v; e->y += e->vy; e->vy -= .32;
        if (!(e->y > 0)) e->y = 0;
    }
    for (int i = 0; i < 4; i++) {
        blown_t *e = &s.camp.prop[i];
        const double at = e->x + GD_SC[e->what][0] / 2.0;
        if (!e->hit && front > 0 && fabs(at - GD_CAMP_CX) <= front) { e->hit = true; e->v = at > GD_CAMP_CX ? 8.5 : -8.5; }
        if (e->hit) { e->x += e->v; e->y += e->vy; e->vy -= .25; }
    }
}

static bool camp_step(double now)                           // 計時器的一格。回傳 false＝沒有在計時（或剛好結束），照常打怪
{
    if (s.camp.state == CAMP_OFF) {
        if (!s.camp.want || s.in_ult) return false;
        camp_start();
    }
    camp_hold(now);
    const int c = ++s.camp.c;
    switch (s.camp.state) {
    case CAMP_WAVE:  if (c >= GD_CAMP_WAVE) { camp_go(CAMP_BUILD); s.camp.c = 0; } break;
    case CAMP_BUILD: if (c >= GD_CAMP_BUILD) { camp_go(CAMP_SET); s.camp.c = 0; } break;
    case CAMP_RUN:   s.camp.slept++; if (now >= s.camp.end) { camp_go(CAMP_RING); s.camp.c = 0; s.camp.rang = now; } break;
    case CAMP_RING:  if (now - s.camp.rang >= GD_CAMP_RING) { camp_go(CAMP_OUT); s.camp.c = 0; } break;
    case CAMP_OUT:   if (c >= GD_CAMP_OUT) { s.camp.state = CAMP_OFF; s.swing = -99; return false; } break;
    default: break;
    }
    if (s.camp.state == CAMP_WAVE) {
        camp_blow();
        if (s.camp.c == 0) s.nmob = 0;                      // 怪物改由計時器畫（要飛走）；不算擊殺數
    } else if (s.camp.state == CAMP_OUT) {
        if (s.camp.c == 0) {                                // 收場：換一批新的怪，排在畫面右邊外面等著走進來
            int x = GD_FRONT + 96;
            s.nmob = 0;
            for (int i = 0; i < 9; i++) { const int k = pick(); add(k, x); x += GD_KIND_ROOM[k]; }
        }
        for (int i = 0; s.camp.c > 10 && i < s.nmob; i++) s.mob[i].x -= 2;
    }
    return true;
}

static int camp_level(double now)                           // 火勢：剩越少越小，最後還留一點，時間到才熄
{
    const double left = s.camp.state == CAMP_PAUSE ? s.camp.left : s.camp.end - now;
    const int v = pyround(GD_CAMP_LEVELS * (.25 + .75 * left / s.camp.total));
    return v < 1 ? 1 : v > GD_CAMP_LEVELS ? GD_CAMP_LEVELS : v;
}

static void camp_fire(int level)                            // 篝火與往上飄的火星
{
    layer(GD_CAMP_FIRE[level][s.t % GD_CAMP_LOOP]);
    for (int k = 0; level && k < 5; k++) {
        const int a = (int)((s.t % 175 * 4 + 35 * (uint32_t)k) % 175);
        if (a < 25 * level + 25 && GD_CAMP_SPARK[k][2 * a] < W) px(GD_CAMP_SPARK[k][2 * a], GD_CAMP_SPARK[k][2 * a + 1], 1);
    }
}

static void camp_blank(void) { box(GD_CAMP_TX - 2, GD_CAMP_TY - 2, W - GD_CAMP_TX + 2, GD_CAMP_DH + 4, 0); }
static void camp_clock(int sec, int dy, bool colon)         // 倒數的數字（分:秒）。畫完之後才畫火：火焰可以碰到數字，火在前面
{
    static const uint8_t at[4] = {0, 14, 35, 49};
    const int v[4] = {sec / 600 % 10, sec / 60 % 10, sec % 60 / 10, sec % 10};
    camp_blank();
    for (int i = 0; i < 4; i++)
        for (int q = 0; q < 7; q++)
            if (GD_CAMP_SEG[v[i]] >> q & 1) box(GD_CAMP_TX + at[i] + GD_CAMP_SEG_BOX[q][0], GD_CAMP_TY + dy + GD_CAMP_SEG_BOX[q][1], GD_CAMP_SEG_BOX[q][2], GD_CAMP_SEG_BOX[q][3], 1);
    if (colon) { box(GD_CAMP_TX + 29, GD_CAMP_TY + dy + 6, 3, 3, 1); box(GD_CAMP_TX + 29, GD_CAMP_TY + dy + 13, 3, 3, 1); }
}

static void camp_back(void)                                 // 計時器的背景：同一個場地的遠景、只有星星的夜空、地面線
{
    memset(s_fbw, 0, sizeof(s_fbw));
    backdrop_far((int)(s.scene % 4), NIGHT, s.s * .25);
    stars(tick_of(s.t));
    box(0, G, W, 1, 1);
}

static void camp_mix(double q, int swept)                   // 平常的場景和計時器的夜空之間的過渡：依固定的順序一點一點換。q＝換了幾成
{
    if (q >= 1) { camp_back(); return; }
    memset(s_fbw, 0, sizeof(s_fbw));
    stage_draw(s.s, s.t, s.scene, swept);
    if (q <= 0) return;
    const int keep = (int)ceil(q * 17);
    memcpy(s_oldw, s_fbw, sizeof(s_fbw));
    camp_back();
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++)
            if ((x * 7 + y * 13 + x * y) % 17 >= keep) s_fb[y][x] = s_old[y][x];
}

static void camp_mob(int kind, double x, int up)            // 被吹走或走進來的怪：不動、不彈跳
{
    const int id = GD_KIND_SPR[kind];
    if (x < W) draw_mob((int)x, G - GD_SPR[id][1] - GD_KIND_LIFT[kind] - up, id, false);
}

static void camp_draw(double now)
{
    const int c = s.camp.c;
    int dx = 0, dy = 0;
#define PART(table) layer((table)[c < LAST(table) ? c : LAST(table)])       // 只有開頭幾格在動的圖：超過之後都用最後一張
#define LAST(table) ((int)(sizeof(table) / sizeof((table)[0])) - 1)
    switch (s.camp.state) {
    case CAMP_WAVE: {
        const int w = c - GD_CAMP_HIT;
        camp_mix((c - 14) / 26.0, w > 0 ? w * 7 : 0);
        layer(GD_CAMP_WAVE_GROUND[c]);
        for (int i = 0; i < 4; i++) {
            const blown_t *e = &s.camp.prop[i];
            const int w0 = GD_SC[e->what][0], h = GD_SC[e->what][1], o = GD_SC[e->what][2], up = (int)e->y;
            for (int j = 0; j < h; j++)
                for (int k = 0; G - h + j - up < G && k < w0; k++)
                    if (GD_SC_ROW[(o + j) * 2] >> k & 1) pxf(e->x + k, G - h + j - up, GD_SC_ROW[(o + j) * 2 + 1] >> k & 1);
        }
        for (int i = s.camp.nfly - 1; i >= 0; i--) camp_mob(s.camp.fly[i].what, s.camp.fly[i].x, (int)s.camp.fly[i].y);
        layer(GD_CAMP_WAVE_HERO[c]);
        dx = GD_CAMP_WAVE_DX[c];
        break;
    }
    case CAMP_BUILD:
        camp_back();
        layer(GD_CAMP_BUILD_BACK[c]);
        if (GD_CAMP_BUILD_FIRE[c]) camp_fire(GD_CAMP_BUILD_FIRE[c]);
        layer(GD_CAMP_BUILD_HERO[c]);
        dy = GD_CAMP_BUILD_DY[c];
        break;
    case CAMP_SET:                                          // 數字與冒號都常亮；剛按過增減鍵時數字往上跳 2 點
        camp_back();
        camp_clock(s.camp.mins * 60, c - s.camp.bump < 3 ? -2 : 0, true);
        camp_fire(GD_CAMP_LEVELS);
        PART(GD_CAMP_SET);
        break;
    case CAMP_RUN: {                                        // 打瞌睡：身體不動，偶爾點一下頭（節奏查 GD_CAMP_NOD），有怪在探頭時不點；泡泡跟著呼吸變大變小
        const uint32_t t = s.camp.slept, n = t - GD_CAMP_PEEK_AT, q = t % 60;
        camp_back();
        camp_clock((int)ceil(s.camp.end - now), 0, c / 15 % 2 == 0);
        camp_fire(camp_level(now)); layer(GD_CAMP_SIGN[0]);
        const bool peek = t >= GD_CAMP_PEEK_AT && n % GD_CAMP_PEEK < GD_CAMP_PEEK_LEN && !(s.camp.end - now < 5);
        if (peek) layer(GD_CAMP_PEEK_ART[n / GD_CAMP_PEEK % GD_CAMP_FACES][n % GD_CAMP_PEEK]);
        const bool big = q == 15 || q == 45 ? !(cos(t * 2.0 * 3.141592653589793 / 60) > 0) : q > 15 && q < 45;       // cos 剛好是 0 的那兩格由浮點的誤差決定正負，照示意程式算
        layer(GD_CAMP_DOZE[peek ? 0 : GD_CAMP_NOD[t % GD_CAMP_NAP]][big]); layer(GD_CAMP_ZZZ[t % 78]);
        break;
    }
    case CAMP_PAUSE:                                        // 泡泡破掉、睜開眼；數字和暫停符號輪流
        camp_back();
        if (c / 10 % 2 == 0 || c - s.camp.bump < 14) camp_clock((int)ceil(s.camp.left), 0, true);
        else { camp_blank(); box(GD_CAMP_TX + 20, GD_CAMP_TY + 2, 6, 18, 1); box(GD_CAMP_TX + 34, GD_CAMP_TY + 2, 6, 18, 1); }
        camp_fire(camp_level(now));
        PART(GD_CAMP_PAUSE);
        break;
    case CAMP_RING:                                         // 時間到：「--:--」一亮一滅，火熄了冒煙，主角驚醒跳起來
        camp_back();
        if (c < 12 || c / 15 % 2 == 0) {
            static const uint8_t r[6][3] = {{29, 6, 3}, {29, 13, 3}, {2, 10, 8}, {16, 10, 8}, {37, 10, 8}, {51, 10, 8}};       // 冒號兩點與四條橫線：欄、列、寬（都 3 點高）。不清整塊，只在周圍留 2 點暗邊
            for (int i = 0; i < 6; i++) box(GD_CAMP_TX + r[i][0] - 2, GD_CAMP_TY + r[i][1] - 2, r[i][2] + 4, 7, 0);
            for (int i = 0; i < 6; i++) box(GD_CAMP_TX + r[i][0], GD_CAMP_TY + r[i][1], r[i][2], 3, 1);
        }
        layer(GD_CAMP_RING_BACK[0]);
        if (c < GD_CAMP_SMOKE_LEN) layer(GD_CAMP_SMOKE[c]);
        PART(GD_CAMP_WOKEN);
        if (c <= LAST(GD_CAMP_RING_DX)) dx = GD_CAMP_RING_DX[c];
        break;
    default:                                                // 收場：牌子倒下，篝火閃幾下消失，天色變回來，新的怪從右邊走進來
        camp_mix(1 - c / 30.0, -1);
        layer(GD_CAMP_OUT_BACK[c]); layer(GD_CAMP_OUT_HERO[s.camp.sat][c]);
        for (int m = s.nmob - 1; m >= 0; m--) camp_mob(s.mob[m].kind, s.mob[m].x, 0);
        break;
    }
    if (dx || dy) shake(dx, dy);
    top(s.camp.state == CAMP_WAVE || s.camp.state == CAMP_OUT);       // 中間那幾段不畫右上角的擊殺數，那一塊給倒數的數字
}

static void step(double now)                                // 前進一格並畫出來。now＝現在的時間（秒），只有計時器用
{
    s.t++;
    if (camp_step(now)) { s.nkeys = 0; s.late = 0; camp_draw(now); return; }           // 計時器進行中：招式鍵沒有反應
    moving_on();
    for (int i = 0; i < s.nkeys; i++) key(s.keys[i]);
    for (int k = 0; k < GD_SKILLS; k++) if (s.late >> k & 1) hold_drop(k);
    s.nkeys = 0; s.late = 0;
    repeat();
    if (s.in_ult) {                                         // 大招期間小招與揮擊都停住；每種大招這一格要做什麼看招式表
        const int c = ++s.ult - GD_T3;
        for (int i = 0; i < s.nfx; i++) s.fx[i].age++;
        fx_fade();
        if (s.ult == GD_T1) fill();
        if (0 <= c && c < GD_EFFECT[s.kind] && SKILL[s.kind].ult_step) SKILL[s.kind].ult_step(c);
        if (s.ult < GD_T3 + GD_EFFECT[s.kind] + GD_FADE) { draw_ult(); return; }
        s.in_ult = false;
    }
    if (s.embers) {
        if (--s.ember_life % GD_BURN_EVERY == 0) {          // 餘火的持續傷害
            const double shift = s.s - s.ember_s, lo = GD_EMBER_X[0] - shift - 3, far_x = GD_EMBER_X[GD_EMBERS - 1] - shift + 3, hi = far_x < W ? far_x : W;
            uint16_t ids[MAX_MOB];
            int n = 0;
            for (int i = 0; i < s.nmob; i++)
                if (s.mob[i].x < hi && s.mob[i].x + kind_w(s.mob[i].kind) > lo) ids[n++] = s.mob[i].id;
            for (int i = 0; i < n; i++) hurt(mob_find(ids[i]), 1);
        }
        if (s.ember_life <= 0) s.embers = false;
    }
    s.s += GD_SCROLL;
    march();
    const bool facing = s.nmob && s.mob[0].x < GD_FRONT + 10; // 面前有怪才揮，不空揮；最快每 0.5 秒一下
    if (facing && (int64_t)s.t - s.swing >= GD_BEAT && !firing()) {
        s.swing = s.t;
        mt_seed(&s_tmp, (uint64_t)s.t * 9973 + 5);          // 直揮或橫揮，每一下隨機
        s.horizontal = !(mt_random(&s_tmp) < .5);
    }
    if ((int64_t)s.t - s.swing == GD_SWING_HIT) {           // 揮出去打中的那一格；舉起來之後怪就被小招打掉的話，收手不揮
        if (facing) hurt_as(0, 1, s.horizontal ? FX_WHITE : FX_SQUASH);
        else s.swing = -99;
    }
    cones_step();
    moves_step();
    const int had = s.nfx;
    for (int i = 0; i < had; i++) s.fx[i].age++;
    for (int i = 0; i < had; i++) {                         // 各招自己的效果每長一格要做的事；這一格才加進來的（打倒怪的效果）排在後面，不算
        const int k = s.fx[i].kind - FX_SKILL;
        if (k >= 0 && SKILL[k].fx_aged) SKILL[k].fx_aged(&s.fx[i]);
    }
    fx_fade();
    hits_fade();
    if (s.cast) s.cast--;
    for (int k = 0; k < GD_SKILLS; k++)
        if (SKILL[k].tick) SKILL[k].tick();
    draw(true);
    for (int k = 0; k < GD_SKILLS; k++)
        if (SKILL[k].done) SKILL[k].done();
}

void game_init(uint32_t seed)
{
    memset(&s, 0, sizeof(s));
    mt_seed(&s.rnd, seed);
    s.inited = true; s.swing = -99; s.chop = s.bow = s.arrow = s.tap = s.spot = s.by = s.zap = -1; s.fired = s.last_moon = -99; s.side = 1;
    mt_seed(&s.rnd2, (uint64_t)seed + 7); s.camp.mins = GD_CAMP_FIRST; s.camp.bump = -99;
    for (int x = 0; x < W; x++) s_xd[x] = x;
    double x = GD_FRONT + 12;
    for (unsigned i = 0; i < sizeof(GD_FIRST); i++) { add(GD_FIRST[i], x); x += GD_KIND_ROOM[GD_FIRST[i]]; }
    memset(s_fbw, 0, sizeof(s_fbw));
}

int game_skills(void) { return GD_SKILLS; }

void game_key(int skill)
{
    if (!s.inited) game_init(3);
    if (skill < 0 || skill >= GD_SKILLS || s.nkeys >= MAX_KEYS) return;
    s.keys[s.nkeys++] = (uint8_t)skill; s.late &= ~(1u << skill);
}

void game_release(int skill)
{
    if (!s.inited || skill < 0 || skill >= GD_SKILLS) return;
    for (int i = 0; i < s.nkeys; i++) if (s.keys[i] == skill) { s.late |= 1u << skill; return; }        // 按下還沒處理：等處理完再算放開
    hold_drop(skill);
}

void game_timer_key(int k, bool down, double now)
{
    if (!s.inited) game_init(3);
    if (k >= CAMP_UP && k <= CAMP_DOWN) camp_key(k, down, now);
}

int game_timer(void) { return s.camp.state; }
int game_held(void) { return s.nhold; }

void game_frame(uint8_t *fb, double sec, const struct tm *now, bool synced, int wifi, bool awake)
{
    if (!s.inited) game_init(3);
    s.icons = (uint8_t)((wifi < 0 ? 0 : wifi > 2 ? 2 : wifi) * 2 + awake);
    s.synced = synced && now;
    if (s.synced) { s.hour = (unsigned)now->tm_hour % 24; s.min = (unsigned)now->tm_min % 60; }
    step(sec);                                              // 要一張就前進一格，不看時間：每格的時間和鍵盤要畫面的間隔幾乎一樣長，照時間算會偶爾停一格或一次走兩格
    static uint32_t out[1024 / 4];                          // 轉成螢幕的格式：一次 4 點，每點在自己的 byte 裡往上移到第 y & 7 位元
    memset(out, 0, sizeof(out));
    for (int y = 0; y < H; y++)
        for (int i = 0; i < W / 4; i++) out[(y >> 3) * (W / 4) + i] |= s_fbw[y][i] << (y & 7);
    memcpy(fb, out, sizeof(out));
}

#ifdef GAME_TEST
void game_test_set(uint32_t stage, uint32_t kills, double scroll) { s.area = stage + kills / GD_PER; s.base = kills - kills % GD_PER; s.kills = kills; s.scene = where(); s.s = scroll; }
void game_test_doze(uint32_t frames) { s.camp.slept += frames; }
uint32_t game_test_dropped(void) { return s.dropped; }
#endif
