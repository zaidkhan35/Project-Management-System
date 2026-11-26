"""Shared fixed choices. Values and enum names match the original model.py."""

import enum


class UserRole(str, enum.Enum):
    admin_manager = "admin_manager"
    employee = "employee"


class Seniority(str, enum.Enum):
    senior = "senior"
    junior = "junior"


class ProjectStatus(str, enum.Enum):
    planned = "planned"
    active = "active"
    completed = "completed"
    archived = "archived"


class TaskPriority(str, enum.Enum):
    low = "low"
    medium = "medium"
    high = "high"
    urgent = "urgent"


class TaskStatus(str, enum.Enum):
    todo = "todo"
    in_progress = "in_progress"
    in_review = "in_review"
    done = "done"


class ReviewDecision(str, enum.Enum):
    approved = "approved"
    changes_requested = "changes_requested"


class BlockerStatus(str, enum.Enum):
    open = "open"
    resolved = "resolved"


class RequirementState(str, enum.Enum):
    required = "required"
    exempt = "exempt"


class ReportType(str, enum.Enum):
    junior_update = "junior_update"
    senior_report = "senior_report"


class LeaveType(str, enum.Enum):
    full_day = "full_day"
    half_day = "half_day"


class LeaveSource(str, enum.Enum):
    system = "system"
    email = "email"


class LeaveStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"


class CoverageStatus(str, enum.Enum):
    scheduled = "scheduled"
    active = "active"
    returned = "returned"
    completed = "completed"
    cancelled = "cancelled"


class NotificationChannel(str, enum.Enum):
    email = "email"
    in_app = "in_app"


class DeliveryStatus(str, enum.Enum):
    pending = "pending"
    sent = "sent"
    failed = "failed"


class JobStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"
