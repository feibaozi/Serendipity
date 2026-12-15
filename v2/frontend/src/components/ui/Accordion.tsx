import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { ChevronDown } from 'lucide-react';
import { useTheme } from '../../features/theme/ThemeProvider';
import { cn } from './cn';
import { SoundEngine } from './SoundEngine';

export type AccordionType = 'multiple' | 'single';
export type AccordionVariant = 'card' | 'flush';

interface AccordionContextValue {
  type: AccordionType;
  variant: AccordionVariant;
  openIds: string[];
  toggleItem: (id: string) => void;
  registerTrigger: (id: string, el: HTMLButtonElement | null) => void;
  onTriggerKeyDown: (id: string, event: KeyboardEvent<HTMLButtonElement>) => void;
  baseId: string;
}

const AccordionContext = createContext<AccordionContextValue | null>(null);

const STORAGE_PREFIX = 'serendipity.accordion.';

function readPersistedIds(persistKey: string | undefined, fallback: string[]): string[] {
  if (!persistKey || typeof window === 'undefined') return fallback;
  try {
    const raw = window.localStorage.getItem(`${STORAGE_PREFIX}${persistKey}`);
    if (!raw) return fallback;
    const parsed: unknown = JSON.parse(raw);
    if (Array.isArray(parsed) && parsed.every((item): item is string => typeof item === 'string')) {
      return parsed;
    }
    return fallback;
  } catch {
    return fallback;
  }
}

function writePersistedIds(persistKey: string | undefined, ids: string[]): void {
  if (!persistKey || typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(`${STORAGE_PREFIX}${persistKey}`, JSON.stringify(ids));
  } catch {
    // Ignore storage quota or privacy-mode errors
  }
}

export interface AccordionProps {
  type?: AccordionType;
  collapsible?: boolean;
  value?: string[];
  defaultValue?: string[];
  onValueChange?: (nextOpenIds: string[]) => void;
  persistKey?: string;
  forceOpenIds?: string[];
  variant?: AccordionVariant;
  ariaLabel?: string;
  className?: string;
  children: ReactNode;
}

export function Accordion({
  type = 'multiple',
  collapsible = true,
  value,
  defaultValue = [],
  onValueChange,
  persistKey,
  forceOpenIds,
  variant = 'card',
  ariaLabel,
  className,
  children,
}: AccordionProps) {
  const baseId = useId();
  const isControlled = value !== undefined;

  const [internalOpenIds, setInternalOpenIds] = useState<string[]>(() => {
    const initial = readPersistedIds(persistKey, defaultValue);
    const merged = forceOpenIds?.length
      ? Array.from(new Set([...initial, ...forceOpenIds]))
      : initial;
    return type === 'single' ? merged.slice(0, 1) : merged;
  });

  // Merge programmatic/deep-link forceOpenIds into uncontrolled state when they change
  const forceKey = forceOpenIds?.join('|') || '';
  useEffect(() => {
    if (isControlled || !forceOpenIds?.length) return;
    setInternalOpenIds((prev) => {
      const missing = forceOpenIds.filter((id) => !prev.includes(id));
      if (!missing.length) return prev;
      const next = type === 'single' ? [missing[0]] : [...prev, ...missing];
      writePersistedIds(persistKey, next);
      return next;
    });
  }, [forceKey, isControlled, persistKey, type]);

  const openIds = isControlled ? value : internalOpenIds;

  const toggleItem = useCallback(
    (id: string) => {
      const currentlyOpen = openIds.includes(id);
      let next: string[];
      if (type === 'single') {
        if (currentlyOpen) {
          next = collapsible ? [] : [id];
        } else {
          next = [id];
        }
      } else {
        next = currentlyOpen ? openIds.filter((item) => item !== id) : [...openIds, id];
      }
      SoundEngine.play('tick');
      if (!isControlled) {
        setInternalOpenIds(next);
        writePersistedIds(persistKey, next);
      }
      onValueChange?.(next);
    },
    [collapsible, isControlled, onValueChange, openIds, persistKey, type],
  );

  const triggersRef = useRef<Map<string, HTMLButtonElement>>(new Map());
  const triggerOrderRef = useRef<string[]>([]);

  const registerTrigger = useCallback((id: string, el: HTMLButtonElement | null) => {
    if (el) {
      triggersRef.current.set(id, el);
      if (!triggerOrderRef.current.includes(id)) {
        triggerOrderRef.current.push(id);
      }
    } else {
      triggersRef.current.delete(id);
      triggerOrderRef.current = triggerOrderRef.current.filter((item) => item !== id);
    }
  }, []);

  const onTriggerKeyDown = useCallback((id: string, event: KeyboardEvent<HTMLButtonElement>) => {
    const enabledIds = triggerOrderRef.current.filter((itemId) => {
      const el = triggersRef.current.get(itemId);
      return Boolean(el && !el.disabled);
    });
    if (!enabledIds.length) return;
    const currentIndex = enabledIds.indexOf(id);
    if (currentIndex < 0) return;

    let targetIndex = -1;
    if (event.key === 'ArrowDown') {
      targetIndex = (currentIndex + 1) % enabledIds.length;
    } else if (event.key === 'ArrowUp') {
      targetIndex = (currentIndex - 1 + enabledIds.length) % enabledIds.length;
    } else if (event.key === 'Home') {
      targetIndex = 0;
    } else if (event.key === 'End') {
      targetIndex = enabledIds.length - 1;
    }

    if (targetIndex >= 0) {
      event.preventDefault();
      triggersRef.current.get(enabledIds[targetIndex])?.focus();
    }
  }, []);

  const ctx = useMemo<AccordionContextValue>(
    () => ({
      type,
      variant,
      openIds,
      toggleItem,
      registerTrigger,
      onTriggerKeyDown,
      baseId,
    }),
    [baseId, onTriggerKeyDown, openIds, registerTrigger, toggleItem, type, variant],
  );

  return (
    <AccordionContext.Provider value={ctx}>
      <div
        className={cn(
          'ui-accordion',
          variant === 'card' ? 'ui-accordion-card' : 'ui-accordion-flush',
          className,
        )}
        role="presentation"
        aria-label={ariaLabel}
        data-accordion-variant={variant}
      >
        {children}
      </div>
    </AccordionContext.Provider>
  );
}

