# 逐请求计量

| 任务 | 输入 | 输出 | 推理 | 可见正文 | 秒 |
|---|---:|---:|---:|---:|---:|
| control-light_high | 1613 | 1130 | 1003 | 127 | 9.688 |
| control-light_low | 1613 | 1134 | 990 | 144 | 10.023 |
| control-original_high-O1 | 5412 | 1778 | 1329 | 449 | 13.612 |
| control-original_high-O2 | 2881 | 1057 | 827 | 230 | 8.61 |
| denial-light_high | 1594 | 3318 | 3051 | 267 | 24.247 |
| denial-light_low | 1594 | 2125 | 1861 | 264 | 16.181 |
| denial-original_high-O1 | 5683 | 1368 | 785 | 583 | 10.274 |
| denial-original_high-O2 | 4770 | 2770 | 2254 | 516 | 19.017 |
| macro-light_high | 1721 | 2444 | 2158 | 286 | 20.766 |
| macro-light_low | 1721 | 2196 | 1992 | 204 | 18.357 |
| macro-original_high-O1 | 6541 | 1778 | 1314 | 464 | 15.066 |
| macro-original_high-O2 | 4605 | 1783 | 1202 | 581 | 14.333 |
| market-light_high | 1388 | 1692 | 1441 | 251 | 13.066 |
| market-light_low | 1388 | 1441 | 1248 | 193 | 12.149 |
| market-original_high-O1 | 7163 | 2421 | 1886 | 535 | 16.524 |
| market-original_high-O2 | 8497 | 2473 | 1723 | 750 | 16.461 |
| mixed-light_high | 1827 | 1669 | 1359 | 310 | 11.9 |
| mixed-light_low | 1827 | 1350 | 1120 | 230 | 11.077 |
| mixed-original_high-O1 | 6076 | 3892 | 3307 | 585 | 24.488 |
| mixed-original_high-O2 | 7042 | 3824 | 3001 | 823 | 23.771 |
| remote-light_high | 1573 | 2931 | 2752 | 179 | 20.559 |
| remote-light_high_links | 1846 | 3696 | 3488 | 208 | 26.728 |
| remote-light_low | 1573 | 934 | 828 | 106 | 8.05 |
| remote-light_low_links | 1846 | 3446 | 3253 | 193 | 25.533 |
| remote-original_high-O1 | 5600 | 3103 | 2500 | 603 | 21.136 |
| remote-original_high-O2 | 5476 | 2373 | 1800 | 573 | 15.715 |

## 汇总

```json
{
  "totals": {
    "light_high": {
      "input": 9716,
      "output": 13184,
      "reasoning": 11764,
      "visible": 1420,
      "cache_hit": 1408,
      "cache_miss": 8308,
      "calls": 6
    },
    "light_low": {
      "input": 9716,
      "output": 9180,
      "reasoning": 8039,
      "visible": 1141,
      "cache_hit": 1536,
      "cache_miss": 8180,
      "calls": 6
    },
    "original_high": {
      "input": 69746,
      "output": 28620,
      "reasoning": 21928,
      "visible": 6692,
      "cache_hit": 9600,
      "cache_miss": 60146,
      "calls": 12
    },
    "light_high_links": {
      "input": 1846,
      "output": 3696,
      "reasoning": 3488,
      "visible": 208,
      "cache_hit": 768,
      "cache_miss": 1078,
      "calls": 1
    },
    "light_low_links": {
      "input": 1846,
      "output": 3446,
      "reasoning": 3253,
      "visible": 193,
      "cache_hit": 768,
      "cache_miss": 1078,
      "calls": 1
    }
  },
  "agreement_not_accuracy": {
    "light_high": {
      "ab_matches": 12,
      "direction_set_matches": 7,
      "denominator": 12
    },
    "light_low": {
      "ab_matches": 11,
      "direction_set_matches": 7,
      "denominator": 12
    }
  }
}
```
