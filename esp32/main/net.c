/**
 * WiFi：有存過網路就連線；沒有、或 60 秒連不上，就開設定熱點（有密碼）。
 * 模擬器版本改用虛擬網路線。
 */
#include <stdio.h>
#include <string.h>
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "mdns.h"
#include "nvs.h"
#include "sdkconfig.h"
#include "app.h"
#include "draw.h"

static esp_netif_t *s_sta;
static volatile bool s_connected, s_setup;
static volatile uint32_t s_since;               // 這次連上的時間（毫秒）
static volatile int8_t s_mdns = -1;             // nostation.local 有沒有開，-1＝還沒讀設定

bool net_connected(void)  { return s_connected; }
bool net_setup_mode(void) { return s_setup; }

#if CONFIG_NOSTATION_TEST_FIRST_USE && CONFIG_NOSTATION_NET_WIFI
static bool test_flag(bool set);
#endif
static uint32_t now_ms(void) { return esp_timer_get_time() / 1000; }
int net_online_ms(void)   { return s_connected ? (int)((now_ms() - s_since) & 0x7FFFFFFF) : -1; }

bool net_mdns(void)
{
    if (s_mdns < 0) {
        nvs_handle_t h;
        uint8_t v = 1;
        if (nvs_open("wifi", NVS_READONLY, &h) == ESP_OK) {
            nvs_get_u8(h, "mdns", &v);
            nvs_close(h);
        }
        s_mdns = v != 0;
    }
    return s_mdns;
}

void net_ip(char *buf, size_t len)
{
    esp_netif_ip_info_t ip = {0};
    if (s_sta && s_connected) esp_netif_get_ip_info(s_sta, &ip);
    snprintf(buf, len, IPSTR, IP2STR(&ip.ip));
}

#if !CONFIG_NOSTATION_NET_NONE
static const char *TAG = "net";

static void start_mdns(void)
{
    if (!net_mdns() || mdns_init() != ESP_OK) return;
#if CONFIG_NOSTATION_NET_QEMU
    mdns_hostname_set("nostation-qemu");            // 模擬器的廣播會傳到這台電腦，同名會讓電腦把 nostation.local 查成模擬器
#else
    mdns_hostname_set("nostation");
#endif
    mdns_instance_name_set("NOSTATION");
    mdns_service_add(NULL, "_http", "_tcp", 80, NULL, 0);
}
#endif

// 只由網頁的工作呼叫，而網頁在 net_start 之後才開始，所以不會和 start_mdns 同時執行
esp_err_t net_set_mdns(bool on)
{
    nvs_handle_t h;
    esp_err_t e = nvs_open("wifi", NVS_READWRITE, &h);
    if (e != ESP_OK) return e;
    e = nvs_set_u8(h, "mdns", on);
    if (e == ESP_OK) e = nvs_commit(h);
    nvs_close(h);
    if (e != ESP_OK || on == net_mdns()) return e;
    s_mdns = on;
#if !CONFIG_NOSTATION_NET_NONE
    if (on) start_mdns();
    else mdns_free();                           // 會先送出「再見」，再停掉廣播與查詢
#endif
    return ESP_OK;
}

#if CONFIG_NOSTATION_NET_QEMU

#include "esp_eth.h"
#include "esp_system.h"
#include "esp_eth_mac_openeth.h"

// 模擬器的網路卡在 CPU 重開機後仍會寫入記憶體，重開機前要先停掉（真晶片沒有這個裝置）
static esp_eth_handle_t s_eth;
static void eth_off(void) { esp_eth_stop(s_eth); }

static int s_clients;
int net_setup_clients(void) { return s_clients; }

// 真的 WiFi 與熱點模擬不出來，用單字元假裝：N 斷線、H 開設定熱點、n 連上、C／c 有手機連上／離開熱點。虛擬網路線一直接著，網頁隨時連得到
void net_sim(char c)
{
    if (c == 'N') s_connected = false;
    else if (c == 'H') s_setup = !s_connected;
    else if (c == 'n') { s_since = now_ms(); s_setup = false; s_connected = true; s_clients = 0; }
    else s_clients = c == 'C';
}

