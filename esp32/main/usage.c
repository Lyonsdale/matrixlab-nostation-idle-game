/**
 * 電腦用 POST /api/usage 送來的百分比，名稱由使用者自己決定。
 * 只放在記憶體；太久沒更新時值視為未知，名稱留著。網頁的工作寫入、link 的工作讀出，所以整份複製時要鎖。
 */
#include <string.h>
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "sdkconfig.h"
#include "app.h"

static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;
static usage_t      s_now;
static int64_t      s_at;                       // 0＝還沒收過

void usage_set(const usage_t *u)
{
    const int64_t t = esp_timer_get_time();
    portENTER_CRITICAL(&s_mux);
    s_now = *u;
    s_at  = t;
    portEXIT_CRITICAL(&s_mux);
}

int usage_get(usage_t *u)
{
    portENTER_CRITICAL(&s_mux);
    *u = s_now;
    const int64_t at = s_at;
    portEXIT_CRITICAL(&s_mux);
    if (!at) return -1;
    const int age = (int)((esp_timer_get_time() - at) / 1000000);
    if (age > CONFIG_NOSTATION_USAGE_MAX_AGE)
        for (int i = 0; i < u->n; i++) u->item[i].value = -1;
    return age;
}

// 名稱照原樣放進螢幕的小字，所以只收那套字型有的字元；小寫轉大寫
bool usage_name(char out[USAGE_NAME + 1], const char *in)
{
    const size_t n = strlen(in);
    if (!n || n > USAGE_NAME) return false;
    for (size_t i = 0; i <= n; i++) {
        const char c = in[i] >= 'a' && in[i] <= 'z' ? in[i] - 32 : in[i];
        if (i < n && !(c >= 'A' && c <= 'Z') && !(c >= '0' && c <= '9') && !strchr("-.:%", c)) return false;
        out[i] = c;
    }
    return true;
}
