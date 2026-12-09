# 实验室L0首批核查

2026-11-16。只读SQLite mode=ro、query_only；未导入业务服务或调用init_db，未修改正式库、采集数据、调用模型或执行研究。脚本在项目_tmp/research-lab/preflight.py，完整日期与来源回执见inventory.json。

## 依赖

实际C:/veighna_studio/python.exe：NumPy2.3.5、SciPy1.17.1、Pandas2.2.3、PyArrow24.0.0、statsmodels0.14.6、scikit-learn1.9.1、FastAPI0.115.0、Pydantic2.13.4、psutil7.2.0。科学计算相关包导入及简单Pandas操作成功；不等于全部方法兼容性验收。

DuckDB未安装，根requirements声明的多个版本与实装不同。不为首批小样本安装或全局升级依赖：L1使用已安装Pandas/PyArrow读取冻结投影，DuckDB作为大数据查询扩展，启用前单独安装验收。L1固化实际执行环境清单，不声称当前requirements可准确复建环境。

## 数据

预先按不同业务股票选000001、600519、300750，不依据收益表现选择；范围2025-01-01至2025-12-31。仅作工程及事后关联样本，不代表全市场或独立投资验证。

| 项目 | 核查结果 |
|---|---|
| 日历 | 库内243个开市日；未向外部交易所重新核验 |
| 日线 | tushare/daily，每股243行，共729行；日期唯一，覆盖上述日历 |
| 复权因子 | tushare/adj_factor，每股243行，共729行；与日历一致 |
| 初筛 | close、volume、adj_factor无空值或非正值；quality_status全为passed，仅为既有标记 |
| 用时 | 有界查询与版本登记约0.311秒，不是实验执行耗时 |

不把本次初筛等同完整数据认证：L1快照准入仍检查有限值、OHLC一致性、来源单位、复权因子语义、异常跳变及数据可用时间。现表fetched_at不能代替历史available_at。未读取或分析收益结果，不声称取得独立留出。原始明细尚未导出冻结快照。

首个样本及输入输出合同统一见专项28.3。下一步仅实施L1a，不先接模型或Agent团队。
