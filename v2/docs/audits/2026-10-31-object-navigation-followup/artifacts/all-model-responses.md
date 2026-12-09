# 本次定向简卡与12篇导航的全部模型回答

隔离实验；没有覆盖历史成功结果。结构通过不等于语义全部通过。

## card-p2

```json
{"cards":[{"id":"P2","definition":"深交所主板上市公司（002463.SZ），登记地区为江苏，登记行业为元器件。","business":["主营业务为印制电路板（PCB）的研发、生产和销售。","经营范围列示的自产产品包括单面、双面及多层电路板、高密度互连积层板（HDI）、电路板组装产品、电子设备使用的连接线和连接器等；并销售自产产品。","经营范围列示从事与本企业生产同类和相关产品的批发、进出口业务。","提供公司产品售后维修及技术服务。"],"limits":["产品与业务范围部分来自经营范围登记，未核验各产品实际量产、收入占比及客户用途。","经营范围登记还包括普通货物道路运输、工业机器人制造、工业机器人销售和住房租赁；未核验其实际经营。","定义依据股票基本登记信息，未提供更细股权或控制关系信息。"],"refs":["claim_8ef7bd9b93dfa1cf100cc7fa14cbff6d9787fd770327f7e0917b7329d247caa1","claim_1aa63e056889ab96f00a17b5d30069e13ca24497ae51a6eab93b6a543d57680d","claim_f041acb24b9aa4a54d0e42e94b48d51de2dc83757b1bf72a6e10e13cc9b0c03b","claim_ca148a6d990f6b2134fe1cd7a087889e4e7f3c5c4ab3b4257bd4daf80f72b5bf","claim_312fa9adbbae04865dad2c0b10c44b0a82e5185cc3c96637872911806953bd40"]}]}
```

## nav-api_approval

```json
{"groups":[{"direction":"positive","path":"非奈利酮化学原料药上市批准→控股孙公司取得原料药注册/生产资质并丰富产品储备→原料药与中间体制造环节新增品种与行业关注度提升","condition":"该批准仅针对非奈利酮原料药，实际商业化生产、销售放量及对行业整体的业绩贡献仍待兑现","sources":["S1","S2"],"objects":["O1"]}],"excluded":["O2","O3","O4","O5","O6","O7","O8"],"unknown":[]}
```

## nav-auto_equity

```json
{"groups":[],"excluded":["O2","O3","O4","O5","O6","O7","O8"],"unknown":["O1"]}
```

## nav-contract

```json
{"groups":[{"direction":"positive","path":"科思科技签署1.6亿元AI大模型高算力服务器销售合同→整机交付与2026年业绩预期→AI服务器整机产品需求/供给信号偏积极","condition":"以合同顺利履行且预付款到账后45日交货为前提；不表示其他整机厂商获得订单。","sources":["S1","S2","S3","S4"],"objects":["O1"]},{"direction":"positive","path":"AI服务器整机订单→整机集成加速芯片与存储部件→AI加速芯片/企业级SSD需求传导","condition":"限于该合同整机配置含相关部件；具体芯片与SSD型号、供应商和用量未披露。","sources":["S1","S2","S3"],"objects":["O2","O5"]},{"direction":"positive","path":"AI服务器整机交付部署→机柜承载与UPS供电配置需求→机柜与机架、UPS不间断电源环节","condition":"限于数据中心部署场景；合同未披露机柜与UPS采购，具体项目与订单未核实。","sources":["S1","S2","S3"],"objects":["O6","O7"]},{"direction":"positive","path":"AI服务器整机订单→数据中心供电/UPS配置需求→科士达UPS与数据中心关键基础设施业务范围相关","condition":"以数据中心部署场景和业务范围关联为限；数据中心电源收入占比未核实，不表示订单或供货关系。","sources":["S1","S2"],"objects":["O8"]},{"direction":"positive","path":"AI大模型高算力服务器整机→高功率密度机房温控/液冷需求→英维克机房温控与液冷业务范围相关","condition":"以公司披露机房温控/液冷业务范围为限；本次合同未披露液冷配置或温控采购，相关收入占比未核实。","sources":["S1","S2"],"objects":["O3"]},{"direction":"positive","path":"科思科技AI服务器销售合同→AI服务器整机板块需求预期与题材关注→中科曙光服务器业务可能受情绪传导","condition":"仅题材情绪与业务范围关联；不表示中科曙光获得订单或业绩变化。","sources":["S1","S2"],"objects":["O4"]}],"excluded":[],"unknown":[]}
```

