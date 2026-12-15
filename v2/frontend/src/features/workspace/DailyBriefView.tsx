import { DailyResearchBriefPanel } from '../../components/DailyResearchBriefPanel';
import { FactEvidencePanel } from '../../components/FactEvidencePanel';
import { MarketEnvironmentPanel, MarketSnapshotPanel } from './WorkspacePanels';
import { WorkspacePage, type WorkspacePageContext } from './WorkspacePage';

export function DailyBriefView({ context }: { context: WorkspacePageContext }) {
  return (
    <WorkspacePage
      components={{
        MarketEnvironmentPanel,
        MarketSnapshotPanel,
        FactEvidencePanel,
        DailyResearchBriefPanel,
      }}
      context={context}
    />
  );
}
