/**
 * config.h - Matrix Lab NOSTATION（最小版：矩陣 + USB）
 * 腳位由原廠韌體 nostation_20251117.uf2 得出，未經實機驗證。
 */
#pragma once

#define VENDOR_ID       0x4D58
#define PRODUCT_ID      0x5748
#define DEVICE_VER      0x0001
#define MANUFACTURER    Matrix Lab
#define PRODUCT         NOSTATION

#define MATRIX_ROWS     3
#define MATRIX_COLS     10

// 列：掃描時輸出低電位；欄：上拉輸入，低電位 = 按下
#define MATRIX_ROW_PINS {B11, B10, B2};
#define MATRIX_COL_PINS {C0, C1, C2, C3, C4, C5, C6, C7, C8, C9};
// 整個 GPIOC 一次讀入，只取 C0–C9
#define ROW_MASK        {1<<0, 1<<1, 1<<2, 1<<3, 1<<4, 1<<5, 1<<6, 1<<7, 1<<8, 1<<9}

// App 從 0x08020000 開始，不得更動
#define VECT_TAB_OFFSET 0x20000
#define HSE_VALUE       16000000U

#ifdef AUTO_RETURN
// 試用版：沿用 AMK 的 Vial raw HID 介面回報電腦（與原廠同一種通道）
#define VIAL_KEYBOARD_UID           {0x4E, 0x4F, 0x53, 0x54, 0x50, 0x52, 0x4F, 0x42}
#define DYNAMIC_KEYMAP_LAYER_COUNT  2
#else
#define SUSPEND_RESET   // 試用版不用：任何重置都會提早回到 bootloader
#endif
#define DWT_DELAY
#define USE_HS_USB

#define CFG_TUSB_CONFIG_FILE    "tusb_def.h"
