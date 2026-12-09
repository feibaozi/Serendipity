import { Suspense } from 'react';

type PageContext = Record<string, any>;

export function BacktestPage({ components, context }: { components: PageContext; context: PageContext }) {
  const { BacktestPanel } = components;
  const { section } = context;
  const panelProps = context.panelProps || {};

  return (
    <Suspense fallback={<div className="panel-loading">加载回测模块中</div>}>
      <BacktestPanel
        {...panelProps}
        section={section === 'result' ? 'result' : section === 'attribution' ? 'attribution' : 'run'}
      />
    </Suspense>
  );
}
