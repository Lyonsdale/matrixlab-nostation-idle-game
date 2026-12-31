/**
 * @file nostation.c
 * 最小版只需要矩陣與 USB，兩者都由 AMK 核心處理。
 */

#include "nostation.h"
#include "amk_hal.h"
#include "cm_misc.h"
#include "matrix.h"
#include "wait.h"

// 型號資料，格式與內容同原廠韌體 0x08047B80 的 40 bytes。
// 向量表第 13 格（0x08020034）指向這裡，由 tools/build_nostation.sh 填入。
typedef struct {
    uint16_t vendor_id;
    uint16_t product_id;
    uint32_t uf2_family;
    char     name[32];
} board_info_t;
_Static_assert(sizeof(board_info_t) == 40, "型號資料長度必須與原廠相同");

const board_info_t nostation_info __attribute__((used, aligned(4))) = {
    .vendor_id  = VENDOR_ID,
    .product_id = PRODUCT_ID,
    .uf2_family = 0x57755A57, // STM32F4
    .name       = "NOSTATION",
};

// 在 USB 啟動前關閉 VBUS 偵測。
// 原廠韌體（0x0802B832）有這一步，AMK 的 stm32f405xx_apm.c 沒有。
void amk_driver_pre_init(void)
{
    USB_OTG_DeviceTypeDef *dev = (USB_OTG_DeviceTypeDef *)(USB_OTG_HS_PERIPH_BASE + USB_OTG_DEVICE_BASE);

    dev->DCTL |= USB_OTG_DCTL_SDIS;
    USB_OTG_HS->GCCFG |= USB_OTG_GCCFG_NOVBUSSENS;
    USB_OTG_HS->GCCFG &= ~USB_OTG_GCCFG_VBUSBSEN;
    USB_OTG_HS->GCCFG &= ~USB_OTG_GCCFG_VBUSASEN;
}

#define BOOTLOADER_MAGIC 0x41544B42 // 與 AMK bootloader.c 及原廠韌體相同

// ---- 最早的救援檢查 ----
// Reset_Handler 設好堆疊後的第一件事（由 tools/build_nostation.sh 插入呼叫）。
// 開機時按住左上鍵（列 B11、欄 C0）就留下記號並重置，進 bootloader。
// 此時時脈、.data、.bss 都還沒初始化：只能用暫存器與區域變數，不可呼叫其他模組。
#define EARLY_CODE __attribute__((target("general-regs-only")))

EARLY_CODE static inline __attribute__((always_inline)) void early_delay(uint32_t n)
{
    while (n--) __NOP();
}

// 每次取樣都要等於 level 才算成立
EARLY_CODE static inline __attribute__((always_inline)) bool early_col_is(uint32_t level)
{
    for (uint32_t i = 0; i < 20; i++) {
        early_delay(1000);
        if ((GPIOC->IDR & 1) != level) return false;
    }
    return true;
}

// 寫入進 bootloader 的記號。下一次重置（不論原因）就會進 bootloader。
EARLY_CODE static inline __attribute__((always_inline)) void early_write_magic(void)
{
    RCC->APB1ENR |= RCC_APB1ENR_PWREN;
    (void)RCC->APB1ENR;
    PWR->CR |= PWR_CR_DBP;
    for (uint32_t i = 0; i < 10000 && !(PWR->CR & PWR_CR_DBP); i++) {}
    if (!(RCC->BDCR & RCC_BDCR_RTCSEL)) {                  // 與原廠相同，用 LSI
        RCC->CSR |= RCC_CSR_LSION;
        for (uint32_t i = 0; i < 100000 && !(RCC->CSR & RCC_CSR_LSIRDY); i++) {}
        RCC->BDCR |= RCC_BDCR_RTCSEL_1;
    }
    RCC->BDCR |= RCC_BDCR_RTCEN;
    for (uint32_t i = 0; i < 100; i++) {
        RTC->BKP0R = BOOTLOADER_MAGIC;
        early_delay(1000);
        if (RTC->BKP0R == BOOTLOADER_MAGIC) break;
    }
}

EARLY_CODE __attribute__((used, noinline)) void nostation_early_boot(void)
{
#ifdef AUTO_RETURN
    // 試用版：一開機就留記號並啟動看門狗，之後從不餵它。
    // 約 33 秒後（LSI 誤差大，實際約 20–60 秒）硬體強制重置，自動回到 bootloader。
    early_write_magic();
    if (RCC->CSR & RCC_CSR_IWDGRSTF) {                     // 看門狗已重置過卻又回到這裡：再重置一次
        RCC->CSR |= RCC_CSR_RMVF;
        NVIC_SystemReset();
    }
    IWDG->KR = 0xCCCC;                                     // 啟動；此後無法用軟體關閉
    IWDG->KR = 0x5555;
    IWDG->PR = 6;                                          // 除以 256
    IWDG->RLR = 0xFFF;
    for (uint32_t i = 0; i < 100000 && IWDG->SR; i++) {}
    IWDG->KR = 0xAAAA;                                     // 載入上面的設定，只做這一次
#endif

    const uint32_t ahb1 = RCC->AHB1ENR;
    RCC->AHB1ENR = ahb1 | RCC_AHB1ENR_GPIOBEN | RCC_AHB1ENR_GPIOCEN;
    (void)RCC->AHB1ENR;
    __DSB();

    const uint32_t b_moder = GPIOB->MODER, b_odr = GPIOB->ODR;
    const uint32_t c_moder = GPIOC->MODER, c_pupdr = GPIOC->PUPDR;

    GPIOC->PUPDR = (c_pupdr & ~3u) | 1u;                       // C0 上拉
    GPIOC->MODER = c_moder & ~3u;                              // C0 輸入
    GPIOB->BSRR  = 1u << 11;
    GPIOB->MODER = (b_moder & ~(3u << 22)) | (1u << 22);       // B11 輸出

    // B11 高時必須讀到高、B11 低時必須讀到低，才算真的按著；
    // C0 因故一直是低電位時不會誤判，避免每次開機都卡進 bootloader。
    bool held = early_col_is(1);
    if (held) {
        GPIOB->BSRR = 1u << (11 + 16);
        held = early_col_is(0);
    }

    if (held) {
        early_write_magic();
        NVIC_SystemReset();
    }

    // 沒按：恢復原狀，讓後面的初始化不受影響
    GPIOB->MODER = b_moder;
    GPIOB->ODR   = b_odr;
    GPIOC->MODER = c_moder;
    GPIOC->PUPDR = c_pupdr;
    RCC->AHB1ENR = ahb1;
}

// 第二道檢查（USB 啟動前），開機較晚才按住也能進 bootloader。
// 取代 QMK 預設版本：預設會呼叫 bootloader_jump()，在 USB 初始化前就操作 USB，
// 結果寫到 0x803（快閃 0x08000803 的別名，bootloader 所在）。這裡只留記號並重置。
void bootmagic_lite(void)
{
    matrix_scan();
    wait_ms(30);
    matrix_scan();

    if (matrix_get_row(0) & 1) {
        magic_write(BOOTLOADER_MAGIC);
        wait_ms(10);
        NVIC_SystemReset();
    }
}
