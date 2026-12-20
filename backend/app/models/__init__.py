# Import every model here so Alembic autogenerate can see it.
from app.models.meeting import Meeting, MeetingTask
from app.models.notification import EmailOutbox, Notification
from app.models.milestone import Deliverable, GroupMilestone, MilestoneTemplate, Phase
from app.models.proposal import FeedbackComment, FeedbackThread, Proposal, ProposalSection, ProposalVersion, ReviewStatus
from app.models.semester import Semester
from app.models.novelty import NoveltyAlert, NoveltyRun, RunStatus
from app.models.supervision import AllocationEvent, FacultyPaper, FacultyProfile, RequestState, SupervisionSettings, SupervisorRequest
from app.models.thesis import Thesis, ThesisStatus, TitleChange
from app.models.user import Role, User
from app.models.expense import Budget, Expense, ExpenseCategory, ExpenseStatus
from app.models.group import Group, GroupMember, Invitation, InvitationStatus, StudentProfile
from app.models.work_log import WorkLog
from app.models.rubric import Rubric, RubricCriterion
from app.models.extension import ExtensionRequest, ExtensionState

__all__ = [
    "Deliverable", "EmailOutbox", "ExtensionRequest", "ExtensionState", "FacultyPaper", "FacultyProfile", "FeedbackComment", "FeedbackThread", "GroupMilestone", "Meeting", "MeetingTask", "MilestoneTemplate", "Notification", "NoveltyAlert", "NoveltyRun", "Phase", "Proposal", "ProposalSection", "ProposalVersion", "ReviewStatus", "Role", "Rubric", "RubricCriterion", "RunStatus", "Semester", "Thesis", "ThesisStatus", "TitleChange", "User", "WorkLog",
]
