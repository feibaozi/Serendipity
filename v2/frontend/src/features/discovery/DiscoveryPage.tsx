import { Suspense } from 'react';

type PageContext = Record<string, any>;

export function DiscoveryPage({ components, context }: { components: PageContext; context: PageContext }) {
  const { MarketDiscoveryPanel } = components;
  const { section, onPickStock } = context;

  return (
    <Suspense fallback={<div className="panel-loading">加载市场发现模块中</div>}>
      <MarketDiscoveryPanel section={section} onPickStock={onPickStock} />
    </Suspense>
  );
}
