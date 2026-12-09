import { Activity, ArrowRight, GitBranch, History, ShieldCheck } from 'lucide-react';
import type { ReactNode } from 'react';
import { useState } from 'react';

import type { FullMarketSectorCoverage, SectorTaxonomyCrosswalkOverview } from '../api/client';

type CapabilityTone = 'ready' | 'partial' | 'blocked' | 'reference';

function statusLabel(tone: CapabilityTone) {
  return ({ ready: '可用', partial: '部分可用', blocked: '阻断', reference: '仅参考' } as Record<CapabilityTone, string>)[tone];
}

function toneClass(tone: CapabilityTone) {
  return `sector-capability-status sector-capability-status-${tone}`;
}

function countText(value: unknown, fallback = '0') {
  return typeof value === 'number' ? value.toLocaleString('zh-CN') : fallback;
}

function pctText(value: unknown) {
  return typeof value === 'number' ? `${value.toFixed(1)}%` : '-';
}

function CapabilityCard({
  icon,
  title,
  tone,
  value,
  detail,
  children,
  selected,
  onClick,
}: {
  icon: ReactNode;
  title: string;
  tone: CapabilityTone;
  value: string;
  detail: string;
  children?: ReactNode;
  selected: boolean;
  onClick: () => void;
}) {
  return (
    <button type="button" className={`sector-capability-card ${selected ? 'selected' : ''}`} onClick={onClick} aria-pressed={selected}>
      <div className="sector-capability-card-head">
        <span className="sector-capability-card-title">{icon}{title}</span>
        <span className={toneClass(tone)}>{statusLabel(tone)}</span>
      </div>
      <strong className="sector-capability-card-value">{value}</strong>
      <small className="sector-capability-card-detail">{detail}</small>
      {children}
    </button>
  );
}

