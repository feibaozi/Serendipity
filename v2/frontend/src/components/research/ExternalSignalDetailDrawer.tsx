import React, { useEffect, useState } from 'react';
import { ExternalLink } from 'lucide-react';
import {
  fetchGlobalRefDetail,
  type GlobalRefCategory,
  type GlobalRefDetailPayload,
} from '../../api/globalRef';
import { SlideOverDrawer } from '../ui';
import { GlobalRefDetailView } from '../../features/globalRef/GlobalRefDetailView';

export interface ExternalSignalDetailDrawerProps {
  open: boolean;
  onClose: () => void;
  category: GlobalRefCategory;
  sourceKey: string;
  displayLabel: string;
  rationaleNote?: string;
}

export default function ExternalSignalDetailDrawer({
  open,
  onClose,
  category,
  sourceKey,
  displayLabel,
  rationaleNote,
}: ExternalSignalDetailDrawerProps) {
  const [detail, setDetail] = useState<GlobalRefDetailPayload | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !sourceKey) return;
    let active = true;
    setLoading(true);
    setError(null);
    fetchGlobalRefDetail({ category, key: sourceKey })
      .then((res) => {
        if (!active) return;
        if (res.ok && res.data) {
          setDetail(res.data);
        } else {
          setError(res.error || '加载外部影响源详情失败');
        }
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : '加载外部影响源详情失败');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, category, sourceKey]);

  function handleOpenGlobalRefZone() {
    onClose();
    window.dispatchEvent(
      new CustomEvent('serendipity:open-global-ref', {
        detail: { category, key: sourceKey },
      }),
    );
  }

  return (
    <SlideOverDrawer
      open={open}
      onClose={onClose}
      title={detail?.label || displayLabel}
      subtitle={`外部影响源玻璃箱详情 · ${category} · ${sourceKey}`}
      widthClassName="w-full max-w-[760px]"
      ariaLabel="外部影响源玻璃箱详情抽屉"
      headerExtra={
        <button
          type="button"
          onClick={handleOpenGlobalRefZone}
          className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium border transition-colors motion-reduce:transition-none"
          style={{
            background: 'var(--accent-soft)',
            borderColor: 'var(--border-strong)',
            color: 'var(--accent)',
          }}
        >
          <ExternalLink size={13} />
          <span>前往 06 外部参考</span>
        </button>
      }
    >
      {loading ? (
        <div className="py-12 text-center text-xs" style={{ color: 'var(--fg-muted)' }}>
          正在读取外部参考走势图、规则玻璃箱解读与本地新闻佐证…
        </div>
      ) : error ? (
        <div className="rounded-lg px-3 py-2 text-xs" style={{ background: 'var(--up-bg)', color: 'var(--up)' }}>
          {error}
        </div>
      ) : detail ? (
        <GlobalRefDetailView
          detail={detail}
          defaultGlassBoxExpanded={true}
          userRationale={rationaleNote}
          compact={true}
        />
      ) : null}
    </SlideOverDrawer>
  );
}
