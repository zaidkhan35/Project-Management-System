export type Row = Record<string, any>;
export interface User extends Row {
  id: number;
  full_name: string;
  email?: string;
  role: "admin_manager" | "employee";
  seniority: "senior" | "junior" | null;
  specialty_id: number | null;
  is_active?: boolean;
}
export interface Project extends Row {
  id: number;
  name: string;
  status: string;
  start_date: string;
  target_end_date: string;
  description: string | null;
}
export interface Task extends Row {
  id: number;
  title: string;
  project_id: number;
  parent_task_id?: number;
  assignee_id: number;
  reviewer_id?: number;
  status: string;
  priority: string;
  due_at: string;
  progress_percent: number;
}
export interface Workspace {
  user: User;
  projects: Project[];
  tasks: Task[];
  people: User[];
  specialties: Row[];
  memberships: Row[];
  directoryAvailable: boolean;
}
export interface Schema extends Row {
  $ref?: string;
  type?: string;
  properties?: Record<string, Schema>;
  required?: string[];
  items?: Schema;
  anyOf?: Schema[];
  allOf?: Schema[];
  enum?: any[];
}
export interface Spec {
  paths: Record<string, Row>;
  components: { schemas: Record<string, Schema> };
}
export interface Operation {
  key: string;
  method: string;
  path: string;
  name: string;
  label: string;
  area: string;
  role: "all" | "employee" | "senior" | "manager";
  parameters: Row[];
  body?: Schema;
}
export interface Choice {
  value: string;
  label: string;
  detail?: string;
  disabled?: boolean;
}
