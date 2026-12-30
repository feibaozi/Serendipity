import { DailyResearchBriefPanel } from '../../components/DailyResearchBriefPanel';
import { MarketEnvironmentPanel } from './WorkspacePanels';
import { WorkspacePage, type WorkspacePageContext } from './WorkspacePage';

export function DailyBriefView({ context }: { context: WorkspacePageContext }) {
  return (
    <WorkspacePage
      components={{
        MarketEnvironmentPanel,
        DailyResearchBriefPanel,
      }}
      context={context}
    />
  );
}
