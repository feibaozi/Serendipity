# M2准入与只读指标目录验收（2026-11-17）

范围：仅新增代码/消费者定向验收，使用合成资料和已有成功回执；无模型、真实重算、正式登记/批准/启动、新闻路由修改或服务重启。外发保持关闭。

## 实现

- admission.py：三项指标、两项固定方法目录，登记/指标窗口/方法结构准入分开；MethodAdmission绑定来源/诊断/能力/范围hash。实际有效观测保持未知，GET不计算。
- 数据登记与来源沿用：新预览ready_for_registration，不再以26日决定can_confirm；保留现有完整五字段、原行质量及来源/单位/复权/许可检查。旧facts.quality_ready不改成跨方法资格。
- 关联编译/计划/执行统一26日；描述仅21日结构准入，执行不可用，未放开worker。新关联spec冻结定义引用及联合样本口径，随计划/resolved保存。
- 两个目录GET及数据详情投影只读。旧报告/成功产物引用指向真实hash与列/JSON pointer，旧未冻结定义保持null，统计量不冒充通用指标。
- 页面分开展示登记、指标结构与方法状态；不匹配方法目录版本时明确阻断，无旧接口回退。正式服务尚未加载新版本，不冒称正式联合验收完成。

## 验收

| 检查 | 结果 |
|---|---|
| 20/21/25/26日合成登记/来源沿用 | 全部可按来源/质量登记；描述从21日、关联从26日通过结构准入 |
| 未确认/未许可/单位或复权未知 | 受控登记与方法准入阻断 |
| 未知方法、hash/绑定变化 | 拒绝，不修复 |
| 缺诊断/能力 | 如实待检查，不扫描生成 |
| GET纯只读 | 禁止profile/计算/初始化/写入的守卫下通过；不存在workspace不创建 |
| 新关联spec | 定义引用和样本口径冻结；被篡改拒绝 |
| 旧产物引用 | hash/列/pointer一致，旧定义不补签，历史/成功回执保持可读 |
| 前端 | 构建通过；1440/390px隔离页面16次GET、零POST/外网/正式服务访问，无横向溢出或页面异常；版本不匹配阻断 |

最终15项新增M2测试＋120项受修改消费者定向回归，**135 passed，26.05s**，见[tests.xml](tests.xml)。首轮新模块缺失红测；第二轮指标能力/引用接口缺失红测；定义冻结先观察KeyError再实现。旧测试仍期待旧状态名已按新合同更新；未放宽准入以让测试通过。页面初次切换未等详情更新导致过早断言，修正等待后通过，未改业务。

```powershell
C:/veighna_studio/python.exe -B -X utf8 -m pytest v2/backend/tests/test_research_lab_method_admission.py v2/backend/tests/test_research_lab_data_registration.py v2/backend/tests/test_research_lab_data_catalogue.py v2/backend/tests/test_research_lab_controlled_registration.py v2/backend/tests/test_research_lab_source_reuse.py v2/backend/tests/test_research_lab_understanding_v2.py v2/backend/tests/test_research_lab_planning.py v2/backend/tests/test_research_lab_live_result.py v2/backend/tests/test_research_lab_history_assets.py v2/backend/tests/test_research_lab_u3_plan.py -q -p no:cacheprovider --basetemp=_tmp/research-lab/metrics-m2-pytest --junitxml=v2/docs/audits/2026-11-17-research-lab-metrics-m2/tests.xml
```

前端`npm.cmd run build`通过，已有大chunk提示未作为本轮优化；pytest三条既有配置/依赖警告已记录。没有调用模型或产生模型token费用。浏览器[回执](browser.json)、[脚本](check-page.py)、[桌面](description-window-1440.png)、[手机](description-window-390.png)保留；脚本自起临时本机静态服务、用明确合成API响应，结束即关闭，不使用正式后台。

## 保护及后续

[protection.json](protection.json)记录前后36份正式研究文件大小/SHA256完全一致，业务主库及WAL大小/mtime一致；未连接主库、未做约40GB全库hash。临时合成副本/pytest夹具已定向清理，原模型回执、失败记录、播放器及在用预览不动。

下一步M3描述计算/报告/安全发布/读端，之后M4描述计划/人工确认/启动交接、M5收口。完整描述计划的admission冻结属于M4，不因为结构就绪而自动批准或启动。正式重启和GET/页面联合确认尚未做；执行代码变更仍使旧批准按既有守卫失效，不自动重批。
