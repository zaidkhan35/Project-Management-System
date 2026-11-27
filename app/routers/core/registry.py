"""All router registration in one place. Include each router once."""

from fastapi import FastAPI
from app.routers.employee_directory import router as employee_directory_router

from app.routers.holidays import router as holidays_router
from app.routers.leaves import router as leaves_router
from app.routers.task_coverage import router as task_coverage_router
from app.routers.report_requirements import router as report_requirements_router
from app.routers.daily_reports import router as daily_reports_router
from app.routers.report_reviewers import router as report_reviewers_router
from app.routers.report_submission import router as report_submission_router
from app.routers.report_reviews import router as report_reviews_router
from app.routers.report_corrections import router as report_corrections_router
from app.routers.report_contributions import router as report_contributions_router
from app.routers.report_feed import router as report_feed_router
from app.routers.report_status import router as report_status_router
from app.routers.report_requirement_coverage import (
    router as report_requirement_coverage_router,
)
from app.routers.notifications import router as notifications_router
from app.routers.email_jobs import router as email_jobs_router
from app.routers.email_job_resolution import router as email_job_resolution_router
from app.routers.invitation_reissue import router as invitation_reissue_router
from app.routers.invitation_history import router as invitation_history_router
from app.routers.password_reset import router as password_reset_router

from app.routers.core.system import router as core_system_router
from app.routers.core.authentication import router as core_authentication_router
from app.routers.core.specialties import router as core_specialties_router
from app.routers.core.invitations import router as core_invitations_router
from app.routers.core.users import router as core_users_router
from app.routers.core.projects import router as core_projects_router
from app.routers.core.project_memberships import (
    router as core_project_memberships_router,
)
from app.routers.core.tasks import router as core_tasks_router
from app.routers.core.subtasks import router as core_subtasks_router
from app.routers.core.task_progress import router as core_task_progress_router
from app.routers.core.task_submissions import router as core_task_submissions_router
from app.routers.core.task_reviews import router as core_task_reviews_router
from app.routers.core.task_assignments import router as core_task_assignments_router
from app.routers.core.task_reviewers import router as core_task_reviewers_router
from app.routers.core.project_progress import router as core_project_progress_router
from app.routers.core.comments import router as core_comments_router
from app.routers.core.blockers import router as core_blockers_router
from app.routers.task_archive import router as task_archive_router



def register_routers(app: FastAPI) -> None:
    app.include_router(employee_directory_router)
    app.include_router(holidays_router)
    app.include_router(leaves_router)
    app.include_router(task_coverage_router)

    app.include_router(report_requirements_router)
    app.include_router(daily_reports_router)
    app.include_router(report_reviewers_router)
    app.include_router(report_submission_router)
    app.include_router(report_reviews_router)
    app.include_router(report_corrections_router)
    app.include_router(report_contributions_router)
    app.include_router(report_feed_router)
    app.include_router(report_status_router)
    app.include_router(report_requirement_coverage_router)

    app.include_router(notifications_router)
    app.include_router(email_jobs_router)
    app.include_router(email_job_resolution_router)

    app.include_router(invitation_reissue_router)
    app.include_router(invitation_history_router)
    app.include_router(password_reset_router)

    app.include_router(core_system_router)
    app.include_router(core_authentication_router)
    app.include_router(core_specialties_router)
    app.include_router(core_invitations_router)
    app.include_router(core_users_router)
    app.include_router(core_projects_router)
    app.include_router(core_project_memberships_router)
    app.include_router(core_tasks_router)
    app.include_router(core_subtasks_router)
    app.include_router(core_task_progress_router)
    app.include_router(core_task_submissions_router)
    app.include_router(core_task_reviews_router)
    app.include_router(core_task_assignments_router)
    app.include_router(core_task_reviewers_router)
    app.include_router(core_project_progress_router)
    app.include_router(core_comments_router)
    app.include_router(core_blockers_router)
    app.include_router(task_archive_router)