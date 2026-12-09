# 研究实验室｜负责人本地未发送票的运输接续

状态：离线施工。仅 owner_work 的通用运输边界，不绑定 A 案或某一负责人阶段。不扩展其他角色的未知运输恢复组合。

## 现场与权限

原 A 正常 HTTP 技术 retry 已由原23440消费者领取。首 owner 票7328a5b4…/grant b76c…为unknown/local_pre_send_rejected，http/elapsed/usage为空，原消息逐字同审包7c72161c…。原25票保持，总26；原业务claim/step/ticket不变。原观察器AST精确重放会放行到原sender，当前两官方账户健康接口均HTTP200/is_available=false。用当前快照离线复现原sender的账户不可用分支可得到同ValueError类型，before_send/SDK均0；历史异常正文未记录，不能据当前健康反写历史原因。

原92007自然exit0且PID23440不存在，没有真实在途。供应方账户由用户管理，已集中请求恢复至少一个账户；不要求提交密钥。期间仅做独立离线工作，不把用户“已充值”当作服务端可用证据。

## 数据与一致性

保原26票、原grant、研究journal与负责人业务步骤。现 ModelAccess / chain_model_links 已按(grant_id,request_key)存储，允许同业务key有独立grant；不修改其主键、不重用旧grant。

新增 owner_transport_recovery 模块记录不可变技术恢复来源与一次性运输绑定。来源绑定同project/review/job/chain/round、owner work/step、业务ticket、原grant及receipt/wire指纹、当前官方route和操作者依据。只有原grant已撤销、原receipt明确local_pre_send_rejected且无返回内容/http/elapsed/usage时可接续。transport_authorized、无phase旧unknown或已返回票均拒绝；原成功票永不接续。

恢复须取得服务端新官方可用证据（至少一个已配置账户HTTP200/is_available=true），在读到原失败之后检查，记录非敏感账户标识、时间及证据摘要。客户端不得自报可用或提交凭据。仍不可用时不消费恢复来源、不建立新模型预留；不按轮询时间或代码hash自动产生新尝试。实际发送前继续原全配置账户池轮询与当场核权。

request_id同文幂等，异文拒绝；同parent grant仅一来源。新grant继续现行模型授权版本和完整材料/用途/目的地守卫。技术来源不是研究材料，不进入角色研究提示。

## 预留事务与读取

现 reservation_guard 在 reserve_model 之前；reserve_model 的容量拒绝分支会显式commit停止状态，不能在guard先消费恢复来源。重复预读capacity_reason不能作为通用原子保证（含时间变化）。因此给 ModelAccess 增加内部 reservation_writer(conn,grant)写阶段：reserve_model和receipt INSERT成功之后、原事务commit之前执行。此回调只负责同事务绑定来源到唯一后继grant；失败回滚binding/link/receipt。容量拒绝时它尚未运行，来源仍未消费。保原只读reservation_guard的位置和权限，不改预算/停止政策，不新增配置层。

transport共用一个ledger resolver，验证完整来源链后选择唯一后继尝试，供 owner known读取、immutable wire历史证明及发送守卫复用。无合法来源的多link继续拒绝。业务ticket与wire保持，旧unknown仍在原grant下，后继transport_authorized unknown继续按原票对账，不能再签发另一次尝试。

新来源是有证据的技术事件，常驻工作器按来源binding唤醒原owner步骤；不删旧wake、不手动advance、不另造研究事件、不改consumer。负责人收到模型回件后按原职责决定下一研究行动。

## 验收

先红测试。定向覆盖：错grant/wire/step/claim或任务、伪健康证据、已发未知、原成功票、同来源争抢两grant、重复请求/重启、容量拒绝不消费、writer或receipt异常回滚、后继未知不重发。健康探测和SDK回件可固定，但应标明证据等级。

正常HTTP/lifespan固定链：首次owner本地未发→服务端可用证据与恢复来源→客户端离开→原业务步骤用新grant取得回件并由负责人推进。原票/grant/研究journal前缀保持，正式批准/启动及真实模型发送0。工程源调用明确人工工程恢复；真实账户恢复、真实回件、平台接受和实际审阅必须另验，不能拿固定回件顶替。
