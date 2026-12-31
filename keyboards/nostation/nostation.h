/**
 * @file nostation.h
 */
#pragma once

#include "quantum.h"

// 實體排列：左 1 鍵、中左 4 鍵、中右 4 鍵、右 1 鍵，共 3 列
#define LAYOUT_default( \
    K00,  K01, K02, K03, K04,  K05, K06, K07, K08,  K09, \
    K10,  K11, K12, K13, K14,  K15, K16, K17, K18,  K19, \
    K20,  K21, K22, K23, K24,  K25, K26, K27, K28,  K29  \
) { \
    {K00, K01, K02, K03, K04, K05, K06, K07, K08, K09}, \
    {K10, K11, K12, K13, K14, K15, K16, K17, K18, K19}, \
    {K20, K21, K22, K23, K24, K25, K26, K27, K28, K29}  \
}
