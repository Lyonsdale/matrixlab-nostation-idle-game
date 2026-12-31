/**
 * 網頁與 API。所有 API 都不用密碼；除了網頁與狀態，都要帶 X-Nostation 或 X-Auth 標頭，內容不看，
 * 只用來擋其他網站代送（瀏覽器不讓別的網站的網頁送出這種標頭），沒帶一律回 403。
 *   GET  /            設定網頁：狀態、WiFi、持續喚醒、nostation.local 開關
 *   GET  /api/status  狀態（不含任何秘密）
 *   GET  /api/scan    掃描 WiFi
 *   POST /api/wifi    儲存 WiFi 並重開機 {"ssid":"…","pass":"…"}
 *   POST /api/txpower 發射功率 {"v":8–78}，單位 0.25 dBm
 *   POST /api/usage   時鐘頁的數字 {"CPU":35,"DISK":62}：名稱就是螢幕上的字，最多 2 項，值 0–100 或 null
 *   GET  /api/usage   目前的數字
 *   POST /api/awake   持續喚醒 {"on":true[,"minutes":90 或 "until":"18:30"]}，沒指定就是 5 分鐘；目前狀態在 /api/status 的 awake 等欄位
 *   POST /api/mdns    nostation.local 開關 {"on":false}，存起來、立即生效
 *   POST /api/oled    螢幕對比的試驗，見 h_oled
 *
 * 以下只適用沒開 CONFIG_NOSTATION_SOLO 的舊版（有 WiFi 更新，只留給救援用）：多一支 POST /api/ota，要密碼而且簽章必須相符；發射功率與 /api/usage 也要密碼，
 * 其餘要 X-Nostation: 1。只有一組密碼（ota_pass），放在 X-Auth 標頭，熱點也用它。
 */
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "cJSON.h"
#include "esp_app_desc.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "app.h"

static const char *TAG = "web";
static httpd_handle_t s_srv;
extern const char index_html[] asm("_binary_index_html_start");

bool web_running(void) { return s_srv != NULL; }

static esp_err_t reply(httpd_req_t *r, const char *status, const char *msg)
{
    char b[160];
    snprintf(b, sizeof(b), "{\"ok\":%s,\"msg\":\"%s\"}", status[0] == '2' ? "true" : "false", msg);
    httpd_resp_set_status(r, status);
    httpd_resp_set_type(r, "application/json");
    return httpd_resp_sendstr(r, b);
}

#if CONFIG_NOSTATION_SOLO
// 沒有密碼；帶自訂標頭就證明不是別的網站代送
static bool own_page(httpd_req_t *r) { return httpd_req_get_hdr_value_len(r, "X-Nostation") || httpd_req_get_hdr_value_len(r, "X-Auth"); }
static bool password_ok(httpd_req_t *r) { return own_page(r); }
static esp_err_t no_password(httpd_req_t *r) { return reply(r, "403 Forbidden", "X-Nostation header missing"); }
#else
static bool auth_is(httpd_req_t *r, const char *want)
{
    char got[65] = {0};
    if (httpd_req_get_hdr_value_str(r, "X-Auth", got, sizeof(got)) != ESP_OK) return false;
    unsigned diff = 0;
    for (size_t i = 0; i < sizeof(got); i++) diff |= want[i] ^ got[i];         // want 也是 65 bytes
    if (diff) vTaskDelay(pdMS_TO_TICKS(1000));                          // 減慢猜密碼
    return !diff;
}

static bool password_ok(httpd_req_t *r)
{
    char want[65] = {0};
    return secret_get("ota_pass", want, sizeof(want)) && auth_is(r, want);      // 沒有設定密碼就一律拒絕
}
static esp_err_t no_password(httpd_req_t *r) { return reply(r, "401 Unauthorized", "wrong password"); }

// 改 WiFi 不用密碼，但要帶這個標頭：其他網站的網頁無法代為送出自訂標頭，只有我們自己的網頁或工具可以
static bool own_page(httpd_req_t *r)
{
    char v[4];
    return httpd_req_get_hdr_value_str(r, "X-Nostation", v, sizeof(v)) == ESP_OK && !strcmp(v, "1");
}
#endif

static void restart_later(void *arg) { esp_restart(); }

// 主動要求的重開機：能走到這裡代表網路正常，不能算成「沒撐到穩定」
static void restart_soon(void)
{
    guard_set(0);
    static esp_timer_handle_t t;
    const esp_timer_create_args_t a = {.callback = restart_later, .name = "restart"};
    if (!t && esp_timer_create(&a, &t) == ESP_OK) esp_timer_start_once(t, 1500000);
}

static esp_err_t h_index(httpd_req_t *r)
{
    httpd_resp_set_type(r, "text/html; charset=utf-8");
    return httpd_resp_sendstr(r, index_html);
}

