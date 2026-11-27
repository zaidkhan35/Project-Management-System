import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { directory } from "../services/directory";
import { useApp } from "../lib/context";
import { human } from "../lib/utils";
import {
  Avatar,
  Combobox,
  EmptyState,
  ErrorState,
  SearchBox,
  Skeleton,
  StatCard,
} from "./ui";
export function EmployeeDirectory() {
  const a = useApp();
  const [search, setSearch] = useState(""),
    [q, setQ] = useState(""),
    [specialty, setSpecialty] = useState(""),
    [level, setLevel] = useState(""),
    [offset, setOffset] = useState(0);
  useEffect(() => {
    const timer = setTimeout(() => {
      setQ(search);
      setOffset(0);
    }, 250);
    return () => clearTimeout(timer);
  }, [search]);
  const result = useQuery({
    queryKey: ["directory", a.data.user.id, q, specialty, level, offset],
    queryFn: ({ signal }) => directory({ q, specialty, level, offset }, signal),
  });
  const total = useQuery({
    queryKey: ["directory-total", a.data.user.id],
    queryFn: ({ signal }) => directory({}, signal),
  });
  function clear() {
    setSearch("");
    setQ("");
    setSpecialty("");
    setLevel("");
    setOffset(0);
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">Good work is a team effort</span>
          <h1>Team directory</h1>
          <p>
            Find colleagues by name, specialty, or level. Contact and account
            details are private.
          </p>
        </div>
      </div>
      <div className="stats-grid three">
        <StatCard
          label="Team members"
          value={total.data?.total ?? "—"}
          detail="People available in the team directory"
        />
        <StatCard
          label="Specialties"
          value={a.data.specialties.filter((s) => s.is_active).length}
          detail="Active disciplines"
        />
      </div>
      <section className="card">
        <div className="filter-row">
          <SearchBox
            value={search}
            onChange={setSearch}
            placeholder="Search name or specialty…"
          />
          <Combobox
            label="Specialty"
            value={specialty}
            onChange={(v) => {
              setSpecialty(v);
              setOffset(0);
            }}
            options={[
              { value: "", label: "All specialties" },
              ...a.data.specialties.map((s) => ({
                value: String(s.id),
                label: s.name,
              })),
            ]}
          />
          <Combobox
            label="Level"
            value={level}
            onChange={(v) => {
              setLevel(v);
              setOffset(0);
            }}
            options={[
              { value: "", label: "All levels" },
              { value: "senior", label: "Senior" },
              { value: "junior", label: "Junior" },
            ]}
          />
        </div>
        {result.isPending ? (
          <Skeleton />
        ) : result.error ? (
          <ErrorState error={result.error} retry={() => result.refetch()} />
        ) : !result.data.items.length ? (
          <EmptyState
            title={`No teammates match ${q ? `“${q}”` : "these filters"}`}
            description="Try a different name, specialty, or level."
            action={
              <button className="button secondary" onClick={clear}>
                Clear filters
              </button>
            }
          />
        ) : (
          <>
            <p role="status">{result.data.total} matching team members</p>
            <div className="specialty-grid">
              {result.data.items.map((p) => (
                <article key={p.id} className="specialty-card">
                  <div className="person">
                    <Avatar name={p.full_name} />
                    <strong>{p.full_name}</strong>
                  </div>
                  <p>
                    {human(p.role)}
                    {p.seniority ? ` · ${human(p.seniority)}` : ""}
                  </p>
                  <small>{p.specialty_name ?? "Management"}</small>
                </article>
              ))}
            </div>
            <div className="form-actions">
              <button
                className="button secondary"
                disabled={!offset}
                onClick={() => setOffset(Math.max(0, offset - 20))}
              >
                Previous
              </button>
              <span>
                Page {Math.floor(offset / 20) + 1} of{" "}
                {Math.max(1, Math.ceil(result.data.total / 20))}
              </span>
              <button
                className="button secondary"
                disabled={offset + 20 >= result.data.total}
                onClick={() => setOffset(offset + 20)}
              >
                Next
              </button>
            </div>
          </>
        )}
      </section>
    </>
  );
}
