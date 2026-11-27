import { useState } from "react";
import { MoreHorizontal, ArrowRight } from "lucide-react";
import { useApp } from "../lib/context";
import { Modal, SearchBox } from "./ui";
import type { Row } from "../services/types";
export function WorkflowMenu({
  area,
  context = {},
  names,
}: {
  area: string;
  context?: Row;
  names?: string[];
}) {
  const a = useApp();
  const [open, setOpen] = useState(false),
    [q, setQ] = useState("");
  const list = a.operations.filter(
    (o) =>
      o.area === area &&
      (!names || names.includes(o.name)) &&
      o.label.toLowerCase().includes(q.toLowerCase()),
  );
  return (
    <>
      <button className="button secondary" onClick={() => setOpen(true)}>
        <MoreHorizontal size={17} />
        More actions
      </button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={`${area} workflows`}
        description="Choose what you want to do. Existing records are selected by name."
      >
        <SearchBox value={q} onChange={setQ} placeholder="Find a workflow…" />
        <div className="workflow-list">
          {list.map((o) => (
            <button
              key={o.key}
              onClick={() => {
                setOpen(false);
                a.open(o.name, context);
              }}
            >
              <span>{o.label}</span>
              <ArrowRight size={16} />
            </button>
          ))}
        </div>
      </Modal>
    </>
  );
}