static esp_err_t h_status(httpd_req_t *r)
{
    const esp_app_desc_t *d = esp_app_get_description();
    char ip[16], b[1220], dbg[380];
    net_ip(ip, sizeof(ip));
    link_debug(dbg, sizeof(dbg));
    snprintf(b, sizeof(b),
             "{\"version\":\"%s\",\"built\":\"%s %s\","
#if !CONFIG_NOSTATION_SOLO
             "\"slot\":\"%s\",\"pending\":%s,"
#endif
             "\"ip\":\"%s\",\"rssi\":%d,\"setup\":%s,"
             "\"uptime\":%lu,\"reset\":\"%s\",\"tries\":%u,\"txpower\":%u,\"heap\":%lu,\"frames\":%lu,\"time\":%lld,\"presses\":%lu,\"held\":%d,\"awake\":%s,\"wakes\":%lu,\"awake_left\":%d,\"awake_expired\":%s,\"mdns\":%s,\"link\":%s}",
             d->version, d->date, d->time,
#if !CONFIG_NOSTATION_SOLO
             esp_ota_get_running_partition()->label, update_pending() ? "true" : "false",
#endif
             ip, net_rssi(),
             net_setup_mode() ? "true" : "false", (unsigned long)(esp_timer_get_time() / 1000000), reset_reason(), guard_tries(), net_tx_power(),
             (unsigned long)esp_get_free_heap_size(), (unsigned long)link_frames(), (long long)time(NULL), (unsigned long)keys_presses(), keys_held(), awake_on() ? "true" : "false", (unsigned long)awake_count(), awake_left(), awake_expired() ? "true" : "false", net_mdns() ? "true" : "false", dbg);
    httpd_resp_set_type(r, "application/json");
    return httpd_resp_sendstr(r, b);
}

#if CONFIG_NOSTATION_TEST_FIRST_USE && CONFIG_NOSTATION_NET_WIFI
bool net_test_snap(char *b, size_t len);
static esp_err_t h_snap(httpd_req_t *r)                         // 只有測試版：上次沒有網路時的數字
{
    static char b[420];
    httpd_resp_set_type(r, "application/json");
    return httpd_resp_sendstr(r, net_test_snap(b, sizeof(b)) ? b : "{}");
}
#endif

static esp_err_t h_scan(httpd_req_t *r)
{
    if (!own_page(r)) return reply(r, "403 Forbidden", "X-Nostation header missing");
    char *b = malloc(4096);
    if (!b) return reply(r, "500 Internal Server Error", "out of memory");
    net_scan_json(b, 4096);
    httpd_resp_set_type(r, "application/json");
    esp_err_t e = httpd_resp_sendstr(r, b);
    free(b);
    return e;
}

static cJSON *read_json(httpd_req_t *r)
{
    char b[400];
    if (r->content_len >= sizeof(b)) return NULL;
    size_t got = 0;
    while (got < r->content_len) {
        int n = httpd_req_recv(r, b + got, r->content_len - got);
        if (n <= 0) return NULL;
        got += n;
    }
    b[got] = 0;
    return cJSON_Parse(b);
}

static esp_err_t h_wifi(httpd_req_t *r)
{
    if (!own_page(r)) return reply(r, "403 Forbidden", "X-Nostation header missing");
    cJSON *j = read_json(r);
    const cJSON *s = cJSON_GetObjectItem(j, "ssid"), *p = cJSON_GetObjectItem(j, "pass");
    esp_err_t e = cJSON_IsString(s) && cJSON_IsString(p) ? net_save_wifi(s->valuestring, p->valuestring) : ESP_ERR_INVALID_ARG;
    cJSON_Delete(j);
    if (e != ESP_OK) return reply(r, "400 Bad Request", "invalid name or password");
    ESP_LOGI(TAG, "WiFi settings saved");
    restart_soon();
    return reply(r, "200 OK", "saved, restarting");
}

static esp_err_t h_txpower(httpd_req_t *r)
{
    if (!password_ok(r)) return no_password(r);
    cJSON *j = read_json(r);
    const cJSON *v = cJSON_GetObjectItem(j, "v");
    esp_err_t e = cJSON_IsNumber(v) && v->valueint >= 8 && v->valueint <= 78 ? net_set_tx_power(v->valueint) : ESP_ERR_INVALID_ARG;
    cJSON_Delete(j);
    return e == ESP_OK ? reply(r, "200 OK", "saved") : reply(r, "400 Bad Request", "invalid value");
}

