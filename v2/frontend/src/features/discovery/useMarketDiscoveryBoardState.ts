import { useCallback, useState } from 'react';
import {
  fetchMarketDiscoveryReadiness,
  type MarketDiscoveryReadiness,
  type PublishedBoardMemberObservation,
} from '../../api/client';

type UseMarketDiscoveryBoardStateParams = {
  tradeDate: string;
  sectorType: 'all' | 'industry' | 'concept';
  onErrorMessage: (message: string) => void;
};

export function useMarketDiscoveryBoardState({
  tradeDate,
  sectorType,
  onErrorMessage,
}: UseMarketDiscoveryBoardStateParams) {
  const [publishedBoardReadiness, setPublishedBoardReadiness] = useState<MarketDiscoveryReadiness | null>(null);
  const [publishedBoardMessage, setPublishedBoardMessage] = useState<string | null>(null);
  const [boardSearch, setBoardSearch] = useState('');
  const [boardDisplayLimit, setBoardDisplayLimit] = useState(50);
  const [boardMemberDetails, setBoardMemberDetails] = useState<Record<string, PublishedBoardMemberObservation[]>>({});
  const [boardMemberLoading, setBoardMemberLoading] = useState<string | null>(null);

  const loadBoardMemberDetails = useCallback(async (boardCode: string) => {
    const key = `${tradeDate}:${boardCode}`;
    if (boardMemberDetails[key] || boardMemberLoading === key) return;
    setBoardMemberLoading(key);
    try {
      const result = await fetchMarketDiscoveryReadiness({
        tradeDate,
        sectorType,
        sectorCode: boardCode,
        sectorSourceId: 'eastmoney',
      });
      if (!result.ok || !result.data) throw new Error(result.error || '成员明细读取失败');
      const observation = result.data.sectors.find((item) => item.observation?.board_code === boardCode)?.observation;
      setBoardMemberDetails((current) => ({ ...current, [key]: observation?.member_observations ?? [] }));
    } catch (error) {
      onErrorMessage(error instanceof Error ? error.message : '成员明细读取失败');
    } finally {
      setBoardMemberLoading(null);
    }
  }, [boardMemberDetails, boardMemberLoading, onErrorMessage, sectorType, tradeDate]);

  return {
    publishedBoardReadiness,
    setPublishedBoardReadiness,
    publishedBoardMessage,
    setPublishedBoardMessage,
    boardSearch,
    setBoardSearch,
    boardDisplayLimit,
    setBoardDisplayLimit,
    boardMemberDetails,
    boardMemberLoading,
    loadBoardMemberDetails,
  };
}
