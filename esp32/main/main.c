/**
 * NOSTATION 內建 ESP32-C3 的第一版韌體：連 WiFi、狀態網頁、用 WiFi 更新自己（OTA）。
 * 計畫見 docs/build.md。
 */
#include <stdio.h>
#include <string.h>
#include "bootloader_random.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_app_desc.h"
#include "esp_log.h"
#include "esp_netif_sntp.h"
#include "esp_ota_ops.h"
#include "esp_random.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "nvs_flash.h"
#include "sdkconfig.h"
#include "app.h"

static const char *TAG = "nostation";

#define STABLE_MS     60000             // 一直沒連上時，撐過這段時間也算穩定
#define ONLINE_MS     5000              // 連上網路後再撐過這段時間就算穩定（最耗電的階段已過）
#define CONFIRM_MS    180000            // 更新後這段時間內沒連上就退回
#define SAFE_RETRY_MS 60000             // 停用網路後，隔這段時間再試一次。

const char *reset_reason(void)
{
    switch (esp_reset_reason()) {
    case ESP_RST_POWERON:  return "power-on";
    case ESP_RST_SW:       return "software";
    case ESP_RST_PANIC:    return "crash";
    case ESP_RST_INT_WDT:
    case ESP_RST_TASK_WDT:
    case ESP_RST_WDT:      return "watchdog";
    case ESP_RST_BROWNOUT: return "brownout";
    case ESP_RST_USB:      return "usb";
    default:               return "other";
    }
}

#if CONFIG_NOSTATION_SOLO
// 熱點密碼：每台第一次開機自己產生，存在 nvs，開熱點時顯示在鍵盤螢幕上。不用容易看錯的字（0 o 1 l i）
bool hotspot_password(char *buf, size_t len)
{
    static const char set[] = "abcdefghjkmnpqrstuvwxyz23456789";
    nvs_handle_t h;
    size_t n = len;
    if (nvs_open("hotspot", NVS_READWRITE, &h) != ESP_OK) return false;
    bool ok = nvs_get_str(h, "pass", buf, &n) == ESP_OK && strlen(buf) >= 8;
    if (!ok && len > 10) {
        bootloader_random_enable();                     // 這時還沒開 WiFi，要另外打開亂數來源
        for (int i = 0; i < 10;) {
            const uint32_t v = esp_random() & 31;
            if (v < sizeof(set) - 1) buf[i++] = set[v];
        }
        bootloader_random_disable();
        buf[10] = 0;
        ok = nvs_set_str(h, "pass", buf) == ESP_OK && nvs_commit(h) == ESP_OK;
    }
    nvs_close(h);
    return ok;
}

bool update_pending(void) { return false; }
#else
bool hotspot_password(char *buf, size_t len) { return secret_get("ota_pass", buf, len); }

bool secret_get(const char *key, char *buf, size_t len)
{
    nvs_handle_t h;
    bool ok = false;
    if (nvs_open_from_partition("secret", "sec", NVS_READONLY, &h) == ESP_OK) {
        ok = nvs_get_str(h, key, buf, &len) == ESP_OK && buf[0];
        nvs_close(h);
    }
    return ok;
}

bool update_pending(void)
{
    esp_ota_img_states_t st;
    return esp_ota_get_state_partition(esp_ota_get_running_partition(), &st) == ESP_OK && st == ESP_OTA_IMG_PENDING_VERIFY;
}
#endif

static uint32_t now_ms(void) { return esp_timer_get_time() / 1000; }

#if !CONFIG_NOSTATION_SOLO
static void confirm_update(void)
{
#if CONFIG_NOSTATION_TEST_FAIL
    ESP_LOGW(TAG, "TEST BUILD: update will not be confirmed");
#else
    esp_ota_mark_app_valid_cancel_rollback();
    ESP_LOGI(TAG, "update confirmed");
#endif
}
#endif

#if CONFIG_NOSTATION_TEST_PAD_KB
static const volatile uint8_t s_pad[CONFIG_NOSTATION_TEST_PAD_KB * 1024] = {[0 ... CONFIG_NOSTATION_TEST_PAD_KB * 1024 - 2] = 0xA7, 0x5C};
#endif

#if !CONFIG_NOSTATION_NET_NONE
static void on_ntp(struct timeval *tv) { link_ntp_synced(); }
#endif

