#include "app.h"
#include "nvs.h"

uint8_t guard_tries(void)
{
    nvs_handle_t h;
    uint8_t v = 0;
    if (nvs_open("guard", NVS_READONLY, &h) == ESP_OK) {
        nvs_get_u8(h, "tries", &v);
        nvs_close(h);
    }
    return v;
}

bool guard_allows(void) { return guard_tries() < GUARD_MAX; }

esp_err_t guard_set(uint8_t tries)
{
    nvs_handle_t h;
    esp_err_t e = nvs_open("guard", NVS_READWRITE, &h);
    if (e != ESP_OK) return e;
    e = nvs_set_u8(h, "tries", tries);
    if (e == ESP_OK) e = nvs_commit(h);
    nvs_close(h);
    return e;
}
