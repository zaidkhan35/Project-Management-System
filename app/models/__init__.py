"""Register every table on database.Base and expose stable model imports."""

from database import Base
from .enums import (
    UserRole,
    Seniority,
    ProjectStatus,
    TaskPriority,
    TaskStatus,
    ReviewDecision,
    BlockerStatus,
    RequirementState,
    ReportType,
    LeaveType,
    LeaveSource,
    LeaveStatus,
    CoverageStatus,
    NotificationChannel,
    DeliveryStatus,
    JobStatus,
)
from .specialty import Specialty
from .user import User
from .project import Project
from .project_membership import ProjectMembership
from .task import Task
from .task_submission import TaskSubmission
from .task_review import TaskReview
from .task_progress_update import TaskProgressUpdate
from .task_assignment_history import TaskAssignmentHistory
from .comment import Comment
from .blocker import Blocker
from .project_scope_event import ProjectScopeEvent
from .report_requirement import ReportRequirement
from .daily_report import DailyReport
from .report_revision import ReportRevision
from .report_entry import ReportEntry
from .report_entry_review import ReportEntryReview
from .report_contribution import ReportContribution
from .leave_request import LeaveRequest
from .office_holiday import OfficeHoliday
from .task_coverage import TaskCoverage
from .notification import Notification
from .notification_delivery import NotificationDelivery
from .background_job import BackgroundJob
from .audit_event import AuditEvent
from .account_invitation import AccountInvitation
from .auth_session import AuthSession
from .password_reset_token import PasswordResetToken
from .mfa_credential import MFACredential
from .mfa_recovery_code import MFARecoveryCode

__all__ = ['Base', 'UserRole', 'Seniority', 'ProjectStatus', 'TaskPriority', 'TaskStatus', 'ReviewDecision', 'BlockerStatus', 'RequirementState', 'ReportType', 'LeaveType', 'LeaveSource', 'LeaveStatus', 'CoverageStatus', 'NotificationChannel', 'DeliveryStatus', 'JobStatus', 'Specialty', 'User', 'Project', 'ProjectMembership', 'Task', 'TaskSubmission', 'TaskReview', 'TaskProgressUpdate', 'TaskAssignmentHistory', 'Comment', 'Blocker', 'ProjectScopeEvent', 'ReportRequirement', 'DailyReport', 'ReportRevision', 'ReportEntry', 'ReportEntryReview', 'ReportContribution', 'LeaveRequest', 'OfficeHoliday', 'TaskCoverage', 'Notification', 'NotificationDelivery', 'BackgroundJob', 'AuditEvent', 'AccountInvitation', 'AuthSession', 'PasswordResetToken', 'MFACredential', 'MFARecoveryCode']
