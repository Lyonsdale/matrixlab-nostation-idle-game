// usbh_cdc.h 在外掛中使用的最小替代：只有暫存器定義與 A11/A12 的腳位設定
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "stm32f405xx.h"
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define __HAL_RCC_GPIOA_CLK_ENABLE()       do { RCC->AHB1ENR |= RCC_AHB1ENR_GPIOAEN; (void)RCC->AHB1ENR; } while (0)
#define __HAL_RCC_USB_OTG_FS_CLK_ENABLE()  do { RCC->AHB2ENR |= RCC_AHB2ENR_OTGFSEN; (void)RCC->AHB2ENR; } while (0)
#define __HAL_RCC_USB_OTG_FS_CLK_DISABLE() (RCC->AHB2ENR &= ~RCC_AHB2ENR_OTGFSEN)
typedef struct { uint32_t Pin, Mode, Pull, Speed, Alternate; } GPIO_InitTypeDef;
#define GPIO_PIN_11 (1u << 11)
#define GPIO_PIN_12 (1u << 12)
#define GPIO_MODE_AF_PP 2
#define GPIO_NOPULL 0
#define GPIO_SPEED_FREQ_VERY_HIGH 3
#define GPIO_AF10_OTG_FS 10
static inline void HAL_GPIO_Init(GPIO_TypeDef *g, const GPIO_InitTypeDef *c)
{
    for (uint32_t i = 8; i < 16; i++) {
        if (!(c->Pin >> i & 1)) continue;
        g->OSPEEDR = (g->OSPEEDR & ~(3u << 2 * i)) | c->Speed << 2 * i;
        g->OTYPER &= ~(1u << i);
        g->PUPDR   = (g->PUPDR & ~(3u << 2 * i)) | c->Pull << 2 * i;
        g->AFR[1]  = (g->AFR[1] & ~(15u << 4 * (i - 8))) | c->Alternate << 4 * (i - 8);
        g->MODER   = (g->MODER & ~(3u << 2 * i)) | c->Mode << 2 * i;
    }
}
