# 研究审阅长读与工作器提交锁修正

2026-11-28。承接施工历史55.142，正常强链78318的原现场保留。

## 现场与目标

九张模型票均returned，新helper仅dispatch未发送。工作器在round.begin事务提交报database is locked。断言时job曾needs_reconciliation，进程退出后实际job为running/begin，不能写成永久拒停。原lead最后一张returned尚未intake。C保存全票、锁栈和DB指纹。离线同一ro snapshot读栈耗时2.441秒，其中pending_owner_terminals为2.432秒，原运行争锁区间未计时，不能用该数字反推原持锁时长。

目标是长只读证明保一致快照，并发真实writer仍能提交，原票回件照常接回。权限、字段、Source、旧raw和原授权均保原件。

## 冻结最小方案

使用现stdlib SQLite Connection.backup生成独立内存快照。specialist_rounds.read_snapshot(path)仅负责新owned只读连接，路径来自现project context。源mode=ro，不开启长BEGIN，复制完成立即关闭源。目标设query_only=ON并BEGIN后运行现严格getter，退出关闭。复制保表、数据和隐式rowid，历史prefix/app时间序核仍有效。复制期间可能等待writer，不能声称绝不等待或跨多数据库原子。

原owner._read_snapshot继续用于既有连接及写事务中的本次未提交应用，不能用backup替换。旧数据库不改journal_mode，不migration，不加兼容分支，不延长busy_timeout掩盖锁。

当前SQLite为3.50.4。WAL模式需另外处理该版本未包含WAL-reset修复的运行时边界，此片采用标准backup接口。依据[SQLite WAL官方文档](https://sqlite.org/wal.html#the_wal_reset_bug)和[Python sqlite3 backup文档](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup)。

## 施工归属与顺序

B单写specialist_rounds helper和新增定向锁测试。先用真实旧ro BEGIN与并发writer离线复现提交争锁，工程barrier仅固定时点，不模拟模型异常。再验helper长读期间writer可提交、原快照保持旧状态、新快照可见新状态、隐式rowid一致、快照拒写、原文件权限/模式保留。该机制测试不冒研究自然解阻。

root单写round.panel ownedRO首入口及worker._wake_tickets实际长期RO边界，使用同helper，不改事务内写路径。C轮询采用相同生产read_snapshot，不能只修夹具。A只读核原九票、未发helper、当前TTL与正常恢复入口，不改授权或重发票。

helper首绿后补正常panel并发读写增量，再核原场恢复。若当前许可已过期，保原scene和已returned原票，按真实授权层处理，不能改TTL或伪审批。transport其他ownedRO证明连接按实际profile分片核，不批量替换全部连接。source/parent memo为独立后续增量，不能与本锁修混成同一结论。
