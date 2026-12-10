import { useEffect, useState } from 'react';
import { List, Sparkles } from 'lucide-react';
import {
  fetchStandardTargetImpacts,
  fetchSharedImpacts,
  type StandardTargetImpacts as TargetData,
  type SharedImpacts,
  type ThemeSummary,
} from '../api/client';
import { SharedImpactList } from './StandardImpactList';
import { NavigationImpactList } from './NavigationImpactList';
import { SignalBeamFlow } from './domain/SignalBeamFlow';
import { TextObservationDate, useTextObservationDate } from './TextObservationDate';
import { FluidTabs } from './ui';

type ImpactViewMode = 'beam' | 'list';

export function StandardTargetImpacts({
  targetType,
  targetId,
  domainId,
  asOf: suppliedAsOf,
  themes,
  onPickStock,
}: {
  targetType: 'domain' | 'theme' | 'stock';
  targetId: string;
  domainId?: string;
  asOf?: string;
  themes?: ThemeSummary[];
  onPickStock?: (stockCode: string) => void;
}) {
  const { date: asOf, setDate } = useTextObservationDate(suppliedAsOf);
  const [data, setData] = useState<TargetData | null>(null);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [viewMode, setViewMode] = useState<ImpactViewMode>(
    targetType === 'stock' ? 'list' : 'beam',
  );

  useEffect(() => {
    let active = true;
    setData(null);
    setError('');
    if (asOf) {
      fetchStandardTargetImpacts(targetType, targetId, asOf, domainId).then(
        (value) => {
          if (active) setData(value);
        },
        (reason) => {
          if (active) setError(String(reason));
        },
      );
    }
    return () => {
      active = false;
    };
  }, [targetType, targetId, domainId, asOf]);

  const matchingObjects = (data?.objects || []).filter((object) =>
    `${object.object_name || object.object_id} ${object.items
      .map((item) => `${item.title} ${item.groups.map((group) => group.path).join(' ')}`)
      .join(' ')}`
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  );

  const supportsBeam = targetType === 'domain' || targetType === 'theme';

  return (
    <section className="standard-object-impacts space-y-3" aria-label="标准对象文本影响">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h4 className="m-0 inline-block mr-2 font-semibold" style={{ color: 'var(--fg-primary)' }}>文本影响</h4>
          <small style={{ color: 'var(--fg-muted)' }}>{asOf ? `截至 ${asOf.slice(0, 10)} · ` : ''}不计入当前量化评分</small>
        </div>
        {supportsBeam && data && data.objects.length > 0 && (
          <FluidTabs<ImpactViewMode>
            options={[
              { id: 'beam', label: '光束视图', icon: <Sparkles size={13} /> },
              { id: 'list', label: '列表明细视图', icon: <List size={13} /> },
            ]}
            value={viewMode}
            onChange={setViewMode}
            ariaLabel="信号传导展示视图切换"
            layoutId={`impact-view-mode-${targetType}-${targetId}`}
          />
        )}
      </div>

      {suppliedAsOf === undefined && <TextObservationDate value={asOf} onChange={setDate} />}

      {!asOf ? (
        <p>请选择观察日期。</p>
      ) : error ? (
        <p role="alert">读取失败：{error}</p>
      ) : !data ? (
        <p role="status">正在读取…</p>
      ) : (
        <>
          {data.has_eod_only_items && (
            <p className="quality-coverage-note" role="note">
              {data.time_scope_notice || '仅日级/盘后研究口径，不用于盘中时序'}
            </p>
          )}
          {data.unresolved.length > 0 && (
            <details>
              <summary>部分对象未就绪 · {data.unresolved.length}</summary>
              {data.unresolved.map((item, index) => (
                <p key={index}>
                  {item.node_id || item.symbol || item.domain_id}：
                  {item.status === 'stale'
                    ? '绑定已过期'
                    : item.status === 'security_identity_unavailable'
                      ? '证券主表尚未提供唯一市场身份'
                      : '尚未绑定标准对象'}
                </p>
              ))}
            </details>
          )}
          {!data.objects.length && <p>当前范围暂无可用的标准对象影响。</p>}

          {supportsBeam && viewMode === 'beam' && data.objects.length > 0 ? (
            <SignalBeamFlow
              domainId={domainId || (targetType === 'domain' ? targetId : undefined)}
              objects={matchingObjects}
              themes={themes}
              hasEodOnly={data.has_eod_only_items}
              timeScopeNotice={data.time_scope_notice}
              onPickStock={onPickStock}
            />
          ) : (
            <>
              {data.objects.length > 1 && (
                <label className="impact-object-filter">
                  筛选文本对象
                  <input
                    type="search"
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                    placeholder="对象名称或影响内容"
                  />
                </label>
              )}
              {data.objects.length > 0 && !matchingObjects.length && <p>没有符合筛选条件的对象。</p>}
              <NavigationImpactList objects={matchingObjects} asOf={data.as_of} />
            </>
          )}
        </>
      )}
    </section>
  );
}

export function SharedMarketImpacts({ asOf: suppliedAsOf }: { asOf?: string }) {
  const { date: asOf, setDate } = useTextObservationDate(suppliedAsOf);
  const [data, setData] = useState<SharedImpacts | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    setData(null);
    setError('');
    if (asOf) {
      fetchSharedImpacts(asOf).then(
        (value) => {
          if (active) setData(value);
        },
        (reason) => {
          if (active) setError(String(reason));
        },
      );
    }
    return () => {
      active = false;
    };
  }, [asOf]);
  return (
    <section className="standard-object-impacts" aria-label="共享市场文本观察">
      {suppliedAsOf === undefined && <TextObservationDate value={asOf} onChange={setDate} />}
      {data ? (
        <SharedImpactList data={data} />
      ) : (
        <>
          <h4>市场与宏观影响</h4>
          <p role={error ? 'alert' : 'status'}>
            {!asOf ? '请选择观察日期。' : error ? `读取失败：${error}` : '正在读取…'}
          </p>
        </>
      )}
    </section>
  );
}