// 螢幕對比的試驗：{"contrast":0–207,"fill":-1–72,"label":0–9,"hold":毫秒}。只影響畫面，超過 hold（最多 10 秒）沒續就恢復平常
static esp_err_t h_oled(httpd_req_t *r)
{
    if (!own_page(r)) return reply(r, "403 Forbidden", "X-Nostation header missing");
    cJSON *j = read_json(r);
    const cJSON *c = cJSON_GetObjectItem(j, "contrast"), *f = cJSON_GetObjectItem(j, "fill"), *l = cJSON_GetObjectItem(j, "label"), *h = cJSON_GetObjectItem(j, "hold"), *m = cJSON_GetObjectItem(j, "mode");
    const bool ok = cJSON_IsNumber(c);
    if (ok) oled_set(c->valueint, cJSON_IsNumber(f) ? f->valueint : -1, cJSON_IsNumber(l) ? l->valueint : 0, cJSON_IsNumber(h) ? h->valueint : 3000, cJSON_IsNumber(m) ? m->valueint : 0);
    cJSON_Delete(j);
    return ok ? reply(r, "200 OK", "ok") : reply(r, "400 Bad Request", "invalid value");
}

// "HH:MM"＝到下一個這個時間還有幾秒（當地時間）；格式不對回 0，還沒對時回 -1
static int until(const char *s)
{
    if (strlen(s) != 5 || s[2] != ':') return 0;
    for (int i = 0; i < 5; i++)
        if (i != 2 && (s[i] < '0' || s[i] > '9')) return 0;
    const int h = (s[0] - '0') * 10 + s[1] - '0', m = (s[3] - '0') * 10 + s[4] - '0';
    if (h > 23 || m > 59) return 0;
    const time_t now = time(NULL);
    if (!link_time_valid(now)) return -1;
    struct tm t;
    localtime_r(&now, &t);
    const int left = ((h - t.tm_hour) * 60 + m - t.tm_min) * 60 - t.tm_sec;
    return left > 0 ? left : left + 86400;
}

static esp_err_t h_awake(httpd_req_t *r)
{
    if (!own_page(r)) return reply(r, "403 Forbidden", "X-Nostation header missing");
    cJSON *j = read_json(r);
    const cJSON *v = cJSON_GetObjectItem(j, "on"), *m = cJSON_GetObjectItem(j, "minutes"), *u = cJSON_GetObjectItem(j, "until");
    const bool on = cJSON_IsTrue(v);
    int secs = CONFIG_NOSTATION_AWAKE_TTL;
    bool ok = cJSON_IsBool(v) && !(m && u);
    if (ok && m) {
        ok = cJSON_IsNumber(m) && m->valuedouble >= 1 && m->valuedouble <= AWAKE_MAX_S / 60 && m->valuedouble == m->valueint;
        secs = ok ? m->valueint * 60 : 0;
    }
    if (ok && u) {
        ok = cJSON_IsString(u);
        secs = ok ? until(u->valuestring) : 0;
        if (!secs) ok = false;
    }
    cJSON_Delete(j);
    if (!ok) return reply(r, "400 Bad Request", "invalid value");
    if (on && secs < 0) return reply(r, "409 Conflict", "time not synced");
    awake_set(on, secs);
    return reply(r, "200 OK", on ? "on" : "off");
}

static esp_err_t h_mdns(httpd_req_t *r)
{
    if (!own_page(r)) return reply(r, "403 Forbidden", "X-Nostation header missing");
    cJSON *j = read_json(r);
    const cJSON *v = cJSON_GetObjectItem(j, "on");
    const bool ok = cJSON_IsBool(v), on = cJSON_IsTrue(v);
    cJSON_Delete(j);
    if (!ok) return reply(r, "400 Bad Request", "invalid value");
    return net_set_mdns(on) == ESP_OK ? reply(r, "200 OK", on ? "on" : "off") : reply(r, "500 Internal Server Error", "cannot save");
}

// 有效時回傳 true；null 代表未知
static bool percent(const cJSON *v, int *out)
{
    *out = -1;
    if (cJSON_IsNull(v)) return true;
    if (!cJSON_IsNumber(v) || !(v->valuedouble >= 0 && v->valuedouble <= 100)) return false;
    *out = (int)(v->valuedouble + 0.5);
    return true;
}

static bool usage_parse(const cJSON *j, usage_t *u)
{
    const cJSON *v;
    u->n = 0;
    if (!cJSON_IsObject(j)) return false;
    cJSON_ArrayForEach(v, j) {
        if (u->n == USAGE_MAX || !usage_name(u->item[u->n].name, v->string) || !percent(v, &u->item[u->n].value)) return false;
        for (int i = 0; i < u->n; i++)
            if (!strcmp(u->item[i].name, u->item[u->n].name)) return false;                 // 轉成大寫後重複也算
        u->n++;
    }
    return u->n > 0;
}

static esp_err_t h_usage_post(httpd_req_t *r)
{
    if (!password_ok(r)) return no_password(r);
    usage_t u = {0};
    cJSON *j = read_json(r);
    const bool ok = usage_parse(j, &u);
    cJSON_Delete(j);
    if (!ok) return reply(r, "400 Bad Request", "invalid value");
    usage_set(&u);
    return reply(r, "200 OK", "saved");
}

