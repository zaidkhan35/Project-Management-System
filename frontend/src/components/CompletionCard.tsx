import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useApp } from "../lib/context";
import { Combobox } from "./ui";
import { ProgressCard } from "./ProgressCard";
export function CompletionCard() {
  const a = useApp(),
    nav = useNavigate(),
    [project, setProject] = useState("");
  const projects = a.data.projects.filter((p) => p.status !== "archived");
  return (
    <section className="card">
      <Combobox
        label="Progress scope"
        value={project}
        onChange={setProject}
        options={[
          { value: "", label: "All accessible non-archived projects" },
          ...projects.map((p) => ({ value: String(p.id), label: p.name })),
        ]}
      />
      <ProgressCard
        projectIds={projects
          .filter((p) => !project || String(p.id) === project)
          .map((p) => p.id)}
        scope={
          project
            ? a.project(Number(project))
            : "Overall · all accessible non-archived projects"
        }
        onBlocked={() =>
          nav(
            `/tasks?mine=false&blocked=true${project ? "&project=" + project : ""}`,
          )
        }
      />
    </section>
  );
}
