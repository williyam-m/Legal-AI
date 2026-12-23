"""Import every ORM model so SQLAlchemy metadata (and Alembic) sees the complete schema."""
from app.core.database import Base
from app.modules.assistant.models import AssistantAction, AssistantSettings, Outreach
from app.modules.auth.models import RefreshToken, User
from app.modules.calendar.models import CalendarConnection, CalendarEvent
from app.modules.calls.models import Call
from app.modules.cases.fee_models import FeeEntry, Invoice, Payment
from app.modules.cases.models import Case, CaseEvent, CaseNote, CaseTask, CourtRecord, Hearing
from app.modules.cases.operations_models import Contract, Dispatch, PracticeTemplate, WorkflowRun
from app.modules.chat.models import Conversation, ConversationParticipant, Message
from app.modules.documents.models import Document
from app.modules.engagements.models import Engagement
from app.modules.handovers.models import Handover
from app.modules.knowledge.models import KnowledgeArticle, KnowledgeChunk
from app.modules.lawyers.models import LawyerProfile, LawyerReview
from app.modules.memory.models import CaseMemory, MemoryItem
from app.modules.notifications.models import Notification
from app.modules.studio.models import Analysis, Authority, CaseProof, Draft, DraftSignature, DraftTemplate, DraftVersion, LibraryTopic, Playbook
from app.modules.tenants.models import Tenant, TenantMember

__all__ = [
    "Contract", "Dispatch", "PracticeTemplate", "WorkflowRun",
    "FeeEntry", "Invoice", "Payment",
    "Authority", "CourtRecord", "DraftSignature",
    "Analysis", "AssistantAction", "AssistantSettings", "Base", "CalendarConnection", "CalendarEvent", "Call",
    "Case", "CaseEvent", "CaseMemory", "CaseNote", "CaseProof", "CaseTask", "Conversation",
    "ConversationParticipant", "Document", "Draft", "DraftTemplate", "DraftVersion", "Engagement", "Handover", "Hearing",
    "KnowledgeArticle", "KnowledgeChunk", "LibraryTopic", "LawyerProfile", "LawyerReview", "MemoryItem", "Message",
    "Notification", "Outreach", "Playbook", "RefreshToken", "Tenant", "TenantMember", "User",
]
