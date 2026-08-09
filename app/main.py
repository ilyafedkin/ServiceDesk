from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Field as SQLField, Session, SQLModel, create_engine, select


app = FastAPI(title="ServiceDesk API", version="0.1.0")


class Role(str, Enum):
    user = "user"
    client_representative = "client_representative"
    engineer = "engineer"
    support_manager = "support_manager"
    admin = "admin"
    auditor = "auditor"


class TicketStatus(str, Enum):
    new = "new"
    in_progress = "in_progress"
    waiting_user = "waiting_user"
    resolved = "resolved"
    closed = "closed"
    reopened = "reopened"
    rejected = "rejected"


class TicketPriority(str, Enum):
    p1 = "p1"
    p2 = "p2"
    p3 = "p3"
    p4 = "p4"
    p5 = "p5"


class Client(SQLModel, table=True):
    id: Optional[int] = SQLField(default=None, primary_key=True)
    name: str
    timezone: str = "UTC"


class User(SQLModel, table=True):
    id: Optional[int] = SQLField(default=None, primary_key=True)
    full_name: str
    email: str
    client_id: int = SQLField(foreign_key="client.id")
    role: Role = Role.user


class Ticket(SQLModel, table=True):
    id: Optional[int] = SQLField(default=None, primary_key=True)
    title: str
    description: str
    client_id: int = SQLField(foreign_key="client.id")
    requester_id: int = SQLField(foreign_key="user.id")
    assignee_id: Optional[int] = SQLField(default=None, foreign_key="user.id")
    status: TicketStatus = TicketStatus.new
    priority: TicketPriority = TicketPriority.p3
    created_at: datetime = SQLField(default_factory=lambda: datetime.now(timezone.utc))
    first_response_due_at: datetime = SQLField(default_factory=lambda: datetime.now(timezone.utc) + timedelta(hours=2))
    resolve_due_at: datetime = SQLField(default_factory=lambda: datetime.now(timezone.utc) + timedelta(days=2))


class Comment(SQLModel, table=True):
    id: Optional[int] = SQLField(default=None, primary_key=True)
    ticket_id: int = SQLField(foreign_key="ticket.id")
    author_id: int = SQLField(foreign_key="user.id")
    body: str
    is_internal: bool = False
    created_at: datetime = SQLField(default_factory=lambda: datetime.now(timezone.utc))


class AuditLog(SQLModel, table=True):
    id: Optional[int] = SQLField(default=None, primary_key=True)
    actor_role: str
    action: str
    entity: str
    entity_id: int
    created_at: datetime = SQLField(default_factory=lambda: datetime.now(timezone.utc))


class ClientCreate(BaseModel):
    name: str
    timezone: str = "UTC"


class UserCreate(BaseModel):
    full_name: str
    email: str
    client_id: int
    role: Role = Role.user


class TicketCreate(BaseModel):
    title: str
    description: str
    client_id: int
    requester_id: int
    priority: TicketPriority = TicketPriority.p3


class TicketUpdate(BaseModel):
    status: Optional[TicketStatus] = None
    assignee_id: Optional[int] = None
    priority: Optional[TicketPriority] = None


class CommentCreate(BaseModel):
    body: str = Field(min_length=1)
    is_internal: bool = False


engine = create_engine("sqlite:///servicedesk.db", echo=False)


def init_db():
    SQLModel.metadata.create_all(engine)


def get_session():
    with Session(engine) as session:
        yield session


def get_role(x_role: str = Header(default="user")) -> Role:
    try:
        return Role(x_role)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid X-Role") from exc


def log_action(session: Session, role: Role, action: str, entity: str, entity_id: int):
    session.add(AuditLog(actor_role=role.value, action=action, entity=entity, entity_id=entity_id))
    session.commit()


@app.on_event("startup")
def on_startup():
    init_db()


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}


@app.post("/api/v1/clients", response_model=Client)
def create_client(payload: ClientCreate, role: Role = Depends(get_role), session: Session = Depends(get_session)):
    if role not in {Role.admin, Role.support_manager}:
        raise HTTPException(status_code=403, detail="Forbidden")
    obj = Client(**payload.model_dump())
    session.add(obj)
    session.commit()
    session.refresh(obj)
    log_action(session, role, "create", "client", obj.id)
    return obj


@app.post("/api/v1/users", response_model=User)
def create_user(payload: UserCreate, role: Role = Depends(get_role), session: Session = Depends(get_session)):
    if role not in {Role.admin, Role.support_manager}:
        raise HTTPException(status_code=403, detail="Forbidden")
    obj = User(**payload.model_dump())
    session.add(obj)
    session.commit()
    session.refresh(obj)
    log_action(session, role, "create", "user", obj.id)
    return obj


@app.post("/api/v1/tickets", response_model=Ticket)
def create_ticket(payload: TicketCreate, role: Role = Depends(get_role), session: Session = Depends(get_session)):
    obj = Ticket(**payload.model_dump())
    session.add(obj)
    session.commit()
    session.refresh(obj)
    log_action(session, role, "create", "ticket", obj.id)
    return obj


@app.get("/api/v1/tickets", response_model=list[Ticket])
def list_tickets(client_id: Optional[int] = None, role: Role = Depends(get_role), session: Session = Depends(get_session)):
    query = select(Ticket)
    if role == Role.client_representative and client_id is not None:
        query = query.where(Ticket.client_id == client_id)
    return list(session.exec(query).all())


@app.patch("/api/v1/tickets/{ticket_id}", response_model=Ticket)
def update_ticket(ticket_id: int, payload: TicketUpdate, role: Role = Depends(get_role), session: Session = Depends(get_session)):
    if role not in {Role.engineer, Role.support_manager, Role.admin}:
        raise HTTPException(status_code=403, detail="Forbidden")
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        setattr(ticket, key, value)
    session.add(ticket)
    session.commit()
    session.refresh(ticket)
    log_action(session, role, "update", "ticket", ticket.id)
    return ticket


@app.post("/api/v1/tickets/{ticket_id}/comments", response_model=Comment)
def add_comment(ticket_id: int, payload: CommentCreate, author_id: int, role: Role = Depends(get_role), session: Session = Depends(get_session)):
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    if payload.is_internal and role in {Role.user, Role.client_representative}:
        raise HTTPException(status_code=403, detail="Only support team can add internal comments")
    obj = Comment(ticket_id=ticket_id, author_id=author_id, **payload.model_dump())
    session.add(obj)
    session.commit()
    session.refresh(obj)
    log_action(session, role, "create", "comment", obj.id)
    return obj


@app.get("/api/v1/tickets/{ticket_id}/comments", response_model=list[Comment])
def list_comments(ticket_id: int, role: Role = Depends(get_role), session: Session = Depends(get_session)):
    query = select(Comment).where(Comment.ticket_id == ticket_id)
    if role in {Role.user, Role.client_representative}:
        query = query.where(Comment.is_internal == False)  # noqa: E712
    return list(session.exec(query).all())


@app.get("/api/v1/tickets/{ticket_id}/sla")
def ticket_sla(ticket_id: int, session: Session = Depends(get_session)):
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    now = datetime.now(timezone.utc)
    total = (ticket.resolve_due_at - ticket.created_at).total_seconds() or 1
    used = max((now - ticket.created_at).total_seconds(), 0)
    return {
        "ticket_id": ticket_id,
        "first_response_due_at": ticket.first_response_due_at,
        "resolve_due_at": ticket.resolve_due_at,
        "sla_used_percent": round(min(used / total * 100, 100), 2),
        "seconds_to_breach": int((ticket.resolve_due_at - now).total_seconds()),
    }
