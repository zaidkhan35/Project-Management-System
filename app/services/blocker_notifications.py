"""Atomic in-app events. The caller owns the transaction; never commit here."""
from sqlalchemy import select
from model import Notification, Project, Task, TaskAssignmentHistory, User

def recipients(event, *, actor, responsible, reporter, assignee, manager):
    roles = (responsible, manager) if event == "blocker_created" else (reporter, assignee, manager)
    return {person for person in roles if person is not None and person != actor}

def emit_blocker_notifications(db, blocker, actor, event, project_id):
    project = db.get(Project, project_id)
    task = db.get(Task, blocker.task_id) if blocker.task_id else None
    owner = db.scalar(select(TaskAssignmentHistory.new_assignee).where(
        TaskAssignmentHistory.task_id == blocker.task_id).order_by(
        TaskAssignmentHistory.sequence_number.desc()).limit(1)) if task else None
    targets = recipients(event, actor=actor.id, responsible=blocker.responsible_user_id,
        reporter=blocker.reported_by, assignee=owner, manager=project.created_by)
    for recipient in sorted(targets):
        person = db.get(User, recipient)
        if not person or not person.is_active:
            continue
        subject = f"{task.title} in {project.name}" if task else project.name
        action = "reported a blocker on" if event == "blocker_created" else "resolved a blocker on"
        responsibility = " You are responsible for helping resolve it." if event == "blocker_created" and recipient == blocker.responsible_user_id else ""
        db.add(Notification(recipient_id=recipient, actor_id=actor.id, blocker_id=blocker.id,
            event_type=event, message=f"{actor.full_name} {action} {subject}.{responsibility}",
            task_id=blocker.task_id, project_id=None if task else project.id,
            deduplication_key=f"{event}:blocker:{blocker.id}:recipient:{recipient}"))
