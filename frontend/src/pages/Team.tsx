import { EmployeeDirectory } from "../components/EmployeeDirectory";
import { useState } from "react";
import { Mail, Plus, Users, UserCheck } from "lucide-react";
import { useApp } from "../lib/context";
import {
  Avatar,
  Combobox,
  Drawer,
  StatCard,
  StatusPill,
} from "../components/ui";
import { DataTable } from "../components/DataTable";
import { WorkflowMenu } from "../components/WorkflowMenu";
import type { User } from "../services/types";
import { human } from "../lib/utils";
export default function Team() {
  const a = useApp();
  const [person, setPerson] = useState<User | null>(null),
    [specialty, setSpecialty] = useState("");
  const manager = a.data.user.role === "admin_manager";
  const members = a.data.people.filter(
    (p) => !specialty || String(p.specialty_id) === specialty,
  );
  if (!manager) return <EmployeeDirectory />;
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">Good work is a team effort</span>
          <h1>People & specialties</h1>
          <p>A familiar face for every responsibility.</p>
        </div>
        <div className="heading-actions">
          <WorkflowMenu area="Team" />
          {manager && (
            <button
              className="button primary"
              onClick={() =>
                a.open("create_account_invitation", {}, { role: "employee" })
              }
            >
              <Plus size={17} />
              Invite teammate
            </button>
          )}
        </div>
      </div>
      {!a.data.directoryAvailable && (
        <p className="notice">
          Your account can view its own profile. A named employee directory for
          other employees is not exposed by the current API. Managers can see
          and manage the full team.
        </p>
      )}
      <div className="stats-grid three">
        <StatCard
          label="Visible people"
          value={a.data.people.length}
          icon={<Users size={18} />}
          detail={
            a.data.directoryAvailable
              ? "Workspace directory"
              : "Your profile only"
          }
        />
        <StatCard
          label="Active accounts"
          value={a.data.people.filter((p) => p.is_active).length}
          icon={<UserCheck size={18} />}
          detail="In the visible directory"
        />
        <StatCard
          label="Specialties"
          value={a.data.specialties.filter((s) => s.is_active).length}
          detail="Active disciplines"
        />
      </div>
      <section className="card">
        <div className="filter-row">
          <Combobox
            label="Specialty"
            value={specialty}
            onChange={setSpecialty}
            options={[
              { value: "", label: "All specialties" },
              ...a.data.specialties.map((s) => ({
                value: String(s.id),
                label: s.name,
              })),
            ]}
            onCreate={manager ? () => a.open("create_specialty") : undefined}
            createLabel="Create specialty"
          />
        </div>
        <DataTable
          name={`Team-${a.data.user.id}`}
          rows={members.map((p) => ({
            ...p,
            specialtyName:
              a.data.specialties.find((s) => s.id === p.specialty_id)?.name ??
              "Management",
          }))}
          columns={[
            {
              accessorKey: "full_name",
              header: "Teammate",
              cell: ({ row }) => (
                <button
                  className="person row-link"
                  onClick={() => setPerson(row.original as User)}
                >
                  <Avatar name={row.original.full_name} />
                  <span>
                    <strong>{row.original.full_name}</strong>
                    <small>{row.original.email}</small>
                  </span>
                </button>
              ),
            },
            {
              accessorKey: "role",
              header: "Role",
              cell: ({ getValue }) => human(getValue()),
            },
            {
              accessorKey: "seniority",
              header: "Level",
              cell: ({ getValue }) => (getValue() ? human(getValue()) : "—"),
            },
            { accessorKey: "specialtyName", header: "Specialty" },
            {
              accessorKey: "is_active",
              header: "Account",
              cell: ({ getValue }) => (
                <StatusPill value={getValue() ? "active" : "inactive"} />
              ),
            },
          ]}
        />
      </section>
      <section className="card">
        <div className="section-heading">
          <h2>Specialties</h2>
          {manager && (
            <button
              className="button secondary"
              onClick={() => a.open("create_specialty")}
            >
              <Plus size={15} />
              New specialty
            </button>
          )}
        </div>
        <div className="specialty-grid">
          {a.data.specialties.map((s) => (
            <div className="specialty-card" key={s.id}>
              <strong>{s.name}</strong>
              <StatusPill value={s.is_active ? "active" : "inactive"} />
              {manager && (
                <div>
                  <button
                    className="text-button"
                    onClick={() =>
                      a.open(
                        "rename_specialty",
                        { specialty_id: s.id },
                        { name: s.name },
                      )
                    }
                  >
                    Rename
                  </button>
                  <button
                    className="text-button"
                    onClick={() =>
                      a.open(
                        "change_specialty_status",
                        { specialty_id: s.id },
                        { is_active: !s.is_active },
                      )
                    }
                  >
                    {s.is_active ? "Deactivate" : "Activate"}
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      </section>
      {person && (
        <Drawer
          open
          onClose={() => setPerson(null)}
          title={person.full_name}
          description={person.email}
        >
          <div className="profile-summary">
            <Avatar name={person.full_name} />
            <StatusPill value={person.is_active ? "active" : "inactive"} />
          </div>
          <p>
            {human(person.role)}
            {person.seniority ? ` · ${human(person.seniority)}` : ""}
          </p>
          <h3>Assigned work</h3>
          {a.data.tasks
            .filter((t) => t.assignee_id === person.id)
            .map((t) => (
              <div className="team-row" key={t.id}>
                <span>{t.title}</span>
                <StatusPill value={t.status} />
              </div>
            ))}
          {manager && (
            <div className="action-grid">
              <button
                className="button secondary"
                onClick={() =>
                  a.open("list_account_invitations_endpoint", {
                    user_id: person.id,
                  })
                }
              >
                <Mail size={16} />
                Invitation history
              </button>
              <button
                className="button secondary"
                onClick={() =>
                  a.open("reissue_invitation_endpoint", { user_id: person.id })
                }
              >
                Reissue invitation
              </button>
              {person.role === "employee" && (
                <button
                  className={`button secondary ${person.is_active ? "danger" : ""}`}
                  onClick={() =>
                    a.open(
                      person.is_active
                        ? "deactivate_employee"
                        : "reactivate_employee",
                      { user_id: person.id },
                    )
                  }
                >
                  {person.is_active
                    ? "Deactivate account"
                    : "Reactivate account"}
                </button>
              )}
            </div>
          )}
        </Drawer>
      )}
    </>
  );
}
