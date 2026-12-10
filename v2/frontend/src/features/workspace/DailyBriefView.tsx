import { DailyResearchBriefPanel } from '../../components/DailyResearchBriefPanel';
import { FactEvidencePanel } from '../../components/FactEvidencePanel';
import { SharedMarketImpacts, StandardTargetImpacts } from '../../components/StandardTargetImpacts';
import { ChainOpportunityPanel, DomainOverviewPanel, ThemeList } from '../domains/DomainPanels';
import { MarketEnvironmentPanel, MarketSnapshotPanel, NewsPolicyPanel } from './WorkspacePanels';
import { WorkspacePage } from './WorkspacePage';

export function DailyBriefView({ context }: { context: Record<string, any> }) {
  return (
    <WorkspacePage
      components={{
        MarketEnvironmentPanel,
        MarketSnapshotPanel,
        FactEvidencePanel,
        DailyResearchBriefPanel,
        NewsPolicyPanel,
        ChainOpportunityPanel,
        DomainOverviewPanel,
        StandardTargetImpacts,
        SharedMarketImpacts,
        ThemeList,
      }}
      context={context}
    />
  );
}
