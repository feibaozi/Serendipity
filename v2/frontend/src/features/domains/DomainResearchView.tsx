import { lazy, useEffect, useRef, useState } from 'react';
import {
  fetchCatalystEvents,
  fetchChainOpportunities,
  fetchDomainChainHeatmap,
  fetchDomainOverview,
  fetchDomainThemes,
  fetchDomains,
  fetchLatestMarketSnapshotEvidence,
  fetchLatestNewsPolicyEvidence,
  fetchLatestThemeBottleneckEvidence,
  fetchMarketEnvironment,
  fetchMarketSnapshot,
  fetchNewsPolicyFeed,
  fetchThemeDetail,
  fetchThemeScoreHistory,
  fetchThemeStageHistory,
  persistMarketSnapshotEvidence,
  persistNewsPolicyEvidence,
  persistThemeBottleneckEvidence,
  persistThemeScoreSnapshot,
  refreshDomainSnapshots,
  type CatalystEventData,
  type ChainOpportunity,
  type DailyResearchBrief,
  type DomainChainMarketHeatmap,
  type DomainListItem,
  type DomainOverview,
  type MarketEnvironmentData,
  type MarketSnapshot,
  type NewsPolicyFeed,
  type ScoreEvidenceDetail,
  type StockEvidenceData,
  type ThemeDetail,
  type ThemeScoreHistory,
  type ThemeStageHistory,
  type ThemeSummary,
} from '../../api/client';
import { FactEvidencePanel } from '../../components/FactEvidencePanel';
import { toast } from '../../components/ui';
import { textValue } from '../../utils/display';
import { DomainPage, type DomainPageContext } from '../domain/DomainPage';
import { DataState, type ResearchFilterState, type SectionKey } from '../shell/navigation';

const DomainConfigPanel = lazy(() =>
  import('../../components/DomainConfigPanel').then(({ DomainConfigPanel: Component }) => ({
    default: Component,
  })),
);

const ObjectGraphExplorerTab = lazy(() =>
  import('./ObjectGraphExplorerTab').then(({ ObjectGraphExplorerTab: Component }) => ({
    default: Component,
  })),
);