function EvidenceLine({ label, value }: { label: string; value: string }) {
  return (
    <div className="sector-capability-evidence-line">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function ImpactLine({ label, value }: { label: string; value: string }) {
  return (
    <div className="sector-capability-impact-line">
      <span>{label}</span>
      <strong><ArrowRight size={13} />{value}</strong>
    </div>
  );
}

export function SectorCapabilitySummary({
  coverage,
  crosswalk,
}: {
  coverage: FullMarketSectorCoverage | null;
  crosswalk: SectorTaxonomyCrosswalkOverview | null;
}) {
  const historical = coverage?.historical_industry;
  const industry = coverage?.current_membership.by_type?.industry;
  const concept = coverage?.current_membership.by_type?.concept;
  const daily = coverage?.daily;
  const currentReady = industry?.status === 'passed' && concept?.status === 'passed' && daily?.status === 'passed';
  const currentKnown = Boolean(industry || concept || daily);
  const historyKnown = Boolean(historical?.row_count || historical?.covered_sector_count);
  const historyRange = historical
    ? `${String(historical.min_in_date ?? '-').slice(0, 10)} → ${String(historical.max_out_date ?? '-').slice(0, 10)}`
    : '尚未读取';
  const crosswalkCount = crosswalk?.stored_count ?? 0;
  const evidenceCount = crosswalk?.evidence_complete_count ?? 0;
  const [selectedKey, setSelectedKey] = useState<'history' | 'current' | 'crosswalk' | 'impact'>('history');
  const sourceContract = (crosswalk?.source_contract ?? []).map((item) => item.source_id).join(' · ') || '暂无对照来源统计';

  const evidenceContent = {
    history: {
      title: '历史行业 · SW 的证据',
      description: '这条路径只读取带起止日期的历史行业区间，不依赖当前 Choice 目录。',
      lines: [
        ['事实来源', 'tushare/index_member_all · reviewed/historical_industry_snapshot'],
        ['覆盖区间', historyKnown ? historyRange : '暂无历史区间事实'],
        ['已覆盖行业', `${countText(historical?.covered_sector_count)} 个 · ${countText(historical?.stock_count)} 只股票`],
        ['质量规则', historical?.strict_ready ? '历史来源自身可用于严格读取' : '历史区间事实不足，不能严格读取'],
      ],
      impact: ['历史回测、行业归因', historical?.strict_ready ? '继续使用 SW 历史区间' : '等待历史区间补齐'],
    },
    current: {
      title: '当前监控 · Choice 的证据',
      description: '当日监控、题材异动和当前板块页面统一使用 Choice 固定目录、点时成员和 canonical 指标。',
      lines: [
        ['事实来源', 'choice_sector_registry_v2 · choice_sector_membership_v2 · sector_daily_canonical_v2'],
        ['成员日期', coverage?.current_membership.selected_date ?? '暂无日期'],
        ['行情日期', daily?.trade_date ? String(daily.trade_date) : '暂无日期'],
        ['覆盖状态', `行业 ${pctText(industry?.coverage_pct)} · 概念 ${pctText(concept?.coverage_pct)} · 日行情 ${pctText(daily?.coverage_pct)}`],
      ],
      impact: ['领域监控、异动雷达、当前板块页', currentReady ? '当前口径可继续使用' : '只影响当前监控完整度，按缺口台账处理'],
    },
    crosswalk: {
      title: '口径对照的证据',
      description: '对照行必须经过审核并带证据引用，只用于解释和导航。',
      lines: [
        ['统计来源', sourceContract],
        ['已建立映射', `${countText(crosswalkCount)} 条`],
        ['证据完整', `${countText(evidenceCount)} 条（必须有 evidence_ref 与 review_note）`],
        ['量化资格', `严格可用 ${countText(crosswalk?.strict_eligible_count ?? 0)} 条`],
      ],
      impact: ['口径解释和页面导航', '没有审核记录时不自动猜测、不触发补数'],
    },
    impact: {
      title: '业务影响矩阵',
      description: '三条业务路径按各自的来源契约运行，不跨来源补造事实。',
      lines: [
        ['历史路径', 'SW 区间 → 历史成员、行业归因、回测'],
        ['当前路径', 'Choice 当前事实 → 领域监控、异动雷达、当前板块'],
        ['导航路径', 'Crosswalk → 解释和跳转，不进入评分或收益'],
        ['缺口处理', '源事实缺口进入修复；对照缺口保留治理待办'],
      ],
      impact: ['页面决策', '先看影响范围，再决定是否需要补数或等待来源能力'],
    },
  } as const;
  const selectedEvidence = evidenceContent[selectedKey];

  return (
    <section className="sector-capability-summary" aria-label="板块分层能力摘要">
      <div className="sector-capability-summary-heading">
        <div>
          <div className="panel-kicker">SECTOR CAPABILITY MAP</div>
          <h3>板块能力分层</h3>
          <p>历史行业、当前监控和跨体系导航分别读取各自事实层；当前板块业务统一使用 Choice，不跨来源补造事实。</p>
        </div>
        <span className="sector-capability-summary-rule"><ShieldCheck size={14} /> 口径隔离已启用</span>
      </div>
      <div className="sector-capability-card-grid">
        <CapabilityCard
          icon={<History size={16} />}
          title="历史行业 · SW"
          tone={historyKnown ? 'ready' : 'blocked'}
          value={historyKnown ? `${countText(historical?.covered_sector_count)} 个行业` : '暂无事实'}
          detail={historyKnown ? `区间 ${historyRange} · ${countText(historical?.stock_count)} 只股票` : '历史回测需要申万区间事实'}
          selected={selectedKey === 'history'}
          onClick={() => setSelectedKey('history')}
        >
          <span className="sector-capability-card-note">用于历史成员、行业归因和回测</span>
        </CapabilityCard>
        <CapabilityCard
          icon={<Activity size={16} />}
          title="当前监控 · Choice"
          tone={!currentKnown ? 'blocked' : currentReady ? 'ready' : 'partial'}
          value={currentKnown ? `行业 ${countText(industry?.covered_sector_count)}/${countText(industry?.expected_sector_count)} · 概念 ${countText(concept?.covered_sector_count)}/${countText(concept?.expected_sector_count)}` : '暂无事实'}
          detail={currentKnown ? `板块日行情 ${pctText(daily?.coverage_pct)} · ${coverage?.as_of_date ?? '日期未知'}` : '当前监控需要 Choice 目录、成员和 canonical 指标'}
          selected={selectedKey === 'current'}
          onClick={() => setSelectedKey('current')}
        >
          <span className="sector-capability-card-note">用于领域监控、异动雷达和当前页面</span>
        </CapabilityCard>
        <CapabilityCard
          icon={<GitBranch size={16} />}
          title="口径对照"
          tone="reference"
          value={`${countText(crosswalkCount)} 条已审核`}
          detail={`证据完整 ${countText(evidenceCount)} · 严格可用 ${countText(crosswalk?.strict_eligible_count ?? 0)}`}
          selected={selectedKey === 'crosswalk'}
          onClick={() => setSelectedKey('crosswalk')}
        >
          <span className="sector-capability-card-note">仅用于解释和导航，不参与量化</span>
        </CapabilityCard>
        <CapabilityCard
          icon={<ShieldCheck size={16} />}
          title="业务影响"
          tone="ready"
          value="三条路径已分开"
          detail="历史回测看 SW · 当前监控看 Choice · 对照层只读"
          selected={selectedKey === 'impact'}
          onClick={() => setSelectedKey('impact')}
        >
          <span className="sector-capability-card-note">缺口只影响对应路径，不跨口径补造</span>
        </CapabilityCard>
      </div>
      <div className="sector-capability-evidence">
        <div className="sector-capability-evidence-head">
          <div>
            <span className="panel-kicker">READ-ONLY EVIDENCE</span>
            <h4>{selectedEvidence.title}</h4>
            <p>{selectedEvidence.description}</p>
          </div>
          <span className="sector-capability-evidence-badge">来源可解释</span>
        </div>
        <div className="sector-capability-evidence-grid">
          <div>{selectedEvidence.lines.map(([label, value]) => <EvidenceLine key={label} label={label} value={value} />)}</div>
          <div className="sector-capability-impact-list">
            <span className="sector-capability-impact-title">影响与动作</span>
            <ImpactLine label={selectedEvidence.impact[0]} value={selectedEvidence.impact[1]} />
          </div>
        </div>
      </div>
    </section>
  );
}
