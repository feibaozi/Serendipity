import { useState } from 'react';
import { Bookmark, Save, Sparkles, Trash2 } from 'lucide-react';
import type { CompareBuiltinPreset, ComparePresetItem } from '../../../api/stocks';
import { toast } from '../../../components/ui';

export interface ComparePresetBarProps {
  builtinPresets: CompareBuiltinPreset[];
  savedPresets: ComparePresetItem[];
  activePresetId: string | number | null;
  tableReady: boolean;
  onApplyBuiltin: (preset: CompareBuiltinPreset) => void;
  onApplySaved: (preset: ComparePresetItem) => void;
  onSaveNew: (name: string, description: string) => Promise<void>;
  onUpdateSaved: (presetId: number) => Promise<void>;
  onDeleteSaved: (presetId: number) => Promise<void>;
}

export function ComparePresetBar({
  builtinPresets,
  savedPresets,
  activePresetId,
  tableReady,
  onApplyBuiltin,
  onApplySaved,
  onSaveNew,
  onUpdateSaved,
  onDeleteSaved,
}: ComparePresetBarProps) {
  const [saveOpen, setSaveOpen] = useState(false);
  const [nameInput, setNameInput] = useState('');
  const [descInput, setDescInput] = useState('');
  const [saving, setSaving] = useState(false);

  async function handleSubmitSave(ev: React.FormEvent) {
    ev.preventDefault();
    const cleaned = nameInput.trim();
    if (!cleaned) {
      toast.info('请输入方案名称');
      return;
    }
    setSaving(true);
    try {
      await onSaveNew(cleaned, descInput.trim());
      setNameInput('');
      setDescInput('');
      setSaveOpen(false);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-2" data-testid="compare-preset-bar">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="inline-flex items-center gap-1 text-[11px] font-semibold mr-1" style={{ color: 'var(--fg-muted)' }}>
          <Sparkles size={12} style={{ color: 'var(--accent)' }} />
          <span>场景预设</span>
        </span>
        {builtinPresets.map((bp) => {
          const active = activePresetId === bp.id;
          return (
            <button
              key={bp.id}
              type="button"
              title={bp.description}
              onClick={() => onApplyBuiltin(bp)}
              className="px-2.5 py-1 rounded-full text-xs font-semibold border cursor-pointer"
              style={{
                background: active ? 'var(--accent)' : 'var(--surface-1)',
                color: active ? '#fff' : 'var(--fg-primary)',
                borderColor: active ? 'var(--accent)' : 'var(--border-subtle)',
              }}
              data-testid={`compare-builtin-${bp.id}`}
            >
              {bp.name}
            </button>
          );
        })}

        {savedPresets.length > 0 && (
          <span className="inline-flex items-center gap-1 text-[11px] font-semibold ml-2 mr-1" style={{ color: 'var(--fg-muted)' }}>
            <Bookmark size={12} style={{ color: '#f59e0b' }} />
            <span>我的方案</span>
          </span>
        )}
        {savedPresets.map((sp) => {
          const active = activePresetId === sp.preset_id;
          return (
            <span
              key={sp.preset_id}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold border"
              style={{
                background: active ? 'rgba(245, 158, 11, 0.18)' : 'var(--surface-1)',
                borderColor: active ? '#f59e0b' : 'var(--border-subtle)',
                color: 'var(--fg-primary)',
              }}
              data-testid={`compare-saved-preset-${sp.preset_id}`}
            >
              <button
                type="button"
                title={sp.description || `加载「${sp.name}」`}
                onClick={() => onApplySaved(sp)}
                className="bg-transparent border-0 p-0 cursor-pointer text-inherit font-semibold"
              >
                {sp.name}
              </button>
              {active && (
                <button
                  type="button"
                  title="用当前配置覆盖更新此方案"
                  onClick={() => onUpdateSaved(sp.preset_id)}
                  className="bg-transparent border-0 p-0.5 cursor-pointer inline-flex items-center"
                  style={{ color: 'var(--accent)' }}
                  data-testid={`compare-update-preset-${sp.preset_id}`}
                >
                  <Save size={11} />
                </button>
              )}
              <button
                type="button"
                title="删除此方案"
                aria-label={`删除方案 ${sp.name}`}
                onClick={() => onDeleteSaved(sp.preset_id)}
                className="bg-transparent border-0 p-0.5 cursor-pointer inline-flex items-center"
                style={{ color: 'var(--fg-muted)' }}
                data-testid={`compare-delete-preset-${sp.preset_id}`}
              >
                <Trash2 size={11} />
              </button>
            </span>
          );
        })}

        <button
          type="button"
          onClick={() => setSaveOpen((v) => !v)}
          className="quiet-button px-2.5 py-1 text-xs inline-flex items-center gap-1 ml-auto"
          title={tableReady ? '保存当前标的与指标配置到个人方案库' : '保存当前方案（需完成 user_compare_preset_v1 建表）'}
          data-testid="compare-save-preset-btn"
        >
          <Save size={12} />
          <span>保存当前方案</span>
        </button>
      </div>

      {saveOpen && (
        <form
          onSubmit={handleSubmitSave}
          className="flex flex-wrap items-center gap-2 p-2.5 rounded-xl border"
          style={{
            background: 'var(--surface-2-solid)',
            borderColor: 'var(--border-subtle)',
          }}
          data-testid="compare-save-preset-form"
        >
          <input
            type="text"
            value={nameInput}
            onChange={(e) => setNameInput(e.target.value)}
            placeholder="方案名称（如：AI算力龙头 vs 科创50）"
            maxLength={80}
            className="text-xs px-2.5 py-1.5 rounded-lg border flex-1 min-w-[200px]"
            style={{
              background: 'var(--surface-1)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--fg-primary)',
            }}
            data-testid="compare-preset-name-input"
          />
          <input
            type="text"
            value={descInput}
            onChange={(e) => setDescInput(e.target.value)}
            placeholder="可选备注说明…"
            maxLength={200}
            className="text-xs px-2.5 py-1.5 rounded-lg border flex-1 min-w-[180px]"
            style={{
              background: 'var(--surface-1)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--fg-primary)',
            }}
          />
          <button
            type="submit"
            disabled={saving}
            className="px-3 py-1.5 rounded-lg text-xs font-bold border-0 cursor-pointer"
            style={{ background: 'var(--accent)', color: '#fff' }}
            data-testid="compare-preset-submit-btn"
          >
            {saving ? '保存中…' : '确认保存'}
          </button>
          <button
            type="button"
            onClick={() => setSaveOpen(false)}
            className="quiet-button px-2.5 py-1.5 text-xs"
          >
            取消
          </button>
        </form>
      )}
    </div>
  );
}