export interface AccordionItemProps {
  id: string;
  title: ReactNode;
  subtitle?: ReactNode;
  icon?: ReactNode;
  badge?: ReactNode;
  headerActions?: ReactNode;
  disabled?: boolean;
  domId?: string;
  className?: string;
  contentClassName?: string;
  children: ReactNode;
}

export function AccordionItem({
  id,
  title,
  subtitle,
  icon,
  badge,
  headerActions,
  disabled = false,
  domId,
  className,
  contentClassName,
  children,
}: AccordionItemProps) {
  const ctx = useContext(AccordionContext);
  if (!ctx) {
    throw new Error('AccordionItem must be rendered inside <Accordion>');
  }

  const { reducedMotion } = useTheme();
  const isOpen = ctx.openIds.includes(id);
  const triggerId = `${ctx.baseId}-trigger-${id}`;
  const panelId = `${ctx.baseId}-panel-${id}`;

  const setTriggerRef = useCallback(
    (el: HTMLButtonElement | null) => {
      ctx.registerTrigger(id, el);
    },
    [ctx, id],
  );

  return (
    <section
      id={domId}
      className={cn('ui-accordion-item', className)}
      data-open={isOpen ? 'true' : 'false'}
      data-disabled={disabled ? 'true' : 'false'}
      data-accordion-item={id}
    >
      <div className="ui-accordion-header">
        <button
          ref={setTriggerRef}
          id={triggerId}
          type="button"
          className="ui-accordion-trigger"
          aria-expanded={isOpen}
          aria-controls={panelId}
          disabled={disabled}
          onClick={() => {
            if (!disabled) ctx.toggleItem(id);
          }}
          onKeyDown={(event) => ctx.onTriggerKeyDown(id, event)}
        >
          {icon && (
            <span className="ui-accordion-icon" aria-hidden="true">
              {icon}
            </span>
          )}
          <span className="ui-accordion-heading">
            <span className="ui-accordion-title-row">
              <span className="ui-accordion-title">{title}</span>
              {badge && <span className="ui-accordion-badge">{badge}</span>}
            </span>
            {subtitle && <span className="ui-accordion-subtitle">{subtitle}</span>}
          </span>
          <span
            className="ui-accordion-chevron"
            data-open={isOpen ? 'true' : 'false'}
            aria-hidden="true"
          >
            <ChevronDown size={17} />
          </span>
        </button>

        {headerActions && (
          <div
            className="ui-accordion-actions"
            onClick={(event) => event.stopPropagation()}
          >
            {headerActions}
          </div>
        )}
      </div>

      <AnimatePresence initial={false}>
        {isOpen && (
          <motion.div
            key={panelId}
            id={panelId}
            role="region"
            aria-labelledby={triggerId}
            className="ui-accordion-panel-wrap"
            initial={reducedMotion ? { opacity: 1, height: 'auto' } : { opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={reducedMotion ? { opacity: 0, height: 0 } : { opacity: 0, height: 0 }}
            transition={
              reducedMotion
                ? { duration: 0 }
                : { duration: 0.24, ease: [0.22, 1, 0.36, 1] }
            }
          >
            <div className={cn('ui-accordion-panel', contentClassName)}>
              {children}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  );
}
