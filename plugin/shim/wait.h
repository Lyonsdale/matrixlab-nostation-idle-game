#pragma once
#include "stock.h"
static inline void wait_ms(uint32_t n) { const uint32_t t = stock_millis(); while (stock_millis() - t < n) {} }