static bool wifi_saved(void)
{
    nvs_handle_t h;
    uint8_t s[32] = {0};
    size_t n = sizeof(s);
    if (nvs_open("wifi", NVS_READONLY, &h) != ESP_OK) return false;
    const bool ok = nvs_get_blob(h, "ssid", s, &n) == ESP_OK && s[0];
    nvs_close(h);
    return ok;
}

static void on_ip(void *a, esp_event_base_t b, int32_t id, void *d)
{
    ESP_LOGI(TAG, "ethernet up");
#if CONFIG_NOSTATION_TEST_FIRST_USE
    if (!wifi_saved()) { s_setup = true; return; }              // 和真的一樣：沒設定過 WiFi 就開熱點，設定好重開機才連得上
#else
    (void)wifi_saved;
#endif
    net_sim('n');
}

esp_err_t net_start(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_config_t cfg = ESP_NETIF_DEFAULT_ETH();
    s_sta = esp_netif_new(&cfg);
    eth_mac_config_t mc = ETH_MAC_DEFAULT_CONFIG();
    eth_phy_config_t pc = ETH_PHY_DEFAULT_CONFIG();
    pc.phy_addr = 1;
    pc.reset_gpio_num = -1;
    pc.autonego_timeout_ms = 100;
    esp_eth_config_t ec = ETH_DEFAULT_CONFIG(esp_eth_mac_new_openeth(&mc), esp_eth_phy_new_dp83848(&pc));
    esp_eth_handle_t eth;
    ESP_ERROR_CHECK(esp_eth_driver_install(&ec, &eth));
    ESP_ERROR_CHECK(esp_netif_attach(s_sta, esp_eth_new_netif_glue(eth)));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_ETH_GOT_IP, on_ip, NULL));
    s_eth = eth;
    esp_register_shutdown_handler(eth_off);
    start_mdns();
    return esp_eth_start(eth);
}

int       net_rssi(void) { return 0; }
int       net_scan_json(char *buf, size_t len) { return snprintf(buf, len, "[]"); }
uint8_t   net_tx_power(void) { return 34; }
esp_err_t net_set_tx_power(uint8_t v) { return ESP_OK; }

#elif CONFIG_NOSTATION_NET_WIFI

#define TX_DEFAULT      34              // 8.5 dBm：供電能力未知，先用低功率
#define CONNECT_WAIT_US (60 * 1000000LL)

static esp_timer_handle_t s_fallback, s_retry;

uint8_t net_tx_power(void)
{
    nvs_handle_t h;
    uint8_t v = TX_DEFAULT;
    if (nvs_open("wifi", NVS_READONLY, &h) == ESP_OK) {
        nvs_get_u8(h, "txp", &v);
        nvs_close(h);
    }
    return v < 8 || v > 78 ? TX_DEFAULT : v;
}

esp_err_t net_set_tx_power(uint8_t v)
{
    nvs_handle_t h;
    if (v < 8 || v > 78) return ESP_ERR_INVALID_ARG;
    esp_err_t e = nvs_open("wifi", NVS_READWRITE, &h);
    if (e != ESP_OK) return e;
    e = nvs_set_u8(h, "txp", v);
    if (e == ESP_OK) e = nvs_commit(h);
    nvs_close(h);
    return e == ESP_OK ? esp_wifi_set_max_tx_power(v) : e;
}

int net_rssi(void)
{
    int r = 0;
    return s_connected && esp_wifi_sta_get_rssi(&r) == ESP_OK ? r : 0;
}

