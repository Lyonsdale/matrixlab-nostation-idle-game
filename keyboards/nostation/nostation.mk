# NOSTATION 最小版：只有按鍵矩陣與 USB（範本為 AMK 的 corsa_8k）

MCU = STM32F405
USE_F405_APM = yes

TINYUSB_ENABLE = yes
NKRO_ENABLE = yes
PORT_SCAN_ENABLE = yes
STATE_SCAN_ENABLE = yes
DEBOUNCE_TYPE = none

# 不可設 EECONFIG_FLASH = yes：
# AMK 會抹除並寫入 0x08010000–0x0801FFFF，落在本專案禁止寫入的範圍。
# 不設定時使用 eeconfig_mem.c，設定只存在 RAM，斷電即還原。

LINKER_PATH = $(KEYBOARD_DIR)

# 刻意不產生 UF2。要刷機須使用者另外明確同意。
UF2_ENABLE = no

SRCS += $(KEYBOARD_DIR)/nostation.c

# 試用版：約 33 秒後自動回到 bootloader，並可用 raw HID 回報電腦
#   TRIAL=esp_probe   詢問 ESP32 版本
#   TRIAL=pin_survey  被動偵測未使用的腳位
#   TRIAL=mcu_probe   讀主晶片的容量、識別碼與快閃內容（只讀）
#   TRIAL=esp_query   讓 ESP32 進下載模式，只讀查詢並計算整顆快閃的 MD5
#   TRIAL=esp_flash   寫入 ESP32 快閃的工具（會寫入 ESP32）
#   TRIAL=esp_dump    同上，改為找出前 512 KB 有內容的磁區並讀出
#   TRIAL=esp_link    讓 ESP32 正常重開機一次並收下訊息
#   TRIAL=usb_ident   在 A11/A12 當 USB 主機，只讀裝置識別資料
ifneq (, $(strip $(TRIAL)))
VIAL_ENABLE = yes
APP_DEFS += -DAUTO_RETURN
ifeq (esp_flash, $(strip $(TRIAL)))
APP_DEFS += -DESP_WRITE
SRCS += $(KEYBOARD_DIR)/esp_query.c
else ifeq (esp_dump, $(strip $(TRIAL)))
APP_DEFS += -DESP_DUMP
SRCS += $(KEYBOARD_DIR)/esp_query.c
else
SRCS += $(KEYBOARD_DIR)/$(strip $(TRIAL)).c
endif
endif
