import { useId, useRef, useEffect, type ReactNode } from "react";
export type Tab = {
  id: string;
  label: string;
  count?: string | number;
  urgent?: boolean;
};
export function TabBar({
  tabs,
  value,
  onChange,
  label,
  children,
}: {
  tabs: Tab[];
  value: string;
  onChange: (id: string) => void;
  label: string;
  children: ReactNode;
}) {
  const id = useId(),
    refs = useRef<(HTMLButtonElement | null)[]>([]);
  useEffect(() => {
    const active = refs.current[tabs.findIndex((tab) => tab.id === value)];
    const scroll = active?.parentElement?.parentElement;
    if (active && scroll)
      scroll.scrollLeft = Math.max(
        0,
        active.offsetLeft - scroll.offsetLeft - 12,
      );
  }, [value]);
  return (
    <>
      <div className="tab-scroll">
        <div className="orbit-tabs" role="tablist" aria-label={label}>
          {tabs.map((tab, i) => (
            <button
              key={tab.id}
              ref={(el) => {
                refs.current[i] = el;
              }}
              role="tab"
              aria-label={`${tab.label}${tab.count !== undefined ? ` ${tab.count}` : ""}`}
              id={`${id}-${tab.id}`}
              aria-controls={`${id}-panel`}
              aria-selected={value === tab.id}
              tabIndex={value === tab.id ? 0 : -1}
              onClick={() => onChange(tab.id)}
              onKeyDown={(e) => {
                const next =
                  e.key === "ArrowRight"
                    ? (i + 1) % tabs.length
                    : e.key === "ArrowLeft"
                      ? (i + tabs.length - 1) % tabs.length
                      : e.key === "Home"
                        ? 0
                        : e.key === "End"
                          ? tabs.length - 1
                          : -1;
                if (next >= 0) {
                  e.preventDefault();
                  refs.current[next]?.focus();
                  onChange(tabs[next].id);
                  refs.current[next]?.scrollIntoView?.({
                    block: "nearest",
                    inline: "nearest",
                  });
                }
              }}
            >
              {tab.label}
              {tab.count !== undefined && (
                <span className={`tab-count ${tab.urgent ? "urgent" : ""}`}>
                  {tab.count}
                </span>
              )}
            </button>
          ))}
        </div>
      </div>
      <div
        role="tabpanel"
        id={`${id}-panel`}
        aria-labelledby={`${id}-${value}`}
        tabIndex={0}
        className="tab-panel"
      >
        {children}
      </div>
    </>
  );
}
