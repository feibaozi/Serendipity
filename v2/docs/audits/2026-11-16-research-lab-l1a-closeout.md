# L1a维护入口与产物合同收口

日期：2026-11-16。范围：无LLM的固定日频关联计算后端闭环；不是实验室完整上线，不含生产API/前端或L1b对话。

## 已完成

| 项目 | 实现与边界 |
|---|---|
| 维护入口 | app/research_lab/__main__.py提供run/status/cancel/reuse-receipt；execution.py协调，worker.py只执行固定维护代码。没有默认数据库、自动采集或模型导入；旧_tmp/run_baseline.py退役删除，不保留第二条执行路径 |
| 冻结与复用 | 固定参数合同校验；快照内容、实际方法代码、Python及NumPy/Pandas/SciPy/PyArrow/psutil/pywin32版本、限制形成指纹。同一输出根内成功结果校验后复用；失败不当成功，不自动重试 |
| 取消与失败 | preparing/running/succeeded/failed/cancelled状态独立；显式cancel文件在父进程轮询接收。停止worker后落终态；超时/计算错误为failed，不映射成负面科学结论；Ctrl+C落cancelled |
| 执行限制 | Windows Job Object：2GiB进程提交内存、最多1进程、父job关闭终止worker；启动闸门保证绑定后才计算；BLAS/OMP单线程。父进程监测120秒/256MiB目录占用，磁盘不是OS硬配额 |
| 安全发布 | staging先写；校验结果/样本计数、组均值、效应、区间和bundle；生成输出哈希，同盘rename为published后才写成功manifest。只读status必须检查终态及完整性，不能把裸目录存在当成功 |
| 报告合同 | execution_status、conclusion_type、validation_status分开；三类为supporting_evidence/no_stable_pattern/insufficient_conditions，始终exploratory。统计方向证据不冒充独立验证或因果。缺区间为条件不足，区间跨零为本次未发现稳定证据，不等于效果为零 |
| 展示 | 确定性HTML，样本组数/均值表、全样本经验分布、等权效应与区间；所有数字引用实际资产，无LLM文案/JS。图表标单位及方向，展示精度4位，原始数值仍完整保留 |

命令在v2/backend目录用现有Python运行：

```powershell
# 新计算仅使用已授权独立快照及固定合同；不是生产库入口
C:/veighna_studio/python.exe -m app.research_lab run --snapshot <snapshot.parquet> --spec <spec.json> --output <research-output>
C:/veighna_studio/python.exe -m app.research_lab status <attempt-directory>
C:/veighna_studio/python.exe -m app.research_lab cancel <attempt-directory>
# 本轮实际仅执行此类显式旧回执复用，不计算三股样本
C:/veighna_studio/python.exe -m app.research_lab reuse-receipt --source <frozen-receipt-directory> --output <research-output>
```

run的spec为28.3固定字段的JSON，不是任意Python或SQL；日期、总体、参数显式校验，所有默认在resolved保存。调用方必须显式提供路径，此入口是开发者/后端维护CLI，不是新增前端按钮。后续API应调用同一服务，不能重新搭执行链。

## 本轮验收

- 新test_research_lab_execution.py先红（模块不存在），后12项通过，11.04秒：真实子进程成功、成功复用、坏Parquet失败无发布、启动前和运行中取消、子进程退出核实、超时、非法参数拒绝、样本/效应合同、三类结论、终态不可取消、产物篡改拒绝、旧回执零计算复用及完整性、已有锁不抢占。部分用例内检查多个边界。
- 最后报告精度及引用版本调整的3项定向回归通过，1.60秒，与12项重叠，不累计为15项。原7项计算测试本轮未重跑。
- 1440与390宽本地报告浏览器验收通过：2张SVG有内容，无横向溢出、脚本错误0。发现长浮点区间文字裁切后改为4位显示，计算资产不变；正式服务未重启或调用。初次沙箱浏览器通信停滞已结束，沙箱外同一本地只读检查通过。
- 真实样本来源全部哈希核验，通过reuse-receipt仅复制result/samples及来源manifest/resolved引用并重建报告；calculation_calls=0、model_calls=0。源目录data/research_lab/baseline-20261116原始文件未覆盖，result/samples哈希与上轮相同。

当前新版报告：项目_tmp/research-lab/l1a-closeout/receipt-fe3ddc1d2da29319058b/published/report.html。早期receipt-660f8c90620405f8b579是本轮数字排版前回执，保留历史不覆盖；当前目录名同时包含来源manifest和报告代码版本。浏览器截图/回执：_tmp/research-lab/l1a-report-1440.png、l1a-report-390.png、report-check.json。临时播放器未触碰。

## 未宣称完成

父进程崩溃可能留execution.lock及非终态attempt；程序不偷锁、不自动恢复、不伪造成功。需核实原进程退出后显式处理，不增加读接口修复。进程崩溃、断电、强制内存耗尽、磁盘配额耗尽及跨进程取消竞争尚未完整实测；不以Windows普通子进程作为不可信自由代码沙箱。发布后但成功manifest写入前崩溃的孤立目录不得当成功读取。

当前环境版本清单用于追溯，不等于已经生成全环境可移植安装锁文件。此次区间方法/块长统计覆盖率、独立验证、长期运行、通用研究方法仍不在L1a完成范围。后端固定维护闭环按本轮范围收口；之后进入L1b前应冻结对话/计划确认合同及模型存储边界，不重算本轮真实成功样本。
