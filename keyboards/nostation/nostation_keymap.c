/**
 * @file nostation_keymap.c
 * 預設鍵位取自原廠韌體（0x08047C1C）。
 * 原廠專屬的螢幕與 RGB 按鍵在最小版沒有功能，改為 KC_NO。
 */

#include "nostation.h"

const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {
    [0]=LAYOUT_default(
        QK_GESC,  KC_F1, KC_F2,  KC_F3,  KC_F4,   KC_P7, KC_P8, KC_P9, KC_P0,    KC_NO,
        KC_PGUP,  KC_F5, KC_F6,  KC_F7,  KC_F8,   KC_P4, KC_P5, KC_P6, KC_PDOT,  KC_RSFT,
        KC_PGDN,  KC_F9, KC_F10, KC_F11, KC_F12,  KC_P1, KC_P2, KC_P3, KC_PENT,  MO(1)),

    // 按住右下鍵再按左上鍵 = 進 bootloader（與原廠相同）
    [1]=LAYOUT_default(
        QK_BOOT,  _______, _______, _______, _______,  _______, _______, _______, _______,  _______,
        _______,  _______, _______, _______, _______,  _______, _______, _______, _______,  _______,
        _______,  _______, _______, _______, _______,  _______, _______, _______, _______,  _______),
};
