import { lazy } from 'react';
import { DiscoveryPage } from './DiscoveryPage';
import type { SectionKey } from '../shell/navigation';

const MarketDiscoveryPanel = lazy(() =>
  import('../../components/MarketDiscoveryPanel').then(({ MarketDiscoveryPanel: Component }) => ({
    default: Component,
  })),
);

export function MarketDiscoveryView({
  section,
  onPickStock,
}: {
  section: SectionKey;
  onPickStock?: (code: string) => void;
}) {
  return (
    <DiscoveryPage
      components={{ MarketDiscoveryPanel }}
      context={{ section, onPickStock }}
    />
  );
}