## nav-control

```json
{"groups":[{"direction":"positive","path":"北斗导航辅助驾驶系统在秋耕农机作业中应用→北斗/GPS卫星导航终端及模块的下游应用场景拓展或题材关注→经营范围含北斗/GPS终端及模块的公司可能获得业务或题材关联预期","condition":"若公司实际开展北斗/GPS卫星导航终端及模块业务并涉及农机导航相关场景；仅登记经营范围不构成实际经营或参与本次事件，不据此认定订单或收入","sources":["S6"],"objects":["O1"]}],"excluded":["O2","O3","O4","O5","O6","O7","O8"],"unknown":[]}
```

## nav-denial

```json
{"groups":[],"excluded":["O3","O4","O5","O6","O7","O8"],"unknown":["O1","O2"]}
```

## nav-drug_license

```json
{"groups":[{"direction":"positive","path":"创新药对外许可授权→获得首付款、里程碑付款、特许权使用费及合作方股权→创新药研发成果海外变现与研发回报预期提升","condition":"许可协议生效并按约定推进；后续开发成功及销售达成是里程碑付款和特许权使用费实现的前提；单笔授权不代表行业整体兑现","sources":["S1"],"objects":["O1"]}],"excluded":["O2","O3","O4","O5","O6","O7","O8"],"unknown":[]}
```

## nav-macro_yield

```json
{"groups":[{"direction":"negative","path":"美债30年期收益率升破5.7%→无风险利率与股权风险溢价重定价→成长型制造与研发型资产估值承压","condition":"若利率高位持续、风险溢价不下降且盈利预期未显著上修","sources":["S1","S2"],"objects":["O4","O5","O7","O8"]},{"direction":"negative","path":"美债30年期收益率上升→项目外部融资成本上升→光伏电站与储能项目开发运营的IRR和扩张节奏承压","condition":"若项目依赖外部债务融资且美债利率向项目融资成本传导","sources":["S1","S2"],"objects":["O3","O7"]},{"direction":"uncertain","path":"美债30年期收益率上升→美元汇率与全球工业需求预期变化→铜价及铜冶炼环节盈利方向不确定","condition":"若美元走强或全球需求走弱则偏负；若收益率上升主要反映增长韧性与需求改善则偏正","sources":["S1","S2"],"objects":["O1"]}],"excluded":["O6"],"unknown":["O2"]}
```

## nav-market

```json
{"groups":[{"direction":"negative","path":"算力硬件板块（CPO、PCB、半导体等）延续回调、创业板算力基础设施指数下跌→算力硬件及基础设施相关公司/产品题材风险偏好下降→相关标的关注度或估值情绪可能承压，产品技术体现为题材热度可能下降","condition":"板块回调情绪传导；不证明各对象基本面变化；产品技术无直接证券价格；具体算力相关收入占比、ETF成分及权重未核验","sources":["S1","S2","S3"],"objects":["O1","O2","O3","O4","O5","O6","O7","O8"]},{"direction":"positive","path":"创业板算力ETF逆势获5100万份净申购→算力主题资金流入/情绪支撑→相关创业板算力基础设施标的可能获资金关注","condition":"仅当对象属于该ETF成分或主题资金外溢；成分、权重与申购持续性未核实；不保证股价上涨","sources":["S1","S2","S4"],"objects":["O6"]}],"excluded":[],"unknown":[]}
```

## nav-mixed

