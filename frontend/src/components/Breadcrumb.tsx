import { Fragment } from "react";
import { Link } from "react-router-dom";
export function Breadcrumb({
  items,
}: {
  items: { label: string; to?: string }[];
}) {
  const render = (item: (typeof items)[number]) =>
    item.to ? (
      <Link to={item.to}>{item.label}</Link>
    ) : (
      <span aria-current="page">{item.label}</span>
    );
  return (
    <nav aria-label="Breadcrumb" className="orbit-breadcrumb">
      <ol>
        {items.map((item, i) => (
          <Fragment key={i}>
            <li
              className={i > 0 && i < items.length - 2 ? "crumb-middle" : ""}
              title={item.label}
            >
              {i > 0 && <span aria-hidden="true">/</span>}
              {render(item)}
            </li>
            {i === 0 && items.length > 3 && (
              <li className="crumb-collapse">
                <details>
                  <summary aria-label="Show parent pages">…</summary>
                  {items.slice(1, -2).map((parent, j) => (
                    <div key={j}>{render(parent)}</div>
                  ))}
                </details>
              </li>
            )}
          </Fragment>
        ))}
      </ol>
    </nav>
  );
}