// 開設定熱點，同時繼續嘗試連線
static void setup_on(void *arg)
{
    wifi_config_t c = {.ap = {.ssid = SETUP_SSID, .channel = 1, .max_connection = 2, .authmode = WIFI_AUTH_WPA2_PSK}};
    if (s_connected || s_setup) return;
    if (!hotspot_password((char *)c.ap.password, sizeof(c.ap.password))) {
        ESP_LOGE(TAG, "no password stored, hotspot stays off");
        return;
    }
    esp_wifi_set_mode(WIFI_MODE_APSTA);
    if (esp_wifi_set_config(WIFI_IF_AP, &c) == ESP_OK) {
        s_setup = true;
        ESP_LOGW(TAG, "setup hotspot \"%s\" on, open http://192.168.4.1", SETUP_SSID);
    }
}

int net_setup_clients(void)
{
    wifi_sta_list_t l;
    return s_setup && esp_wifi_ap_get_sta_list(&l) == ESP_OK ? l.num : 0;
}

// 每次嘗試連線都會換頻道找，熱點會跟著斷一下。有手機連著熱點時改成一分鐘試一次，才能好好設定
static void do_connect(void *arg)
{
    static uint8_t skipped;
    if (net_setup_clients() && ++skipped < 12) { esp_timer_start_once(s_retry, 5 * 1000000LL); return; }
    skipped = 0;
    esp_wifi_connect();
}

static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        const wifi_event_sta_disconnected_t *d = data;
        if (s_connected) ESP_LOGW(TAG, "WiFi lost");
        s_connected = false;
        ESP_LOGI(TAG, "not connected, reason %d", d->reason);
        esp_timer_stop(s_retry);
        esp_timer_start_once(s_retry, 5 * 1000000LL);
        if (!esp_timer_is_active(s_fallback)) esp_timer_start_once(s_fallback, CONNECT_WAIT_US);
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        if (!s_connected) s_since = now_ms();   // 更新租約時也會來，不重新計時
        s_connected = true;
        esp_timer_stop(s_fallback);
        ESP_LOGI(TAG, "WiFi connected, rssi %d", net_rssi());
        if (s_setup) {
            esp_wifi_set_mode(WIFI_MODE_STA);
            s_setup = false;
        }
    }
}

esp_err_t net_start(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    s_sta = esp_netif_create_default_wifi_sta();
    esp_netif_create_default_wifi_ap();
    esp_netif_set_hostname(s_sta, "nostation");
    wifi_init_config_t ic = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&ic));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, NULL));
    const esp_timer_create_args_t f = {.callback = setup_on, .name = "setup"}, r = {.callback = do_connect, .name = "retry"};
    ESP_ERROR_CHECK(esp_timer_create(&f, &s_fallback));
    ESP_ERROR_CHECK(esp_timer_create(&r, &s_retry));

    wifi_config_t c = {0};
    size_t n1 = sizeof(c.sta.ssid), n2 = sizeof(c.sta.password);
    nvs_handle_t h;
    bool have = false;
    if (nvs_open("wifi", NVS_READONLY, &h) == ESP_OK) {
        have = nvs_get_blob(h, "ssid", c.sta.ssid, &n1) == ESP_OK && nvs_get_blob(h, "pass", c.sta.password, &n2) == ESP_OK && c.sta.ssid[0];
        nvs_close(h);
    }

#if CONFIG_NOSTATION_TEST_FIRST_USE
    if (!test_flag(false)) have = false;            // 實機看第一次設定用的測試版：假裝沒設定過，不動存著的設定；在網頁存過一次之後就照常連線
#endif
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    if (have) ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &c));
    ESP_ERROR_CHECK(esp_wifi_start());
    esp_wifi_set_ps(WIFI_PS_NONE);                  // 不省電：省電時閒置一陣子後，電腦常有一兩分鐘連不上
    esp_wifi_set_max_tx_power(net_tx_power());      // 必須在 start 之後
    ESP_LOGI(TAG, "WiFi started, tx power %u.%02u dBm", net_tx_power() / 4, net_tx_power() % 4 * 25);
    if (have) {
        esp_timer_start_once(s_fallback, CONNECT_WAIT_US);
        esp_wifi_connect();
    } else {
        setup_on(NULL);
    }
    start_mdns();
    return ESP_OK;
}

