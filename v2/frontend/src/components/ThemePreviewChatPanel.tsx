import { MessageCircle, Send } from 'lucide-react';
import { useEffect, useState } from 'react';

import { sendThemePreviewChat, type ThemePreviewMessage } from '../api/client';

interface ThemePreviewChatPanelProps {
  domainId: string;
  themeId: string;
  themeName: string;
}

export function ThemePreviewChatPanel({ domainId, themeId, themeName }: ThemePreviewChatPanelProps) {
  const [messages, setMessages] = useState<ThemePreviewMessage[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [caption, setCaption] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setMessages([]);
    setInput('');
    setCaption('');
    setError(null);
  }, [domainId, themeId]);

  function submit() {
    const userMessage = input.trim();
    if (!userMessage || loading) return;
    const history = messages.slice(-8);
    setMessages((current) => [...current, { role: 'user', content: userMessage }]);
    setInput('');
    setLoading(true);
    setError(null);
    sendThemePreviewChat(domainId, themeId, userMessage, history)
      .then((result) => {
        const data = result.data;
        if (!result.ok || !data || data.status !== 'success') {
          const message = data?.message || result.error || '当前模型暂时不可用，请稍后重试。';
          setError(message);
          setMessages((current) => [...current, { role: 'assistant', content: `题材解读暂时不可用：${message}` }]);
          return;
        }
        setCaption(data.caption || 'V2 LLM 解读');
        setMessages((current) => [...current, { role: 'assistant', content: data.content || '当前模型没有返回可展示内容。' }]);
      })
      .catch(() => {
        const message = 'V2 LLM 服务暂时不可用，请稍后重试。';
        setError(message);
        setMessages((current) => [...current, { role: 'assistant', content: `题材解读暂时不可用：${message}` }]);
      })
      .finally(() => setLoading(false));
  }

  return (
    <section className="theme-preview-chat-panel" aria-label="题材事实解读">
      <div className="theme-preview-chat-head">
        <div>
          <span className="eyebrow"><MessageCircle size={15} /> V2 事实解读</span>
          <strong>询问 {themeName}</strong>
        </div>
        <small>只基于当前页面数据</small>
      </div>
      {caption && <div className="theme-preview-chat-caption">{caption}</div>}
      {error && <div className="theme-preview-chat-error">{error}</div>}
      <div className="theme-preview-chat-messages">
        {!messages.length && <p className="muted">可以询问走强原因、评分依据、数据缺口或后续观察点。</p>}
        {messages.map((message, index) => (
          <div className={`theme-preview-chat-message ${message.role}`} key={`${message.role}-${index}`}>
            <span>{message.role === 'user' ? '你' : 'V2'}</span>
            <p>{message.content}</p>
          </div>
        ))}
        {loading && <div className="theme-preview-chat-loading">正在整理当前题材事实…</div>}
      </div>
      <div className="theme-preview-chat-input-row">
        <input
          value={input}
          maxLength={2000}
          placeholder="输入关于当前题材的问题"
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey) {
              event.preventDefault();
              submit();
            }
          }}
          disabled={loading}
        />
        <button type="button" onClick={submit} disabled={loading || !input.trim()} title="发送问题">
          <Send size={15} />
          <span>发送</span>
        </button>
      </div>
    </section>
  );
}
