# owner完整来源：同次证明去重

2026-11-27。状态：**域九新增/运输八新增与原十三票DAG只读联验通过；本片完成，未完成其它协作缺口**。证据见[施工历史§55.82–84](../2026-11-21-research-lab-construction-sop.md)。域新红5.45秒：七真实保存step、单次_input_parts重建64次/七唯一step。运输新红session42658 exit1、64.47秒：七步实际Provider/ModelAccess返回，最后单次proof owner paid lookup64/七唯一票，全部槽lookup320；改后七/七及总35，字段/paid/当前准入判据不变。原现场根_tmp/owner-scope-memo-domain-red及sop-p4-owner-paid-proof-red保留。不改变[owner-stage合同](2026-11-27-research-lab-owner-stage-work-cut.md)或[本人补正合同](2026-11-27-research-lab-owner-step-rejection-cut.md)。此为平台证明算法修正，固定长链不是研究团队真实思考/进展。

## 1. 已证问题与保留判据

root隔离合成journal仅建一次，七个固定合法progress；单次最后scope验证随step增长调用数1/2/4/8/16/32/64，唯一step仅1..7。_input_parts逐一重建全部先前accepted，而每一前步再次重建其全部祖先。运输同样逐原点重建paid闭包，visiting只拒当前路径环，不能去除已成功验证的共享祖先。运输指数重复目前仍是代码判断，须新增actualpaid计数红实测，不借域证据冒充。

不能加最大步骤/模型调用/轮次/token/费用来规避。不能跳过历史祖先、完整scope、实际paid raw/wire、阶段/材料许可或未来消息检查。保原packet/schema/ticket/账本/判据不变，仅同一次证明内复用已证成功的共享祖先。失败和未完成节点不入memo；错误仍由原路径抛出。先查visiting再查成功memo，环不能借命中绕过。

## 2. 域层边界

public require_input_scope每次新建私有dict；prepare/历史scope重建也各有本次独占上下文。内部具体递归核函数及_input_parts显式共享dict，不加入全局cache/@cache/provider成员，不新增队列/配置/泛化框架。外部正常调用不接受任意预填memo来冒充证明。

memo必须区分version/owner_work_id/step_binding和确切原packet；同binding不同内容不可直接命中。进入当前路径仍先拒环。仅确切保存step、历史prefix父链/repair_context、当前business原件、原terminal、所有accepted/rejected/helper输入及materials/versions/origins逐项等于packet、context_binding成立后保存成功scope。返回值不得让caller修改memo的原件；保存/返回采用独立投影或必要deepcopy。

具体内部接口冻结为`_require_input_scope(db,version,packet,*,memo,visiting)`及`_require_step(db,version,packet,*,current,scope_memo,visiting)`；public require_input_scope/require_step都不接外部memo，每次创建新dict后调用对应私核。_input_parts内部递归传同scope memo；prepare draft也是同次新dict。memo value保存deepcopy(exactpacket)/deepcopy(verifiedscope)，每个命中先核确切packet内容。_require_step身份和current准入每次执行，仅其历史scope部分共享，避免transport先require_step再scope时重复全闭包。A仅在自己当前snapshot内调用这些具体私核，不跨操作携带。

历史源完整性证明与current=True的准入分开：不缓存current阶段、project closure、最新权限或发送guard。一次操作结束即丢dict；另一次调用即使同packet也重新验证。内部transport确需共享域scope时，只在它自己的新建只读snapshot内调用具体私有核函数及本次dict；不得从旧snapshot带入。

public入口若db已有事务则使用其snapshot、绝不提交/回滚caller事务；若没有事务，仅自持BEGIN读取，finally rollback释放。prepare沿既有BEGIN IMMEDIATE不另建事务。private核要求调用链已有本次实际snapshot，不能同dict跨事务或跨db重用。这里只读review snapshot，绝不声称它同时固定另一个ModelAccess ledger连接。

新增域回归应计数真正_input_parts/真实历史证明执行次数，不能仅因把递归函数改名导致公开函数调用变少就称优化。复用同一保存七步journal或新独占fixture，结果逐值等于原scope；各唯一step至多一次实质验证。另验共享DAG不是环、真环仍拒、返回值修改不污染后续、新入口修改packet/原源仍拒、失败后真实纠正可重新证明。不能重跑旧正常成功链充数。

## 3. 运输层边界

每个顶层owner证明、known读回、_projected及实际before_send guard都新建本次dict，沿具体_owner_work_projection/_owner_known_step_paid/_owner_step_paid与必要helper原点证明显式传。不得在Provider self或跨请求保留；每次before_send重新核当前条件。

成功key含project/version/chain/owner_work_id/step_binding，原packet始终来自确切known结果。完整原scope、原wire、实际ModelAccess returned raw和producer/wire_hash全部通过后才保存known六字段。accepted八字段另严格核，不把rejected/no_progress伪装成功。owner_rejection仍只接立即前已知rejected，unknown没有成功结果也不能缓存。helper在多个祖先中出现时可共享原owner成功证明，但自己的实际paid回件/原点和完整范围仍须成立。

新增红由A用原owner_scenario实际Provider/ModelAccess创建七个固定progress并收件；只统计最后第七receipt一次verify_owner_work_completion里的_owner_work槽实际_known_reply lookup次数及唯一票数，目标7次/7票。统计真实lookup，不能把memo命中入口也算实质证明；原activation其它槽另记。当前预计64/7，必须实际终态确认。修后只验该新红和必要新守卫，不重旧十三票正常或八恢复。

必要新守卫覆盖失败不缓存、路径环、同次共享祖先、跨proof材料/许可变化及原known raw变化仍拒。测试hook不能在生产偷换许可或账本；全为隔离工程故障。技术证明的缓存不改变研究价值判断或调用授权。

C复核新增明确反例：同proof先真packet成功再以同binding改materials/repair_context必须拒；命中key仍在visiting必须拒；伪packet失败后同proof真packet仍可成功；caller修改返回scope嵌套origins不能污染memo；历史current=False scope成功不能取代current=True阶段准入。preflight与持锁before_send每次都须新memo，测试在preflight成功后、实际before_send前撤权限或改准入源，实际发送零。_known_reply另开ledger连接，只去重本次已验证immutable terminal原件；新proof改paid raw/材料/权限各自仍须拒绝。

## 4. 分工、顺序与记录

B仅team_owner_work.py和新增domain proof测试；A仅research_role_transport.py及新增actualpaid proof测试；root负责合同/既有保存profile比较/正常入口新增衔接选择及最终验收；C保§55.81真实新facts红，性能片期间不改未来续审wire/生产。

先冻结内部函数实际接口并取得transport实红，再实施域与运输；新增接口互相通知，文件单写。只读快照范围必须明确，memo不可跨事务。所有旧成功证据承接，必要跨层检查可用同一保存known owner结果只读验证，不重发模型或重新执行已通过研究步骤。逐包追加历史，当前交接页只留状态/权限/唯一下一步。

本片不接no_progress新事实重入，不改变wire合同，不重跑水位计，不增加第七研究题，不授予研究计算/用户批准或结项。新增正式模型/token/费用/研究计算零；实际耗时仅工程观测。整体角色协作闭环未完成。