void app_main(void)
{
#if CONFIG_NOSTATION_TEST_PAD_KB
    ESP_LOGW(TAG, "TEST BUILD: %d KB bigger, last byte %02x", CONFIG_NOSTATION_TEST_PAD_KB, s_pad[sizeof(s_pad) - 1]);
#endif
    esp_err_t e = nvs_flash_init();
    if (e == ESP_ERR_NVS_NO_FREE_PAGES || e == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        e = nvs_flash_init();
    }
    ESP_ERROR_CHECK(e);
#if CONFIG_NOSTATION_SOLO
    char pass[16];
    if (!hotspot_password(pass, sizeof(pass))) ESP_LOGE(TAG, "cannot store a hotspot password");      // 開 WiFi 之前就先產生好
#else
    if (nvs_flash_init_partition("secret") != ESP_OK) ESP_LOGE(TAG, "secret partition unreadable");
#endif

    ESP_ERROR_CHECK(link_start());

    const esp_partition_t *run = esp_ota_get_running_partition();
    ESP_LOGI(TAG, "version %s, slot %s, reset: %s, network tries: %u%s", esp_app_get_description()->version, run->label,
             reset_reason(), guard_tries(), update_pending() ? ", update pending" : "");

#if CONFIG_NOSTATION_TEST_CRASH
    ESP_LOGE(TAG, "TEST BUILD: crashing");
    abort();
#endif

#if CONFIG_NOSTATION_NET_NONE
    ESP_LOGI(TAG, "network disabled in this build");
    for (uint32_t n = 0;; n++) {
        if (n == 100 && update_pending()) confirm_update();
        if (n % 50 == 0) ESP_LOGI(TAG, "alive %lu s, free heap %lu", (unsigned long)(now_ms() / 1000), (unsigned long)esp_get_free_heap_size());
        vTaskDelay(pdMS_TO_TICKS(100));
    }
#else
    if (!guard_allows()) {
        ESP_LOGE(TAG, "network disabled: %u starts in a row did not stay up", guard_tries());
        while (now_ms() < SAFE_RETRY_MS) {
            vTaskDelay(pdMS_TO_TICKS(200));
        }
        guard_set(GUARD_MAX - 1);       // 只再給一次機會。直接往下開網路，不重開機：遊戲正在跑，不能因為網路的事中斷
        ESP_LOGW(TAG, "trying the network again");
    }

    // 每次開機都先等一段時間，讓主晶片來得及要求進下載模式
    ESP_LOGI(TAG, "network starts in %d ms", CONFIG_NOSTATION_NET_DELAY_MS);
    while (now_ms() < CONFIG_NOSTATION_NET_DELAY_MS) {
        vTaskDelay(pdMS_TO_TICKS(50));
    }

    ESP_ERROR_CHECK(guard_set(guard_tries() + 1));
    const uint32_t t0 = now_ms();
    bool stable = false;
#if !CONFIG_NOSTATION_SOLO
    bool pending = update_pending();
#endif
    uint32_t online = 0;                // 目前這次連線從何時開始，0=沒連上
    ESP_ERROR_CHECK(net_start());
    ESP_ERROR_CHECK(web_start());
    esp_sntp_config_t sc = ESP_NETIF_SNTP_DEFAULT_CONFIG(CONFIG_NOSTATION_NTP);
    sc.start   = false;                 // 連上網路才開始問；沒連上就先問的話，重試間隔會越來越長，連上後要多等
    sc.sync_cb = on_ntp;
    ESP_ERROR_CHECK(esp_netif_sntp_init(&sc));

    for (uint32_t n = 0;; n++) {
        const uint32_t el = now_ms() - t0;
        if (!net_connected()) online = 0;
        else if (!online) {
            online = now_ms() | 1;
            if (!link_ntp()) esp_netif_sntp_start();       // 已經啟動過的話會重新開始，馬上再問
        }
        if (!stable && (el > STABLE_MS || (online && (int32_t)(now_ms() - online) > ONLINE_MS))) {
            stable = true;
            guard_set(0);
            ESP_LOGI(TAG, "network stable");
        }
#if !CONFIG_NOSTATION_SOLO
        if (pending && net_connected() && web_running() && el > 5000) {
            confirm_update();
            pending = false;
            guard_set(0);
        } else if (pending && el > CONFIRM_MS) {
            ESP_LOGE(TAG, "update did not get online, rolling back");
            esp_ota_mark_app_invalid_rollback_and_reboot();
        }
#endif
        if (n % 100 == 0) {
            char ip[16];
            net_ip(ip, sizeof(ip));
            ESP_LOGI(TAG, "up %lu s, ip %s, rssi %d, heap %lu%s", (unsigned long)(now_ms() / 1000), ip, net_rssi(),
                     (unsigned long)esp_get_free_heap_size(), net_setup_mode() ? ", setup hotspot on" : "");
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
#endif
}
