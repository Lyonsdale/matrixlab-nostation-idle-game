/**
 * @file esp_probe.c
 * 試用版：經 USART1 詢問 ESP32 的韌體版本，結果留在記憶體，由電腦經 raw HID 讀取。
 *
 * - 只會送出 "AT" 與 "AT+GMR"（查詢版本）。不連線、不改 ESP32 的任何設定。
 * - 序列埠設定同原廠韌體：A9/A10、AF7、115200 8N1。A9/A10 是否真的接到 ESP32 尚未確認。
 * - 電腦端指令（其他指令一律忽略、不回應）：
 *     FD 7E 00            -> FD 7E AA 版本 階段 結果 長度(2) 經過毫秒(4) AT次數 USART錯誤
 *     FD 7E 01 位移(2)    -> FD 7E AA 筆數 資料(最多 28)
 */

#include "nostation.h"
#include "amk_hal.h"
#include "cm_misc.h"
#include "timer.h"
#include "tusb.h"
#include "usb_common.h"

#define PROBE_MAGIC   0x41544B42 // 進 bootloader 的記號
#define RX_SIZE       4096
#define PKT           32

#define T_LISTEN      3000       // 先只聽，收 ESP32 可能的開機訊息
#define T_AT          1500
#define T_GMR         3000
#define AT_TRIES      3

enum { PH_LISTEN, PH_AT, PH_GMR, PH_DONE };
enum { RES_AT_OK = 1, RES_GMR_OK = 2, RES_GMR_ERROR = 4 };

static uint8_t  rx[RX_SIZE];     // DMA 寫入，寫滿就停，不會覆蓋
static bool     started;
static uint8_t  phase, result, tries, uart_err;
static uint32_t t0, t_phase;
static uint16_t mark;            // 本次指令開始時的接收位置

static uint16_t rx_len(void)
{
    const uint16_t n = RX_SIZE - (uint16_t)DMA2_Stream2->NDTR;
    __DMB();                     // rx 由 DMA 改寫，不可沿用先前讀過的內容
    return n;
}

static void uart_start(void)
{
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_USART1_CLK_ENABLE();
    __HAL_RCC_DMA2_CLK_ENABLE();

    // USART1_RX = DMA2 Stream2 Channel4
    DMA2_Stream2->CR = 0;
    for (uint32_t i = 0; i < 10000 && (DMA2_Stream2->CR & DMA_SxCR_EN); i++) {}
    DMA2->LIFCR = 0x3D << 16;
    DMA2_Stream2->PAR  = (uint32_t)&USART1->DR;
    DMA2_Stream2->M0AR = (uint32_t)rx;
    DMA2_Stream2->NDTR = RX_SIZE;
    DMA2_Stream2->FCR  = 0;
    DMA2_Stream2->CR   = (4u << DMA_SxCR_CHSEL_Pos) | DMA_SxCR_MINC;
    DMA2_Stream2->CR  |= DMA_SxCR_EN;

    USART1->CR1 = 0;
    USART1->CR2 = 0;
    USART1->CR3 = USART_CR3_DMAR;
    USART1->BRR = (HAL_RCC_GetPCLK2Freq() + 57600) / 115200;
    USART1->CR1 = USART_CR1_UE | USART_CR1_TE | USART_CR1_RE;

    // 先啟用 USART 再切腳位，避免 TX 出現假的起始位元
    GPIO_InitTypeDef g = {0};
    g.Pin       = GPIO_PIN_9 | GPIO_PIN_10;
    g.Mode      = GPIO_MODE_AF_PP;
    g.Pull      = GPIO_PULLUP;    // 沒接東西時 RX 不會浮動產生雜訊
    g.Speed     = GPIO_SPEED_FREQ_LOW;
    g.Alternate = GPIO_AF7_USART1;
    HAL_GPIO_Init(GPIOA, &g);
}

static void uart_send(const char *s)
{
    mark = rx_len();
    for (; *s; s++) {
        for (uint32_t i = 0; i < 100000 && !(USART1->SR & USART_SR_TXE); i++) {}
        USART1->DR = (uint8_t)*s;
    }
}

// 本次指令送出後收到的資料裡有沒有 s
static bool got(const char *s)
{
    const uint16_t end = rx_len(), n = strlen(s);
    for (uint16_t i = mark; i + n <= end; i++)
        if (!memcmp(&rx[i], s, n)) return true;
    return false;
}

static void enter(uint8_t p)
{
    phase   = p;
    t_phase = timer_read32();
}

// 主迴圈每圈呼叫一次
void misc_task_kb(void)
{
    if (!started) {
        started = true;
        uart_start();
        t0 = timer_read32();
        enter(PH_LISTEN);
    }

    // 初始化 RTC 時記號若被清掉就補回，確保下次重置會進 bootloader
    if (RTC->BKP0R != PROBE_MAGIC) magic_write(PROBE_MAGIC);

    uart_err |= USART1->SR & 0x0F;
    const uint32_t el = timer_elapsed32(t_phase);

    switch (phase) {
    case PH_LISTEN:
        if (el < T_LISTEN) break;
        enter(PH_AT);
        tries = 1;
        uart_send("AT\r\n");
        break;
    case PH_AT:
        if (got("\r\nOK\r\n")) {
            result |= RES_AT_OK;
        } else if (el < T_AT) {
            break;
        } else if (tries < AT_TRIES) {
            enter(PH_AT);
            tries++;
            uart_send("AT\r\n");
            break;
        }
        enter(PH_GMR);            // AT 沒回應也照問一次版本
        uart_send("AT+GMR\r\n");
        break;
    case PH_GMR:
        if (got("\r\nOK\r\n")) result |= RES_GMR_OK;
        else if (got("ERROR\r\n")) result |= RES_GMR_ERROR;
        else if (el < T_GMR) break;
        enter(PH_DONE);
        break;
    default:
        break;
    }
}

// 取代 AMK 的空函式。一律回傳 true：其他電腦指令全部忽略，不會改到任何設定。
bool vial_process_kb(uint8_t *data, uint8_t length)
{
    static uint8_t out[PKT];

    if (length < 5 || data[0] != 0xFD || data[1] != 0x7E || data[2] > 1) return true;
    const uint8_t  sub = data[2];
    const uint16_t off = data[3] | data[4] << 8;
    const uint16_t len = rx_len();

    memset(out, 0, sizeof(out));
    out[0] = 0xFD;
    out[1] = 0x7E;
    out[2] = 0xAA;
    if (sub == 0) {
        const uint32_t ms = started ? timer_elapsed32(t0) : 0;
        out[3] = 1;
        out[4] = phase;
        out[5] = result;
        memcpy(&out[6], &len, 2);
        memcpy(&out[8], &ms, 4);
        out[12] = tries;
        out[13] = uart_err;
    } else if (off < len) {
        const uint16_t n = MIN(len - off, PKT - 4);
        out[3] = n;
        memcpy(&out[4], &rx[off], n);
    }
    tud_hid_n_report(ITF_NUM_VIAL, 0, out, sizeof(out));
    return true;
}
