#pragma once
#include "stock.h"
#define timer_read32()      stock_millis()
#define timer_elapsed32(t)  (stock_millis() - (t))