```json
{"groups":[{"direction":"positive","path":"AI算力爆发→AI服务器整机需求增加→整机产品及整机厂商可能受益","condition":"AI算力投资持续且整机需求可传导；不含具体客户、订单与出货量。","sources":["S4"],"objects":["O1","O3"]},{"direction":"positive","path":"AI算力爆发→AI服务器整机需求增加→高多层PCB需求增加→PCB厂商可能受益","condition":"限于高多层PCB且AI服务器需求传导；不含封装基板、连接器或具体客户订单。","sources":["S4"],"objects":["O2","O7"]},{"direction":"positive","path":"AI算力爆发→AI服务器整机需求增加→高端处理器与企业级SSD等关键部件需求增加→相关厂商或产品可能受益","condition":"限于AI服务器用高端处理器与企业级SSD；不含具体客户、价格与出货量。","sources":["S4"],"objects":["O4","O5"]}],"excluded":[],"unknown":["O6","O8"]}
```

## nav-pv_policy

```json
{
  "groups": [
    {
      "direction": "positive",
      "path": "光伏“反内卷”制度化与行业库存去化→低价竞争趋缓、供需边际改善→晶硅电池片及头部电池片生产企业盈利预期修复",
      "condition": "以价格倡议实际执行、终端需求不出现大幅萎缩为前提；不证明对象新增订单或利润兑现；钧达股份适用性限于其已披露的TOPCon等电池业务，不把技术储备视为已量产。",
      "sources": ["S2"],
      "objects": ["O3", "O5"]
    },
    {
      "direction": "negative",
      "path": "反内卷推动光伏产品售价不低于完全成本→组件价格上行→光伏电站开发建设成本增加→项目收益率承压",
      "condition": "以价格承诺导致组件成交价实际上行为前提；若电站可通过电价或补贴转移成本则不适用；不适用于已锁定价格的存量项目。",
      "sources": ["S2"],
      "objects": ["O1"]
    },
    {
      "direction": "negative",
      "path": "暂缓新建动力电池与储能电池项目→电池产能扩张放缓→磷酸铁锂正极材料与锂电铜箔的新增需求增速受限",
      "condition": "针对新增电池产能对应的材料需求；不影响存量产能和更新需求；年底产能利用率考核结果和后续建设资格决定持续时间；不证明具体公司订单减少；嘉元科技影响限于其锂电铜箔相关业务。",
      "sources": ["S2"],
      "objects": ["O4", "O6"]
    }
  ],
  "excluded": ["O7", "O8"],
  "unknown": ["O2"]
}
```

## nav-remote

```json
{"groups":[{"direction":"positive","path":"封测年会聚焦先进封装技术交流→提升先进封装产业关注度与需求预期→先进封装（CoWoS）题材情绪可能升温","condition":"仅会议交流，无具体订单、产能或客户信息；若后续无产业化进展，传导减弱","sources":["S1","S2","S3"],"objects":["O2"]},{"direction":"positive","path":"封测年会设先进封装议题且芯片设计企业参会→AI加速芯片先进封装需求受关注→AI加速芯片产业链关注度可能提升","condition":"参会不等同于AI加速芯片订单；需AI芯片封装需求或产品进展验证","sources":["S1","S2","S3"],"objects":["O4"]},{"direction":"positive","path":"先进封装技术交流升温→封测产线升级或扩产预期→洁净室与机电总包需求可能增加","condition":"需封测厂资本开支或扩产项目落地；会议本身不构成工程订单","sources":["S1","S2","S3"],"objects":["O6","O8"]}],"excluded":["O5"],"unknown":["O1","O3","O7"]}
```

## nav-unchanged_business

```json
{"groups":[{"direction":"positive","path":"AI算力产业链及PCB行业关注度提升→PCB板块交易活跃与题材关注传导→沪电股份等PCB厂商及高多层PCB产品受市场关注","condition":"板块关注度持续、风险偏好不回落；相关公司AI服务器PCB订单和收入贡献仍需公告验证，若关注退潮则传导减弱","sources":["S1","S2"],"objects":["O2","O3"]},{"direction":"positive","path":"AI算力产业链关注度提升→服务器/高性能计算硬件需求预期→服务器整机及配套散热、电磁屏蔽材料器件环节受关注","condition":"AI算力资本开支或服务器采购落地并带来实际订单；若仅停留在题材关注，则对经营影响有限","sources":["S1"],"objects":["O1","O4"]}],"excluded":["O6","O7","O8"],"unknown":["O5"]}
```