int net_scan_json(char *buf, size_t len)
{
    wifi_ap_record_t ap[20];
    uint16_t n = 20;
    size_t p = 0;
    esp_timer_stop(s_retry);                        // 正在連線時不能掃描
    if (!s_connected) esp_wifi_disconnect();
    if (esp_wifi_scan_start(NULL, true) != ESP_OK || esp_wifi_scan_get_ap_records(&n, ap) != ESP_OK) n = 0;
    p += snprintf(buf + p, len - p, "[");
    for (int i = 0; i < n && p + 6 * 33 + 40 < len; i++) {
        p += snprintf(buf + p, len - p, "%s{\"rssi\":%d,\"open\":%s,\"ssid\":\"", i ? "," : "", ap[i].rssi, ap[i].authmode == WIFI_AUTH_OPEN ? "true" : "false");
        for (const uint8_t *s = ap[i].ssid; *s; s++)
            p += *s == '"' || *s == '\\' || *s < 32 ? snprintf(buf + p, len - p, "\\u%04x", *s) : snprintf(buf + p, len - p, "%c", *s);
        p += snprintf(buf + p, len - p, "\"}");
    }
    p += snprintf(buf + p, len - p, "]");
    return p;
}

#else

esp_err_t net_start(void) { return ESP_OK; }
int       net_rssi(void) { return 0; }
int       net_setup_clients(void) { return 0; }
int       net_scan_json(char *buf, size_t len) { return snprintf(buf, len, "[]"); }
uint8_t   net_tx_power(void) { return 0; }
esp_err_t net_set_tx_power(uint8_t v) { return ESP_ERR_NOT_SUPPORTED; }

#endif

#if CONFIG_NOSTATION_TEST_FIRST_USE && CONFIG_NOSTATION_NET_WIFI
bool net_test_snap(char *b, size_t len)
{
    nvs_handle_t h;
    if (nvs_open("test", NVS_READONLY, &h) != ESP_OK) return false;
    const bool ok = nvs_get_str(h, "snap", b, &len) == ESP_OK;
    nvs_close(h);
    return ok;
}

static bool test_flag(bool set)
{
    nvs_handle_t h;
    uint8_t v = set;
    if (nvs_open("test", NVS_READWRITE, &h) != ESP_OK) return false;
    if (set) {                                                  // 順便留下沒有網路這段期間的數字，連上之後才看得到
        static char d[380], s[420];
        link_debug(d, sizeof(d));
        snprintf(s, sizeof(s), "{\"frames\":%lu,\"uptime\":%lu,\"link\":%s}", (unsigned long)link_frames(), (unsigned long)(now_ms() / 1000), d);
        nvs_set_str(h, "snap", s);
        nvs_set_u8(h, "saved", 1);
        nvs_commit(h);
    }
    else nvs_get_u8(h, "saved", &v);
    nvs_close(h);
    return v;
}
#endif

// 名稱與密碼以固定長度存放，允許任何字元
esp_err_t net_save_wifi(const char *ssid, const char *pass)
{
    uint8_t s[32] = {0}, p[64] = {0};
    const size_t n = strlen(ssid), m = strlen(pass);
    if (!n || n > 32 || m > 63 || (m && m < 8)) return ESP_ERR_INVALID_ARG;
    memcpy(s, ssid, n);
    memcpy(p, pass, m);
    nvs_handle_t h;
    esp_err_t e = nvs_open("wifi", NVS_READWRITE, &h);
    if (e != ESP_OK) return e;
    e = nvs_set_blob(h, "ssid", s, sizeof(s));
    if (e == ESP_OK) e = nvs_set_blob(h, "pass", p, sizeof(p));
    if (e == ESP_OK) e = nvs_commit(h);
    nvs_close(h);
#if CONFIG_NOSTATION_TEST_FIRST_USE && CONFIG_NOSTATION_NET_WIFI
    if (e == ESP_OK) test_flag(true);
#endif
    return e;
}