export function useDomainWorkspaceState({
  preferredDomainId,
  dailyBriefDate,
  loadDetails = true,
  setResearchFilters,
  onBootComplete,
  onDomainLoadingChange,
  onThemeLoadingChange,
  onGlobalError,
}: {
  preferredDomainId: string;
  dailyBriefDate: string;
  loadDetails?: boolean;
  setResearchFilters: React.Dispatch<React.SetStateAction<ResearchFilterState>>;
  onBootComplete: () => void;
  onDomainLoadingChange: (loading: boolean) => void;
  onThemeLoadingChange: (loading: boolean) => void;
  onGlobalError: (msg: string | null) => void;
}) {
  const [snapshot, setSnapshot] = useState<MarketSnapshot | null>(null);
  const [marketEnvironment, setMarketEnvironment] = useState<MarketEnvironmentData | null>(null);
  const [marketEvidence, setMarketEvidence] = useState<StockEvidenceData | null>(null);
  const [marketEvidenceDetail, setMarketEvidenceDetail] = useState<ScoreEvidenceDetail | null>(null);
  const [marketEvidenceSaving, setMarketEvidenceSaving] = useState(false);

  const [newsFeed, setNewsFeed] = useState<NewsPolicyFeed | null>(null);
  const newsRequestSeq = useRef(0);
  const [catalystEvents, setCatalystEvents] = useState<CatalystEventData | null>(null);
  const [newsEvidence, setNewsEvidence] = useState<StockEvidenceData | null>(null);
  const [newsEvidenceDetail, setNewsEvidenceDetail] = useState<ScoreEvidenceDetail | null>(null);
  const [newsLoading, setNewsLoading] = useState(false);
  const [newsEvidenceSaving, setNewsEvidenceSaving] = useState(false);

  const [domains, setDomains] = useState<DomainListItem[]>([]);
  const [selectedDomain, updateSelectedDomain] = useState('');
  const [domainError, setDomainError] = useState<string | null>(null);
  const [overview, setOverview] = useState<DomainOverview | null>(null);
  const domainOverviewRequestSeq = useRef(0);
  const [themes, setThemes] = useState<ThemeSummary[]>([]);
  const [chainOpportunities, setChainOpportunities] = useState<ChainOpportunity[]>([]);
  const [chainOpportunityError, setChainOpportunityError] = useState<string | null>(null);
  const [chainOpportunityLoading, setChainOpportunityLoading] = useState(false);
  const [chainHeatmap, setChainHeatmap] = useState<DomainChainMarketHeatmap | null>(null);
  const [chainHeatmapLoading, setChainHeatmapLoading] = useState(false);
  const [chainHeatmapError, setChainHeatmapError] = useState<string | null>(null);
  const [refreshingSnapshots, setRefreshingSnapshots] = useState(false);
  const [selectedChainNode, setSelectedChainNode] = useState('');
  const [selectedTheme, setSelectedTheme] = useState('');
  const [themeDetail, setThemeDetail] = useState<ThemeDetail | null>(null);
  const [themeError, setThemeError] = useState<string | null>(null);
  const [themeEvidence, setThemeEvidence] = useState<StockEvidenceData | null>(null);
  const [themeEvidenceDetail, setThemeEvidenceDetail] = useState<ScoreEvidenceDetail | null>(null);
  const [themeEvidenceSaving, setThemeEvidenceSaving] = useState(false);
  const [themeDynamicLoading, setThemeDynamicLoading] = useState(false);
  const [themeScoreHistory, setThemeScoreHistory] = useState<ThemeScoreHistory | null>(null);
  const [themeStageHistory, setThemeStageHistory] = useState<ThemeStageHistory | null>(null);
  const [historyReloadTick, setHistoryReloadTick] = useState(0);
  const themeDetailRequestSeq = useRef(0);

  function setSelectedDomain(domainId: string) {
    if (domainId === selectedDomain) return;
    domainOverviewRequestSeq.current++;
    themeDetailRequestSeq.current++;
    setOverview(null);
    setThemes([]);
    setSelectedTheme('');
    setChainOpportunities([]);
    setChainHeatmap(null);
    setSelectedChainNode('');
    setThemeDetail(null);
    setThemeEvidence(null);
    setThemeEvidenceDetail(null);
    setThemeScoreHistory(null);
    setThemeStageHistory(null);
    updateSelectedDomain(domainId);
  }

  useEffect(() => {
    let active = true;
    fetchDomains()
      .then((domainsResult) => {
        if (!active) return;
        if (!domainsResult.ok) throw new Error(domainsResult.error || '读取领域列表失败');
        const domainRows = domainsResult.data ?? [];
        setDomains(domainRows);
        const preferred =
          preferredDomainId && domainRows.some((domain) => domain.domain_id === preferredDomainId)
            ? preferredDomainId
            : domainRows[0]?.domain_id;
        if (preferred) setSelectedDomain(preferred);
      })
      .catch((err: Error) => {
        if (active) onGlobalError(err.message);
      })
      .finally(() => {
        if (active) onBootComplete();
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const failed = (err: Error) => {
      if (active) onGlobalError(err.message);
    };
    fetchMarketSnapshot()
      .then((result) => {
        if (active) setSnapshot(result.data);
      })
      .catch(failed);
    fetchMarketEnvironment()
      .then((result) => {
        if (active) setMarketEnvironment(result.data);
      })
      .catch(failed);
    fetchLatestMarketSnapshotEvidence()
      .then((result) => {
        if (active) setMarketEvidenceDetail(result.data);
      })
      .catch(failed);
    return () => {
      active = false;
    };
  }, []);

  const loadedDomainDetailsForRef = useRef<string>('');
  const loadedThemeDetailsForRef = useRef<string>('');

  useEffect(() => {
    if (!selectedDomain) {
      loadedDomainDetailsForRef.current = '';
      setOverview(null);
      setThemes([]);
      setSelectedTheme('');
      setChainOpportunities([]);
      setChainHeatmap(null);
      setSelectedChainNode('');
      setDomainError(null);
      setChainOpportunityError(null);
      setChainHeatmapError(null);
      onDomainLoadingChange(false);
      setChainOpportunityLoading(false);
      setChainHeatmapLoading(false);
      return;
    }
    if (!loadDetails) {
      return;
    }
    if (loadedDomainDetailsForRef.current === selectedDomain) {
      return;
    }
    const requestSeq = ++domainOverviewRequestSeq.current;
    loadedDomainDetailsForRef.current = selectedDomain;
    setOverview(null);
    setThemes([]);
    setSelectedTheme('');
    setChainOpportunities([]);
    setChainHeatmap(null);
    setSelectedChainNode('');
    setDomainError(null);
    setChainOpportunityError(null);
    setChainHeatmapError(null);
    onDomainLoadingChange(true);
    setChainOpportunityLoading(true);
    setChainHeatmapLoading(true);
    Promise.all([
      fetchDomainOverview(selectedDomain),
      fetchDomainThemes(selectedDomain),
      fetchChainOpportunities(selectedDomain, 200),
      fetchDomainChainHeatmap(selectedDomain),
    ])
      .then(([overviewResult, themesResult, opportunityResult, heatmapResult]) => {
        if (requestSeq !== domainOverviewRequestSeq.current) return;
        setOverview(overviewResult.data);
        const nextThemes = themesResult.data?.themes ?? [];
        setThemes(nextThemes);
        setSelectedTheme((current) =>
          nextThemes.some((theme) => theme.theme_id === current) ? current : (nextThemes[0]?.theme_id ?? ''),
        );
        if (!opportunityResult.ok) {
          throw new Error(opportunityResult.error || '读取产业链机会评分失败');
        }
        const nextOpportunities = opportunityResult.data?.opportunities ?? [];
        setChainOpportunities(nextOpportunities);
        setSelectedChainNode((current) =>
          nextOpportunities.some((item) => item.node_id === current) ? current : (nextOpportunities[0]?.node_id ?? ''),
        );
        if (heatmapResult.ok) {
          setChainHeatmap(heatmapResult.data);
        } else {
          setChainHeatmapError(heatmapResult.error || '读取产业链实时热力失败');
        }
        setResearchFilters((current) => {
          if (current.domainId !== selectedDomain) return current;
          const themeValid = !current.themeId || nextThemes.some((theme) => theme.theme_id === current.themeId);
          const nodeValid =
            !current.chainNodeId || nextOpportunities.some((item) => item.node_id === current.chainNodeId);
          if (themeValid && nodeValid) return current;
          return {
            ...current,
            themeId: themeValid ? current.themeId : '',
            chainNodeId: nodeValid ? current.chainNodeId : '',
          };
        });
      })
      .catch((err: Error) => {
        if (requestSeq !== domainOverviewRequestSeq.current) return;
        loadedDomainDetailsForRef.current = '';
        setDomainError(err.message);
        setChainOpportunityError(err.message);
        setChainHeatmapError(err.message);
        onGlobalError(err.message);
      })
      .finally(() => {
        if (requestSeq !== domainOverviewRequestSeq.current) return;
        onDomainLoadingChange(false);
        setChainOpportunityLoading(false);
        setChainHeatmapLoading(false);
      });
    return () => {
      domainOverviewRequestSeq.current++;
    };
  }, [selectedDomain, loadDetails]);

  useEffect(() => {
    if (!selectedDomain || !selectedTheme) {
      loadedThemeDetailsForRef.current = '';
      setThemeDetail(null);
      setThemeEvidence(null);
      setThemeEvidenceDetail(null);
      setThemeError(null);
      return;
    }
    if (!loadDetails) {
      return;
    }
    const themeKey = `${selectedDomain}|${selectedTheme}|${dailyBriefDate}|${historyReloadTick}`;
    if (loadedThemeDetailsForRef.current === themeKey) {
      return;
    }
    const requestSeq = ++themeDetailRequestSeq.current;
    loadedThemeDetailsForRef.current = themeKey;
    onThemeLoadingChange(true);
    setThemeError(null);
    setThemeDetail(null);
    setThemeEvidence(null);
    setThemeEvidenceDetail(null);
    setThemeScoreHistory(null);
    setThemeStageHistory(null);
    Promise.all([
      fetchThemeDetail(selectedDomain, selectedTheme, false, false, true, dailyBriefDate || undefined),
      fetchLatestThemeBottleneckEvidence(selectedDomain, selectedTheme),
      fetchThemeScoreHistory(selectedDomain, selectedTheme, 90),
      fetchThemeStageHistory(selectedDomain, selectedTheme, 90),
    ])
      .then(([detailResult, evidenceResult, historyResult, stageResult]) => {
        if (requestSeq !== themeDetailRequestSeq.current) return;
        setThemeDetail(detailResult.data);
        setThemeEvidenceDetail(evidenceResult.data);
        setThemeScoreHistory(historyResult.data);
        setThemeStageHistory(stageResult.data);
      })
      .catch((err: Error) => {
        if (requestSeq === themeDetailRequestSeq.current) {
          loadedThemeDetailsForRef.current = '';
          onGlobalError(err.message);
        }
      })
      .finally(() => {
        if (requestSeq === themeDetailRequestSeq.current) onThemeLoadingChange(false);
      });
  }, [selectedDomain, selectedTheme, dailyBriefDate, historyReloadTick, loadDetails]);

  async function refreshSnapshots(lookbackDays = 1) {
    if (!selectedDomain || refreshingSnapshots) return;
    setRefreshingSnapshots(true);
    onGlobalError(null);
    try {
      const res = await refreshDomainSnapshots(selectedDomain, { lookbackDays });
      if (!res.ok || !res.data) {
        throw new Error(res.error || '领域快照刷新失败');
      }
      toast.success(
        `已完成「${selectedDomain}」${res.data.trade_dates.length} 个交易日快照刷新（0 LLM，分数 ${res.data.theme_score_count} / 阶段 ${res.data.theme_stage_count}）`,
      );
      setHistoryReloadTick((tick) => tick + 1);
      const hm = await fetchDomainChainHeatmap(selectedDomain);
      if (hm.ok) setChainHeatmap(hm.data);
    } catch (err) {
      const msg = err instanceof Error ? err.message : '领域快照刷新失败';
      toast.error(msg);
      onGlobalError(msg);
    } finally {
      setRefreshingSnapshots(false);
    }
  }

  function saveDynamicThemeScoreSnapshot() {
    if (!selectedDomain || !selectedTheme) return;
    setThemeDynamicLoading(true);
    onGlobalError(null);
    persistThemeScoreSnapshot(selectedDomain, selectedTheme, 5)
      .then((result) => {
        const data = result.data;
        if (data?.theme) {
          setThemeDetail((previous) =>
            previous ? { ...previous, theme: data.theme, dynamic_score_requested: true } : previous,
          );
        }
        setThemeScoreHistory(data?.history ?? null);
      })
      .catch((err: Error) => onGlobalError(err.message))
      .finally(() => setThemeDynamicLoading(false));
  }

  function loadNewsPolicy(domainId = selectedDomain) {
    const requestSeq = ++newsRequestSeq.current;
    setNewsFeed(null);
    setCatalystEvents(null);
    setNewsEvidenceDetail(null);
    setNewsEvidenceSaving(false);
    setNewsLoading(Boolean(domainId));
    onGlobalError(null);
    setNewsEvidence(null);
    if (!domainId) return;
    Promise.all([fetchNewsPolicyFeed(domainId, undefined, 12), fetchLatestNewsPolicyEvidence(domainId)])
      .then(([feedResult, evidenceResult]) => {
        if (requestSeq !== newsRequestSeq.current) return;
        setNewsFeed(feedResult.data);
        setNewsEvidenceDetail(evidenceResult.data);
      })
      .catch((err: Error) => {
        if (requestSeq !== newsRequestSeq.current) return;
        setThemeError(err.message);
        onGlobalError(err.message);
      })
      .finally(() => {
        if (requestSeq === newsRequestSeq.current) setNewsLoading(false);
      });
    fetchCatalystEvents(domainId, 12)
      .then((result) => {
        if (requestSeq === newsRequestSeq.current) setCatalystEvents(result.data);
      })
      .catch(() => {
        if (requestSeq === newsRequestSeq.current) setCatalystEvents(null);
      });
  }

  async function handleDomainConfigSaved(domainId: string) {
    try {
      const response = await fetchDomains();
      if (response.data) setDomains(response.data);
    } catch (err) {
      setDomainError(err instanceof Error ? err.message : '领域列表刷新失败');
    }
    setSelectedDomain(domainId);
  }

  function saveNewsEvidence() {
    if (!selectedDomain) return;
    const requestSeq = newsRequestSeq.current;
    setNewsEvidenceSaving(true);
    onGlobalError(null);
    persistNewsPolicyEvidence(selectedDomain, undefined, 12)
      .then((result) => {
        if (requestSeq !== newsRequestSeq.current) return;
        setNewsFeed(result.data?.feed ?? newsFeed);
        setNewsEvidence(result.data?.evidence ?? null);
        return fetchLatestNewsPolicyEvidence(selectedDomain);
      })
      .then((result) => {
        if (requestSeq === newsRequestSeq.current && result) setNewsEvidenceDetail(result.data);
      })
      .catch((err: Error) => {
        if (requestSeq === newsRequestSeq.current) onGlobalError(err.message);
      })
      .finally(() => {
        if (requestSeq === newsRequestSeq.current) setNewsEvidenceSaving(false);
      });
  }

  function saveMarketEvidence() {
    const symbols =
      snapshot?.watch_quotes?.map((quote) => textValue(quote.stock_code, '')).filter(Boolean) ?? [
        '000001',
        '600519',
        '300750',
      ];
    setMarketEvidenceSaving(true);
    onGlobalError(null);
    persistMarketSnapshotEvidence(symbols)
      .then((result) => {
        setSnapshot(result.data?.snapshot ?? snapshot);
        setMarketEvidence(result.data?.evidence ?? null);
        return fetchLatestMarketSnapshotEvidence();
      })
      .then((result) => setMarketEvidenceDetail(result.data))
      .catch((err: Error) => onGlobalError(err.message))
      .finally(() => setMarketEvidenceSaving(false));
  }

  function saveThemeEvidence() {
    if (!selectedDomain || !selectedTheme) return;
    setThemeEvidenceSaving(true);
    onGlobalError(null);
    persistThemeBottleneckEvidence(selectedDomain, selectedTheme)
      .then((result) => {
        setThemeEvidence(result.data?.evidence ?? null);
        return fetchLatestThemeBottleneckEvidence(selectedDomain, selectedTheme);
      })
      .then((result) => setThemeEvidenceDetail(result.data))
      .catch((err: Error) => onGlobalError(err.message))
      .finally(() => setThemeEvidenceSaving(false));
  }

  return {
    snapshot,
    marketEnvironment,
    marketEvidence,
    marketEvidenceDetail,
    marketEvidenceSaving,
    newsFeed,
    catalystEvents,
    newsEvidence,
    newsEvidenceDetail,
    newsLoading,
    newsEvidenceSaving,
    domains,
    selectedDomain,
    setSelectedDomain,
    domainError,
    overview,
    themes,
    chainOpportunities,
    chainOpportunityError,
    chainOpportunityLoading,
    chainHeatmap,
    chainHeatmapLoading,
    chainHeatmapError,
    refreshingSnapshots,
    refreshSnapshots,
    selectedChainNode,
    setSelectedChainNode,
    selectedTheme,
    setSelectedTheme,
    themeDetail,
    themeError,
    themeEvidence,
    themeEvidenceDetail,
    themeEvidenceSaving,
    themeDynamicLoading,
    themeScoreHistory,
    themeStageHistory,
    saveDynamicThemeScoreSnapshot,
    loadNewsPolicy,
    handleDomainConfigSaved,
    saveNewsEvidence,
    saveMarketEvidence,
    saveThemeEvidence,
  };
}

export type DomainWorkspaceState = ReturnType<typeof useDomainWorkspaceState>;

export interface DomainResearchViewContext extends DomainWorkspaceState {
  section: SectionKey;
  dailyBrief?: DailyResearchBrief | null;
  loading: { domain?: boolean; theme?: boolean };
  researchSaving: boolean;
  researchEventDate: string;
  setResearchEventDate: (value: string) => void;
  pickStock: (symbol: string) => void;
  pushThemeToResearch: () => void;
  openResearch: (params: { domainId?: string; themeId?: string }) => void;
  openResearchEvent: (eventId: string) => void;
}

export function DomainResearchView({ context }: { context: DomainResearchViewContext }) {
  const pageContext: DomainPageContext = context;
  return (
    <DomainPage
      DomainConfigPanel={DomainConfigPanel}
      ObjectGraphExplorerTab={ObjectGraphExplorerTab}
      FactEvidencePanel={FactEvidencePanel}
      DataState={DataState}
      context={pageContext}
    />
  );
}
