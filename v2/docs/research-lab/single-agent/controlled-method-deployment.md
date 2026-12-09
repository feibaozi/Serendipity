# 本地受控运行环境部署方案（已批准，部署及最小链已完成）

依据[包0基线](controlled-method-progress.md)。用户现已明确允许安装并启用Docker Desktop／WSL2、程序及镜像优先D盘、不自动重启，撤销此前“暂不安装”。此页是已批准的具体方案，实际完成情况以施工记录为准；不能据批准推定引擎或隔离已验。

## 拟实施内容

1. 从[Docker官方Windows安装页](https://docs.docker.com/desktop/setup/install/windows-install/)取得当前签名的x86_64 Docker Desktop安装器，校验数字签名与发布版本；使用WSL2 Linux容器后端。Windows家庭版不走Windows容器／Hyper-V后端。
2. 安装程序放项目根 `_tmp/single-agent-controlled-method/`。程序拟安装在 `D:\Applications\Docker`，Linux镜像／容器虚拟盘拟放 `D:\SerendipityRuntime\Docker`，避免挤满C盘；安装器参数以实际版本官方支持项为准。不迁移或删除任何已有Docker盘、WSL发行版或其他应用数据。
3. 允许安装器注册必要服务、WSL2后端和命名管道，启用／更新缺少的WSL所需组件。若系统要求重启，停止并告知，不代用户重启电脑或修改BIOS。现有wsl.exe与WSL服务存在，是否需要更新由版本与实际引擎检查决定，不先全量重装。
4. 首次许可／订阅资格由真实用户确认。个人／小企业／组织使用资格按[Docker订阅条款](https://docs.docker.com/subscription/desktop-license/)核对；本方案不推定用户组织资格，也不代点协议。若协议必须交互，给用户准确操作入口，等待完成。
5. 启动Docker Desktop后验证Linux引擎，保持仅本机命名管道接入，不开放TCP Docker API。引擎socket／管道只供应用进程管理，绝不传给Agent容器。
6. 在项目虚拟环境加入官方Docker Python SDK，在 `v2/backend/research-runtime/` 构建固定Linux研究镜像；不改系统Python，不恢复多Agent。镜像通过审核软件源拉取Python基础镜像和pandas／NumPy／PyArrow／SciPy；研究容器运行时无网络。

## 资源与磁盘

检查时D盘约138GiB可用、C盘约24GiB可用。拟先为镜像和虚拟盘保留20GiB预算，安装与构建前后实测增量；运行磁盘位置确认在D盘后再构建镜像。不把20GiB误称Docker VHD硬配额；若发行版／引擎不能落实目标目录或需额外空间，先报告，不默默落回C盘。

首个合成实例初始配置2CPU／2GiB内存、120秒／命令、128进程；工作区768MiB与临时区128MiB采用Docker管理的限容量tmpfs卷；SDK写卷内存可能计入daemon，保守另加到进程2GiB之外，总约2.875GiB加开销；单次捕获输出8MiB。实际运行后据主机与任务调整，不作为算法／样例行列数限制，不限制模型调用。正式实例预算另按可审计划与当时资源确定，不能把合成预算直接当研究规模上限。

不自动修改全局 `.wslconfig`，不限制其他WSL工作；容器级资源首先生效。实例禁网、非root、只读根文件系统、无capabilities、no-new-privileges、无宿主目录／设备／socket。正式数据仅用平台私有只读副本，不挂QDC源目录进开发沙箱。

## 验证与清理

安装后先跑包1工程合成探针：科学库导入、文件写读、实际Python、网络／宿主不可访问、时间／内存／磁盘／输出限制和正常SDK入口。只有这些实际通过才认定环境可用。清理本阶段测试容器和可再生产物；不运行全局Docker prune、不删其他镜像、WSL发行版、模型缓存或源库。

**当前授权：** 安装和必要组件启用已批准，不再重复请示。首次许可适用性及必须本人操作的系统UAC仍按实际交互处理，不代接受协议、不自动重启；正式研究计算仍须具体计划获批并明确启动。
