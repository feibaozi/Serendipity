import { useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, Plus, Search, Trash2 } from 'lucide-react';
import { searchStockBasic, type StockExposureTier, type StockExposureWeightEntry } from '../api/client';

interface EditableSupplyData {
  supply_gap_pct?: number;
  expansion_cycle_months?: number;
  price_change_6m?: number;
  domestic_substitution_rate?: number;
  [key: string]: unknown;
}

interface EditableChainNode {
  id: string;
  name: string;
  parent?: string | null;
  description?: string;
  mapping_scope?: string;
  evidence_status?: string;
  stocks?: { a_share?: string[]; overseas?: string[]; [key: string]: unknown };
  a_share_tickers?: string[];
  stock_weights?: Record<string, StockExposureWeightEntry>;
  supply_data?: EditableSupplyData;
  [key: string]: unknown;
}

interface EditableChainLayer {
  layer: number;
  name: string;
  nodes: EditableChainNode[];
  [key: string]: unknown;
}

interface EditableChainDoc {
  chain_id: string;
  chain_name?: string;
  layers: EditableChainLayer[];
  [key: string]: unknown;
}

interface SearchStockCandidate {
  code6: string;
  name: string;
}

function parseChainDoc(raw: string): EditableChainDoc | null {
  if (!raw.trim()) return null;
  try {
    const parsed = JSON.parse(raw) as EditableChainDoc;
    if (!parsed || typeof parsed !== 'object' || !Array.isArray(parsed.layers)) {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function ChainTreeEditor({
  chainJson,
  onChangeChainJson,
  stacked = false,
}: {
  chainJson: string;
  onChangeChainJson: (nextJson: string) => void;
  stacked?: boolean;
}) {
  const doc = useMemo(() => parseChainDoc(chainJson), [chainJson]);
  const [collapsedLayers, setCollapsedLayers] = useState<Record<number, boolean>>({});
  const [selectedNodeId, setSelectedNodeId] = useState<string>('');
  const [stockQuery, setStockQuery] = useState('');
  const [stockResults, setStockResults] = useState<SearchStockCandidate[]>([]);
  const [searchingStock, setSearchingStock] = useState(false);

  if (!doc) {
    return (
      <div className="p-4 rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/50 text-xs text-[var(--muted)]">
        当前产业链 JSON 为空或语法未通过解析。请先点击「加载当前领域配置」或在源码模式输入合法 JSON。
      </div>
    );
  }

  const allNodes: Array<{ layerIndex: number; nodeIndex: number; layer: number; node: EditableChainNode }> = [];
  doc.layers.forEach((layer, lIdx) => {
    (layer.nodes || []).forEach((node, nIdx) => {
      allNodes.push({ layerIndex: lIdx, nodeIndex: nIdx, layer: Number(layer.layer ?? lIdx), node });
    });
  });

  const activeEntry =
    allNodes.find((item) => item.node.id === selectedNodeId) ?? allNodes[0] ?? null;

  function commitDoc(next: EditableChainDoc) {
    onChangeChainJson(JSON.stringify(next, null, 2));
  }

  function updateActiveNode(patch: (node: EditableChainNode) => EditableChainNode) {
    if (!doc || !activeEntry) return;
    const next: EditableChainDoc = {
      ...doc,
      layers: doc.layers.map((layer, lIdx) =>
        lIdx !== activeEntry.layerIndex
          ? layer
          : {
              ...layer,
              nodes: layer.nodes.map((node, nIdx) =>
                nIdx !== activeEntry.nodeIndex ? node : patch({ ...node }),
              ),
            },
      ),
    };
    commitDoc(next);
  }

  function addChildNode(layerIdx: number) {
    if (!doc) return;
    const targetLayer = doc.layers[layerIdx];
    const parentLayer = doc.layers[Math.max(0, layerIdx - 1)];
    const defaultParent = parentLayer?.nodes?.[0]?.id ?? null;
    const newId = `node_custom_${Date.now().toString(36)}`;
    const newNode: EditableChainNode = {
      id: newId,
      name: '新细分节点',
      parent: layerIdx === 0 ? null : defaultParent,
      description: '',
      mapping_scope: 'a_share',
      evidence_status: 'proxy',
      stocks: { a_share: [] },
      a_share_tickers: [],
      supply_data: {
        supply_gap_pct: 15,
        expansion_cycle_months: 18,
        price_change_6m: 10,
      },
    };
    const next: EditableChainDoc = {
      ...doc,
      layers: doc.layers.map((l, idx) =>
        idx === layerIdx ? { ...l, nodes: [...(l.nodes || []), newNode] } : l,
      ),
    };
    commitDoc(next);
    setSelectedNodeId(newId);
  }

  function deleteNode(layerIdx: number, nodeIdx: number, nodeId: string) {
    if (!doc) return;
    const next: EditableChainDoc = {
      ...doc,
      layers: doc.layers.map((l, idx) =>
        idx === layerIdx ? { ...l, nodes: l.nodes.filter((_, i) => i !== nodeIdx) } : l,
      ),
    };
    commitDoc(next);
    if (selectedNodeId === nodeId) {
      setSelectedNodeId('');
    }
  }

  async function runStockSearch() {
    const q = stockQuery.trim();
    if (!q) return;
    setSearchingStock(true);
    try {
      const res = await searchStockBasic(q, 10);
      const items = res.data?.items ?? [];
      setStockResults(
        items.map((item) => ({
          code6: String(item.stock_code || '').slice(0, 6),
          name: String(item.stock_name || item.stock_code || ''),
        })),
      );
    } catch {
      setStockResults([]);
    } finally {
      setSearchingStock(false);
    }
  }

  function addStockToActive(candidate: SearchStockCandidate) {
    updateActiveNode((node) => {
      const tickers = [...(node.a_share_tickers ?? [])];
      const names = [...(node.stocks?.a_share ?? [])];
      if (tickers.includes(candidate.code6)) return node;
      tickers.push(candidate.code6);
      names.push(candidate.name);
      return {
        ...node,
        a_share_tickers: tickers,
        stocks: { ...(node.stocks ?? {}), a_share: names },
      };
    });
  }

  function removeStockFromActive(code6: string) {
    updateActiveNode((node) => {
      const tickers = [...(node.a_share_tickers ?? [])];
      const names = [...(node.stocks?.a_share ?? [])];
      const idx = tickers.indexOf(code6);
      if (idx < 0) return node;
      tickers.splice(idx, 1);
      if (idx < names.length) names.splice(idx, 1);
      const nextWeights = { ...(node.stock_weights ?? {}) };
      delete nextWeights[code6];
      return {
        ...node,
        a_share_tickers: tickers,
        stocks: { ...(node.stocks ?? {}), a_share: names },
        stock_weights: Object.keys(nextWeights).length ? nextWeights : undefined,
      };
    });
  }

  function updateStockExposure(code6: string, tier: StockExposureTier, weight: number) {
    const clamped = Math.round(Math.max(0.05, Math.min(1.0, weight)) * 100) / 100;
    updateActiveNode((node) => ({
      ...node,
      stock_weights: {
        ...(node.stock_weights ?? {}),
        [code6]: {
          ...(node.stock_weights?.[code6] ?? {}),
          tier,
          weight: clamped,
        },
      },
    }));
  }

  const activeNode = activeEntry?.node ?? null;
  const activeTickers = activeNode?.a_share_tickers ?? [];
  const activeNames = activeNode?.stocks?.a_share ?? [];

  return (
    <div
      className={stacked ? 'flex flex-col gap-3 min-w-0' : 'grid grid-cols-1 lg:grid-cols-12 gap-3'}
      data-testid="chain-tree-editor"
    >
      <div
        className={`${stacked ? 'w-full' : 'lg:col-span-5'} rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/30 p-3 space-y-2 max-h-[420px] overflow-y-auto min-w-0`}
      >
        {doc.layers.map((layer, lIdx) => {
          const isCollapsed = Boolean(collapsedLayers[lIdx]);
          return (
            <div key={`${layer.layer}-${lIdx}`} className="space-y-1">
              <div className="flex items-center justify-between gap-1">
                <button
                  type="button"
                  onClick={() => setCollapsedLayers((prev) => ({ ...prev, [lIdx]: !prev[lIdx] }))}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[var(--text)]"
                >
                  {isCollapsed ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
                  <span>
                    Layer {layer.layer} · {layer.name || `第 ${layer.layer} 层`} ({layer.nodes?.length ?? 0})
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => addChildNode(lIdx)}
                  className="inline-flex items-center gap-0.5 text-[11px] px-1.5 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] hover:border-[var(--accent)]"
                >
                  <Plus size={11} />
                  <span>新增</span>
                </button>
              </div>
              {!isCollapsed && (
                <div className="pl-4 space-y-1">
                  {(layer.nodes || []).map((node, nIdx) => {
                    const isSelected = activeNode?.id === node.id;
                    return (
                      <div
                        key={node.id}
                        className={`flex items-center justify-between gap-1 px-2 py-1.5 rounded border text-xs ${
                          isSelected
                            ? 'border-[var(--accent)] bg-[var(--accent)]/12'
                            : 'border-[var(--border)] bg-[var(--surface)]/70'
                        }`}
                      >
                        <button
                          type="button"
                          data-tree-node={node.id}
                          onClick={() => setSelectedNodeId(node.id)}
                          className="flex-1 text-left truncate"
                        >
                          <strong className="text-[var(--text)]">{node.name || node.id}</strong>
                          <span className="ml-1.5 text-[10px] text-[var(--muted)]">
                            {(node.a_share_tickers ?? []).length}股
                          </span>
                        </button>
                        {layer.layer > 0 && (
                          <button
                            type="button"
                            aria-label={`删除节点 ${node.name || node.id}`}
                            onClick={() => deleteNode(lIdx, nIdx, node.id)}
                            className="text-[var(--muted)] hover:text-rose-500 p-0.5"
                          >
                            <Trash2 size={12} />
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>

      <div
        className={`${stacked ? 'w-full' : 'lg:col-span-7'} rounded-lg border border-[var(--border)] bg-[var(--surface-2)]/30 p-3 space-y-3 min-w-0`}
      >
        {!activeNode ? (
          <p className="text-xs text-[var(--muted)]">请在左侧选择一个产业链节点进行可视化编辑。</p>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-sm font-semibold text-[var(--text)]">{activeNode.name}</div>
                <div className="text-[11px] text-[var(--muted)]">节点 ID: {activeNode.id}</div>
              </div>
              <span className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-600 dark:text-amber-300 text-[10px]">
                evidence_status = {activeNode.evidence_status || 'proxy'}（代理供给参数）
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
              <label className="space-y-1">
                <span className="text-[var(--muted)]">节点名称</span>
                <input
                  type="text"
                  value={activeNode.name || ''}
                  onChange={(e) => updateActiveNode((n) => ({ ...n, name: e.target.value }))}
                  className="w-full px-2 py-1.5 rounded border border-[var(--border)] bg-[var(--surface)] text-[var(--text)]"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[var(--muted)]">映射范围 (mapping_scope)</span>
                <select
                  value={activeNode.mapping_scope || 'a_share'}
                  onChange={(e) => updateActiveNode((n) => ({ ...n, mapping_scope: e.target.value }))}
                  className="w-full px-2 py-1.5 rounded border border-[var(--border)] bg-[var(--surface)] text-[var(--text)]"
                >
                  <option value="a_share">a_share（A 股映射）</option>
                  <option value="overseas_reference">overseas_reference（海外参考）</option>
                  <option value="non_a_share_reference">non_a_share_reference（非 A 股参考）</option>
                </select>
              </label>
            </div>

            <label className="block space-y-1 text-xs">
              <span className="text-[var(--muted)]">节点说明</span>
              <textarea
                rows={2}
                value={activeNode.description || ''}
                onChange={(e) => updateActiveNode((n) => ({ ...n, description: e.target.value }))}
                className="w-full px-2 py-1.5 rounded border border-[var(--border)] bg-[var(--surface)] text-[var(--text)]"
              />
            </label>

            <div className="grid grid-cols-3 gap-2 text-xs">
              <label className="space-y-1">
                <span className="text-[var(--muted)]">供给缺口 %</span>
                <input
                  type="number"
                  value={activeNode.supply_data?.supply_gap_pct ?? ''}
                  onChange={(e) =>
                    updateActiveNode((n) => ({
                      ...n,
                      evidence_status: 'proxy',
                      supply_data: {
                        ...(n.supply_data ?? {}),
                        supply_gap_pct: e.target.value === '' ? undefined : Number(e.target.value),
                      },
                    }))
                  }
                  className="w-full px-2 py-1 rounded border border-[var(--border)] bg-[var(--surface)] text-[var(--text)]"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[var(--muted)]">扩产周期 (月)</span>
                <input
                  type="number"
                  value={activeNode.supply_data?.expansion_cycle_months ?? ''}
                  onChange={(e) =>
                    updateActiveNode((n) => ({
                      ...n,
                      evidence_status: 'proxy',
                      supply_data: {
                        ...(n.supply_data ?? {}),
                        expansion_cycle_months: e.target.value === '' ? undefined : Number(e.target.value),
                      },
                    }))
                  }
                  className="w-full px-2 py-1 rounded border border-[var(--border)] bg-[var(--surface)] text-[var(--text)]"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[var(--muted)]">6M 价格变化 %</span>
                <input
                  type="number"
                  value={activeNode.supply_data?.price_change_6m ?? ''}
                  onChange={(e) =>
                    updateActiveNode((n) => ({
                      ...n,
                      evidence_status: 'proxy',
                      supply_data: {
                        ...(n.supply_data ?? {}),
                        price_change_6m: e.target.value === '' ? undefined : Number(e.target.value),
                      },
                    }))
                  }
                  className="w-full px-2 py-1 rounded border border-[var(--border)] bg-[var(--surface)] text-[var(--text)]"
                />
              </label>
            </div>

            <div className="space-y-2 pt-2 border-t border-[var(--border)]">
              <div className="text-xs font-semibold text-[var(--text)]">
                A 股映射与业务纯度权重（QDC 实时核验 · {activeTickers.length} 只）
              </div>
              <div className="space-y-1.5">
                {activeTickers.map((code6, idx) => {
                  const currentWeight = activeNode.stock_weights?.[code6]?.weight ?? 1.0;
                  const currentTier: StockExposureTier =
                    activeNode.stock_weights?.[code6]?.tier ??
                    (currentWeight >= 0.75 ? 'core' : currentWeight >= 0.35 ? 'partial' : 'concept');
                  return (
                    <div
                      key={code6}
                      data-tree-stock-row={code6}
                      className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded-md bg-[var(--surface)] border border-[var(--border)] text-xs"
                    >
                      <span className="font-medium text-[var(--text)]">
                        {activeNames[idx] || code6} <span className="text-[var(--muted)]">({code6})</span>
                      </span>
                      <div className="flex items-center gap-1.5">
                        <select
                          aria-label={`${code6} 业务纯度档位`}
                          data-stock-tier={code6}
                          value={currentTier}
                          onChange={(e) => {
                            const nextTier = e.target.value as StockExposureTier;
                            const preset = nextTier === 'core' ? 1.0 : nextTier === 'partial' ? 0.5 : 0.2;
                            updateStockExposure(code6, nextTier, preset);
                          }}
                          className="px-1.5 py-0.5 rounded border border-[var(--border)] bg-[var(--surface-2)] text-[11px] text-[var(--text)]"
                        >
                          <option value="core">核心 1.0</option>
                          <option value="partial">兼营 0.5</option>
                          <option value="concept">概念 0.2</option>
                        </select>
                        <input
                          type="number"
                          aria-label={`${code6} 业务纯度连续权重`}
                          data-stock-weight={code6}
                          min={0.05}
                          max={1.0}
                          step={0.05}
                          value={currentWeight}
                          onChange={(e) => {
                            const val = Number(e.target.value);
                            if (!Number.isFinite(val)) return;
                            const nextTier: StockExposureTier =
                              val >= 0.75 ? 'core' : val >= 0.35 ? 'partial' : 'concept';
                            updateStockExposure(code6, nextTier, val);
                          }}
                          className="w-16 px-1.5 py-0.5 rounded border border-[var(--border)] bg-[var(--surface-2)] text-[11px] text-[var(--text)] tabular-nums"
                        />
                        <button
                          type="button"
                          onClick={() => removeStockFromActive(code6)}
                          className="text-[var(--muted)] hover:text-rose-500 px-1"
                          aria-label={`移除 ${code6}`}
                        >
                          ×
                        </button>
                      </div>
                    </div>
                  );
                })}
                {!activeTickers.length && <span className="text-xs text-[var(--muted)]">暂无 A 股映射</span>}
              </div>

              <div className="flex items-center gap-1.5">
                <input
                  type="text"
                  value={stockQuery}
                  onChange={(e) => setStockQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      runStockSearch();
                    }
                  }}
                  placeholder="输入 6 位代码或简称搜索 QDC 证券主表…"
                  className="flex-1 px-2.5 py-1.5 text-xs rounded border border-[var(--border)] bg-[var(--surface)] text-[var(--text)]"
                />
                <button
                  type="button"
                  onClick={runStockSearch}
                  disabled={searchingStock}
                  className="quiet-button inline-flex items-center gap-1 text-xs"
                >
                  <Search size={13} />
                  <span>{searchingStock ? '搜索中…' : '核验搜索'}</span>
                </button>
              </div>
              {stockResults.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {stockResults.map((cand) => (
                    <button
                      key={cand.code6}
                      type="button"
                      data-add-stock={cand.code6}
                      onClick={() => addStockToActive(cand)}
                      className="px-2 py-1 rounded border border-[var(--border)] bg-[var(--surface)] hover:border-[var(--accent)] text-xs"
                    >
                      + {cand.name} ({cand.code6})
                    </button>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