static esp_err_t h_usage_get(httpd_req_t *r)
{
    if (!password_ok(r)) return no_password(r);
    char b[128];
    usage_t u;
    const int age = usage_get(&u);
    int p = snprintf(b, sizeof(b), "{\"items\":[");
    for (int i = 0; i < u.n; i++) {                             // 名稱只有字母、數字與 - . : %，不必跳脫
        p += snprintf(b + p, sizeof(b) - p, "%s{\"key\":\"%s\",\"value\":", i ? "," : "", u.item[i].name);
        p += u.item[i].value < 0 ? snprintf(b + p, sizeof(b) - p, "null}") : snprintf(b + p, sizeof(b) - p, "%d}", u.item[i].value);
    }
    snprintf(b + p, sizeof(b) - p, "],\"age\":%d}", age);
    httpd_resp_set_type(r, "application/json");
    return httpd_resp_sendstr(r, b);
}

#if !CONFIG_NOSTATION_SOLO
static esp_err_t h_ota(httpd_req_t *r)
{
    if (!password_ok(r)) return no_password(r);
    if (update_pending()) return reply(r, "409 Conflict", "previous update not confirmed yet");
    const esp_partition_t *to = esp_ota_get_next_update_partition(NULL);
    if (!to || r->content_len < 4096 || r->content_len > to->size) return reply(r, "400 Bad Request", "wrong size");

    esp_ota_handle_t h;
    char *b = malloc(4096);
    if (!b) return reply(r, "500 Internal Server Error", "out of memory");
    if (esp_ota_begin(to, OTA_WITH_SEQUENTIAL_WRITES, &h) != ESP_OK) { free(b); return reply(r, "500 Internal Server Error", "cannot start"); }
    ESP_LOGI(TAG, "update: %u bytes to %s", (unsigned)r->content_len, to->label);

    size_t left = r->content_len;
    int timeouts = 0;
    esp_err_t e = ESP_OK;
    while (left && e == ESP_OK) {
        int n = httpd_req_recv(r, b, left < 4096 ? left : 4096);
        if (n == HTTPD_SOCK_ERR_TIMEOUT && ++timeouts < 5) continue;
        if (n <= 0) { e = ESP_FAIL; break; }
        timeouts = 0;
        e = esp_ota_write(h, b, n);
        left -= n;
    }
    free(b);
    if (e != ESP_OK) {
        esp_ota_abort(h);
        ESP_LOGE(TAG, "update aborted, %u bytes missing", (unsigned)left);
        return reply(r, "400 Bad Request", "upload failed");
    }
    e = esp_ota_end(h);                                                 // 檢查完整性與簽章
    if (e == ESP_OK) e = esp_ota_set_boot_partition(to);
    if (e != ESP_OK) {
        ESP_LOGE(TAG, "update rejected: %s", esp_err_to_name(e));
        return reply(r, "400 Bad Request", "rejected: damaged or not signed with your key");
    }
    ESP_LOGI(TAG, "update accepted, restarting");
    restart_soon();
    return reply(r, "200 OK", "accepted, restarting");
}
#endif

esp_err_t web_start(void)
{
    httpd_config_t c = HTTPD_DEFAULT_CONFIG();
    c.stack_size       = 8192;
    c.lru_purge_enable = true;
    c.max_uri_handlers = 14;
    c.recv_wait_timeout = 10;
    esp_err_t e = httpd_start(&s_srv, &c);
    if (e != ESP_OK) return e;
    const httpd_uri_t u[] = {
        {"/", HTTP_GET, h_index, NULL},           {"/api/status", HTTP_GET, h_status, NULL}, {"/api/scan", HTTP_GET, h_scan, NULL},
        {"/api/wifi", HTTP_POST, h_wifi, NULL},   {"/api/txpower", HTTP_POST, h_txpower, NULL},
#if !CONFIG_NOSTATION_SOLO
        {"/api/ota", HTTP_POST, h_ota, NULL},
#endif
        {"/api/usage", HTTP_POST, h_usage_post, NULL}, {"/api/usage", HTTP_GET, h_usage_get, NULL}, {"/api/awake", HTTP_POST, h_awake, NULL},
#if CONFIG_NOSTATION_TEST_FIRST_USE && CONFIG_NOSTATION_NET_WIFI
        {"/api/test-snap", HTTP_GET, h_snap, NULL},
#endif
        {"/api/oled", HTTP_POST, h_oled, NULL},   {"/api/mdns", HTTP_POST, h_mdns, NULL},
    };
    for (size_t i = 0; i < sizeof(u) / sizeof(u[0]); i++) ESP_ERROR_CHECK(httpd_register_uri_handler(s_srv, &u[i]));
    return ESP_OK;
}
