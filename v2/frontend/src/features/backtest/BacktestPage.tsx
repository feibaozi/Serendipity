import { Suspense, type ComponentType } from 'react';
import type { BacktestPanelProps } from '../../components/BacktestPanel';
import type { SectionKey } from '../shell/navigation';

export interface BacktestPageComponents {
  BacktestPanel: ComponentType<BacktestPanelProps>;
}

export interface BacktestPageContext {
  section: SectionKey;
  panelProps: Omit<BacktestPanelProps, 'section'>;
}

export function BacktestPage({
  components,
  context,
}: {
  components: BacktestPageComponents;
  context: BacktestPageContext;
}) {
  const { BacktestPanel } = components;
  const { section, panelProps } = context;

  return (
    <Suspense fallback={<div className="panel-loading">加载回测模块中</div>}>
      <BacktestPanel
        {...panelProps}
        section={section === 'result' ? 'result' : section === 'attribution' ? 'attribution' : 'run'}
      />
    </Suspense>
  );
}
