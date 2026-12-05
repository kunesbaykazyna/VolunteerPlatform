import uuid
from io import BytesIO
from fastapi.responses import Response
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

import math
import colorsys
from reportlab.lib.colors import Color, HexColor
from reportlab.lib.utils import simpleSplit

from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import psycopg2
import psycopg2.errors
from psycopg2.extras import RealDictCursor
from passlib.context import CryptContext
from datetime import datetime, timedelta
from jose import JWTError, jwt
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import hashlib
import html
import logging
from email.message import EmailMessage
import os
import secrets
import smtplib
import ssl
from urllib.parse import quote

from login_guard import login_guard
from dotenv import load_dotenv

load_dotenv()

security = HTTPBearer()
logger = logging.getLogger(__name__)

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

ALLOWED_ROLES = {"volunteer", "organizer", "initiator"}


def get_current_user_id(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("user_id")
        if user_id is None:
            raise HTTPException(status_code=401, detail="Token payload missing user_id")
        return user_id
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token signature")


def create_access_token(data: dict, expires_delta: timedelta = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except Exception:
        return False


class ApplyRequest(BaseModel):
    motivation: str


class RegisterRequest(BaseModel):
    full_name: str
    email: str
    password_hash: str
    role: str = 'volunteer'
    lang: str = "en"
    org_mode: str = "create"  # "create" | "join"
    company_name: Optional[str] = None
    invite_code: Optional[str] = None


class LoginRequest(BaseModel):
    email: str
    password_hash: str
    role: str = None  # the role chosen on the sign-in page (volunteer / organizer / initiator)


class ProfileUpdateRequest(BaseModel):
    skills: Optional[str] = None
    bio: Optional[str] = None
    phone: Optional[str] = None
    company_name: Optional[str] = None
    website: Optional[str] = None
    description: Optional[str] = None
    contact_phone: Optional[str] = None
    avatar_url: Optional[str] = None


class StatusUpdateRequest(BaseModel):
    status: str
    rejection_reason: Optional[str] = None
    expected_status: Optional[str] = None


class DeleteAccountRequest(BaseModel):
    password: str


class EmailRequest(BaseModel):
    email: str
    lang: str = "en"


class AuthTokenRequest(BaseModel):
    token: str


class PasswordResetRequest(BaseModel):
    token: str
    new_password: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class OrganizationMemberAction(BaseModel):
    action: str  # "approve" | "remove" | "make_super"


class ProjectCreateRequest(BaseModel):
    title: str
    description: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    category: str = 'General'
    start_datetime: str
    end_datetime: str
    max_capacity: int
    version: Optional[int] = None


class ProjectCancellationRequest(BaseModel):
    reason: Optional[str] = None


class ProjectApplicationsRequest(BaseModel):
    is_open: bool


class CertificateIssueRequest(BaseModel):
    hours: float


# --- Идеялар (3-ші рөл / Idea Board) схемалары ---
class IdeaCreateRequest(BaseModel):
    title: str
    description: str
    category: str = "General"
    city: str = "Almaty"
    suggested_start: str = None
    suggested_end: str = None
    suggested_capacity: int = 10


class IdeaUpdateRequest(BaseModel):
    title: str = None
    description: str = None
    category: str = None
    city: str = None
    suggested_start: str = None
    suggested_end: str = None
    suggested_capacity: int = None


class IdeaAdoptRequest(BaseModel):
    address: str = None
    city: str = None
    category: str = None
    start_datetime: str
    end_datetime: str
    max_capacity: int = None


app = FastAPI(title="Volunteer Platform API")

# CORS: only our own frontend may call the API from a browser (before: "*" = any website).
# Several addresses can be given with commas, e.g. "http://localhost:5173,https://myapp.com".
ALLOWED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv("CORS_ORIGINS", os.getenv("FRONTEND_URL", "http://localhost:5173")).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,  # we send the JWT in the Authorization header, not in cookies
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

DB_URL = os.getenv("DATABASE_URL")

PROJECT_SELECT = """
    SELECT p.project_id, p.title, p.description, p.address, p.city,
           p.start_datetime, p.end_datetime, p.max_capacity, p.status, p.category, p.created_at,
           p.organizer_id, p.organization_id, p.applications_open, p.cancellation_reason, p.version,
           u.full_name AS organizer_name,
           o.company_name AS company_name,
           COALESCE((SELECT COUNT(*) FROM registrations r
                     WHERE r.project_id = p.project_id AND r.status IN ('confirmed', 'attended')), 0) AS confirmed_count
    FROM projects p
    JOIN users u ON p.organizer_id = u.user_id
    LEFT JOIN organizations o ON p.organization_id = o.organization_id
"""

AUTH_EMAIL_COPY = {
    "en": {
        "verify_subject": "Verify your Helping Hands email",
        "verify_heading": "Confirm your email",
        "verify_body": "Thanks for joining Helping Hands. Confirm your email address to apply for or create projects.",
        "verify_cta": "Verify email",
        "reset_subject": "Reset your Helping Hands password",
        "reset_heading": "Reset your password",
        "reset_body": "We received a request to reset the password for your Helping Hands account.",
        "reset_cta": "Choose a new password",
        "expiry": "This link expires in {hours} hour(s). If you did not request this, you can ignore this email.",
    },
    "ru": {
        "verify_subject": "Подтвердите адрес электронной почты Helping Hands",
        "verify_heading": "Подтвердите электронную почту",
        "verify_body": "Спасибо, что присоединились к Helping Hands. Подтвердите адрес, чтобы подавать заявки и создавать проекты.",
        "verify_cta": "Подтвердить адрес",
        "reset_subject": "Сброс пароля Helping Hands",
        "reset_heading": "Сброс пароля",
        "reset_body": "Мы получили запрос на сброс пароля вашей учётной записи Helping Hands.",
        "reset_cta": "Создать новый пароль",
        "expiry": "Ссылка истечёт через {hours} ч. Если вы не запрашивали сброс, просто проигнорируйте это письмо.",
    },
    "kz": {
        "verify_subject": "Helping Hands электрондық поштаңызды растаңыз",
        "verify_heading": "Электрондық поштаңызды растаңыз",
        "verify_body": "Helping Hands қызметіне қосылғаныңызға рақмет. Жобаға өтінім беру немесе жоба құру үшін мекенжайыңызды растаңыз.",
        "verify_cta": "Электрондық поштаны растау",
        "reset_subject": "Helping Hands құпиясөзін қалпына келтіру",
        "reset_heading": "Құпиясөзді қалпына келтіру",
        "reset_body": "Helping Hands тіркелгіңіздің құпиясөзін қалпына келтіру сұрауын алдық.",
        "reset_cta": "Жаңа құпиясөз орнату",
        "expiry": "Бұл сілтеменің мерзімі {hours} сағаттан кейін аяқталады. Сұрауды сіз жасамаған болсаңыз, бұл хатты елемеңіз.",
    },
}


def password_meets_requirements(password: str) -> bool:
    return (
        len(password) >= 8
        and any(character.isalpha() for character in password)
        and any(character.isdigit() for character in password)
    )


def validate_new_password(password: str):
    if not password_meets_requirements(password):
        raise HTTPException(status_code=400, detail="weak_password")


def safe_error_detail(error: Exception) -> str:
    """Text of an unexpected error that is safe to show to the user.

    Before, the API returned str(e): the raw database error with table names and SQL.
    Now the full error goes only to the server log.
    """
    if isinstance(error, psycopg2.errors.RaiseException):
        # our own business rule from a trigger, e.g. "Project 5 is full (max capacity 10)"
        return str(error).strip().split("\n")[0]
    logger.exception("Unexpected error while handling a request")
    if isinstance(error, psycopg2.errors.UniqueViolation):
        return "already_exists"  # e.g. same email twice, or applying to the same project twice
    if isinstance(error, (ValueError, psycopg2.IntegrityError, psycopg2.DataError)):
        return "invalid_data"
    return "request_failed"


def ensure_login_role(chosen_role, actual_role):
    """Stop the login if the user picked a different role than the one in the database."""
    if not chosen_role or actual_role == "admin":
        return  # no role chosen (old clients) or admin, who may enter anywhere
    if chosen_role not in ALLOWED_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role")
    if chosen_role != actual_role:
        raise HTTPException(
            status_code=403,
            detail={"code": "wrong_role", "actual_role": actual_role},
        )


def require_verified_email(user):
    if not user["email_verified"]:
        raise HTTPException(status_code=403, detail="email_not_verified")


def auth_token_is_usable(token, now=None) -> bool:
    return bool(token and not token["used_at"] and token["expires_at"] > (now or datetime.utcnow()))


def hash_auth_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_auth_email_copy(lang: str):
    return AUTH_EMAIL_COPY.get(lang, AUTH_EMAIL_COPY["en"])


def generate_invite_code() -> str:
    return secrets.token_hex(4).upper()


def send_auth_email(recipient: str, subject: str, heading: str, body: str, cta: str, link: str, expiry: str):
    host = os.getenv("SMTP_HOST")
    if not host:
        raise RuntimeError("SMTP_HOST is not configured")

    username = os.getenv("SMTP_USER", "")
    sender = os.getenv("SMTP_FROM") or username
    if not sender:
        raise RuntimeError("SMTP_FROM or SMTP_USER must be configured")

    safe_heading = html.escape(heading)
    safe_body = html.escape(body)
    safe_cta = html.escape(cta)
    safe_link = html.escape(link, quote=True)
    safe_expiry = html.escape(expiry)
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = recipient
    message.set_content(f"{heading}\n\n{body}\n\n{link}\n\n{expiry}")
    message.add_alternative(
        f"""\
        <div style="font-family:Arial,sans-serif;max-width:560px;margin:32px auto;padding:32px;color:#1f2a24">
          <div style="height:6px;background:#2e6b4e;border-radius:6px;margin-bottom:28px"></div>
          <h1 style="color:#2e6b4e">{safe_heading}</h1>
          <p>{safe_body}</p>
          <p><a href="{safe_link}" style="display:inline-block;background:#2e6b4e;color:#fff;padding:12px 20px;border-radius:24px;text-decoration:none">{safe_cta}</a></p>
          <p style="color:#6b756e;font-size:14px">{safe_expiry}</p>
        </div>
        """,
        subtype="html",
    )

    port = int(os.getenv("SMTP_PORT", "587"))
    timeout = 15
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=timeout, context=ssl.create_default_context()) as server:
            if username:
                server.login(username, os.getenv("SMTP_PASSWORD", ""))
            server.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=timeout) as server:
            server.starttls(context=ssl.create_default_context())
            if username:
                server.login(username, os.getenv("SMTP_PASSWORD", ""))
            server.send_message(message)


def create_auth_token(cursor, user_id: int, purpose: str, expiry: timedelta):
    token = secrets.token_urlsafe(32)
    cursor.execute(
        "INSERT INTO auth_tokens (user_id, purpose, token_hash, expires_at) "
        "VALUES (%s, %s, %s, %s);",
        (user_id, purpose, hash_auth_token(token), datetime.utcnow() + expiry),
    )
    return token


def auth_link(route: str, token: str, lang: str, email=None) -> str:
    frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    email_param = f"&email={quote(email)}" if email else ""
    return f"{frontend_url}/#{route}?token={quote(token)}&lang={quote(lang)}{email_param}"


def get_db_connection():
    if not DB_URL:
        raise RuntimeError("DATABASE_URL is not configured")
    return psycopg2.connect(DB_URL, cursor_factory=RealDictCursor)


def get_user_org_membership(cursor, user_id: int):
    cursor.execute(
        """
        SELECT om.organization_id, om.org_role, om.status AS org_status,
               o.company_name, o.website, o.description, o.contact_phone,
               o.verification_status AS org_verification, o.verification_note AS org_verification_note,
               CASE WHEN om.org_role = 'super_organizer' THEN o.invite_code ELSE NULL END AS invite_code
        FROM organization_members om
        JOIN organizations o ON o.organization_id = om.organization_id
        WHERE om.user_id = %s;
        """,
        (user_id,),
    )
    return cursor.fetchone()


def serialize_user_payload(cursor, user_row):
    payload = {
        "user_id": user_row["user_id"],
        "full_name": user_row["full_name"],
        "email": user_row["email"],
        "role": user_row["role"],
        "avatar_url": user_row["avatar_url"],
        "email_verified": user_row["email_verified"],
    }
    if user_row["role"] in ("organizer", "admin"):
        member = get_user_org_membership(cursor, user_row["user_id"])
        if member:
            payload.update({
                "organization_id": member["organization_id"],
                "org_role": member["org_role"],
                "org_status": member["org_status"],
                "org_verification": member["org_verification"],
                "company_name": member["company_name"],
            })
    return payload


@app.on_event("startup")
def ensure_project_management_schema():
    if not SECRET_KEY:
        raise RuntimeError("SECRET_KEY is not configured")
    conn = get_db_connection()
    try:
        with conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "ALTER TABLE public.projects "
                    "ADD COLUMN IF NOT EXISTS applications_open boolean NOT NULL DEFAULT true;"
                )
                cursor.execute(
                    "ALTER TABLE public.projects "
                    "ADD COLUMN IF NOT EXISTS cancellation_reason text;"
                )
                cursor.execute(
                    "ALTER TABLE public.projects "
                    "ADD COLUMN IF NOT EXISTS version integer NOT NULL DEFAULT 1;"
                )
                cursor.execute(
                    "ALTER TABLE public.users "
                    "ADD COLUMN IF NOT EXISTS email_verified boolean NOT NULL DEFAULT true;"
                )
                cursor.execute(
                    "ALTER TABLE public.users "
                    "ADD COLUMN IF NOT EXISTS avatar_url text;"
                )
                cursor.execute(
                    "ALTER TABLE public.registrations "
                    "ADD COLUMN IF NOT EXISTS motivation text;"
                )
                cursor.execute(
                    "ALTER TABLE public.registrations "
                    "ADD COLUMN IF NOT EXISTS rejection_reason text;"
                )
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS public.auth_tokens (
                        token_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                        user_id integer NOT NULL REFERENCES public.users(user_id) ON DELETE CASCADE,
                        purpose varchar(32) NOT NULL CHECK (purpose IN ('email_verification', 'password_reset')),
                        token_hash char(64) NOT NULL UNIQUE,
                        created_at timestamp without time zone NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        expires_at timestamp without time zone NOT NULL,
                        used_at timestamp without time zone
                    );
                    """
                )
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS public.organizations (
                        organization_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                        company_name varchar(150) NOT NULL,
                        website varchar(255),
                        description text,
                        contact_phone varchar(20),
                        invite_code varchar(32) NOT NULL UNIQUE,
                        created_at timestamp without time zone NOT NULL DEFAULT CURRENT_TIMESTAMP
                    );
                    """
                )
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS public.organization_members (
                        member_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                        organization_id integer NOT NULL REFERENCES public.organizations(organization_id) ON DELETE CASCADE,
                        user_id integer NOT NULL UNIQUE REFERENCES public.users(user_id) ON DELETE CASCADE,
                        org_role varchar(20) NOT NULL CHECK (org_role IN ('super_organizer', 'organizer')),
                        status varchar(20) NOT NULL DEFAULT 'active' CHECK (status IN ('pending', 'active')),
                        joined_at timestamp without time zone NOT NULL DEFAULT CURRENT_TIMESTAMP
                    );
                    """
                )
                cursor.execute(
                    """
                    CREATE UNIQUE INDEX IF NOT EXISTS uq_one_super_organizer_per_org
                    ON public.organization_members (organization_id)
                    WHERE org_role = 'super_organizer' AND status = 'active';
                    """
                )
                cursor.execute(
                    "ALTER TABLE public.projects "
                    "ADD COLUMN IF NOT EXISTS organization_id integer REFERENCES public.organizations(organization_id) ON DELETE CASCADE;"
                )
                cursor.execute(
                    "ALTER TABLE public.organization_profiles "
                    "ADD COLUMN IF NOT EXISTS organization_id integer REFERENCES public.organizations(organization_id) ON DELETE SET NULL;"
                )
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS public.certificates (
                        certificate_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                        registration_id integer NOT NULL UNIQUE
                            REFERENCES public.registrations(registration_id) ON DELETE CASCADE,
                        volunteer_id integer NOT NULL
                            REFERENCES public.users(user_id) ON DELETE CASCADE,
                        project_id integer NOT NULL
                            REFERENCES public.projects(project_id) ON DELETE CASCADE,
                        issued_by integer
                            REFERENCES public.users(user_id) ON DELETE SET NULL,
                        hours numeric(5,2) NOT NULL CHECK (hours > 0),
                        certificate_code uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
                        issued_at timestamp without time zone NOT NULL DEFAULT CURRENT_TIMESTAMP
                    );
                    """
                )
                # Organization verification by the admin. Existing companies stay approved (DEFAULT),
                # companies registered from now on start as 'pending' (see register_user).
                cursor.execute(
                    "ALTER TABLE public.organizations "
                    "ADD COLUMN IF NOT EXISTS verification_status varchar(20) NOT NULL DEFAULT 'approved', "
                    "ADD COLUMN IF NOT EXISTS verification_note text, "
                    "ADD COLUMN IF NOT EXISTS verified_at timestamp without time zone;"
                )
                cursor.execute(
                    """
                    DO $$
                    BEGIN
                        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'organizations_verification_status_check') THEN
                            ALTER TABLE public.organizations ADD CONSTRAINT organizations_verification_status_check
                                CHECK (verification_status IN ('pending', 'approved', 'rejected'));
                        END IF;
                    END $$;
                    """
                )
                # Idea Board (initiator role, ideas, votes). The migration file is idempotent,
                # so running it on every startup is safe and keeps every database in sync.
                ideas_sql = os.path.join(os.path.dirname(os.path.abspath(__file__)), "migrations", "004_project_ideas.sql")
                with open(ideas_sql, encoding="utf-8") as f:
                    cursor.execute(f.read())

                # First admin account: set ADMIN_EMAIL and ADMIN_PASSWORD in .env.
                # If that email already exists it is promoted to admin; otherwise the account is created.
                admin_email = (os.getenv("ADMIN_EMAIL") or "").strip()
                admin_password = os.getenv("ADMIN_PASSWORD") or ""
                if admin_email and admin_password:
                    cursor.execute("SELECT user_id FROM users WHERE lower(email) = lower(%s);", (admin_email,))
                    existing = cursor.fetchone()
                    if existing:
                        cursor.execute(
                            "UPDATE users SET role = 'admin', is_active = true, email_verified = true WHERE user_id = %s;",
                            (existing["user_id"],),
                        )
                    else:
                        cursor.execute(
                            "INSERT INTO users (full_name, email, password_hash, role, email_verified) "
                            "VALUES (%s, %s, %s, 'admin', true);",
                            (os.getenv("ADMIN_NAME") or "Administrator", admin_email, hash_password(admin_password)),
                        )
    finally:
        conn.close()


@app.get("/")
def read_root():
    return {"message": "Backend is running!"}


@app.post("/api/register")
def register_user(request: RegisterRequest):
    request.role = (request.role or "volunteer").strip().lower()
    if request.role not in ALLOWED_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role. Allowed roles: volunteer, organizer, initiator")

    # Same password rule as for password reset and change: at least 8 characters, a letter and a digit
    validate_new_password(request.password_hash)
    secure_password_hash = hash_password(request.password_hash)
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        join_org_id = None
        if request.role == 'organizer' and request.org_mode == "join":
            code = (request.invite_code or "").strip().upper()
            if not code:
                raise HTTPException(status_code=400, detail="invalid_invite_code")
            cursor.execute("SELECT organization_id FROM organizations WHERE invite_code = %s;", (code,))
            org = cursor.fetchone()
            if not org:
                raise HTTPException(status_code=400, detail="invalid_invite_code")
            join_org_id = org["organization_id"]

        cursor.execute(
            "INSERT INTO users (full_name, email, password_hash, role, email_verified) "
            "VALUES (%s, %s, %s, %s, false) RETURNING user_id, full_name, email, role;",
            (request.full_name, request.email.strip(), secure_password_hash, request.role),
        )
        new_user = cursor.fetchone()

        if request.role in ('volunteer', 'initiator'):
            # volunteers and initiators have a personal profile (phone, skills, bio), not a company one
            cursor.execute("INSERT INTO volunteer_profiles (user_id) VALUES (%s);", (new_user['user_id'],))
        elif request.role == 'organizer':
            if request.org_mode == "join":
                cursor.execute(
                    """
                    INSERT INTO organization_members (organization_id, user_id, org_role, status)
                    VALUES (%s, %s, 'organizer', 'pending');
                    """,
                    (join_org_id, new_user["user_id"]),
                )
            else:
                company = (request.company_name or "").strip() or (request.full_name + " Company")
                cursor.execute(
                    """
                    INSERT INTO organizations (company_name, invite_code, verification_status)
                    VALUES (%s, %s, 'pending') RETURNING organization_id;
                    """,
                    (company, generate_invite_code()),
                )
                org_id = cursor.fetchone()["organization_id"]
                cursor.execute(
                    """
                    INSERT INTO organization_members (organization_id, user_id, org_role, status)
                    VALUES (%s, %s, 'super_organizer', 'active');
                    """,
                    (org_id, new_user["user_id"]),
                )
                cursor.execute(
                    "INSERT INTO organization_profiles (user_id, company_name, organization_id) VALUES (%s, %s, %s);",
                    (new_user["user_id"], company, org_id),
                )

        token = create_auth_token(cursor, new_user["user_id"], "email_verification", timedelta(hours=24))
        lang = request.lang if request.lang in AUTH_EMAIL_COPY else "en"
        copy = get_auth_email_copy(lang)
        send_auth_email(
            request.email.strip(),
            copy["verify_subject"],
            copy["verify_heading"],
            copy["verify_body"],
            copy["verify_cta"],
            auth_link("/verify-email", token, lang, request.email.strip()),
            copy["expiry"].format(hours=24),
        )
        conn.commit()
        return {"message": "Registration successful!", "user": new_user, "email_verified": False}
    except HTTPException:
        conn.rollback()
        raise
    except (smtplib.SMTPException, RuntimeError, OSError, ValueError) as e:
        conn.rollback()
        logger.exception("Could not send the registration verification email")
        raise HTTPException(status_code=503, detail="email_delivery_failed") from e
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.post("/api/auth/resend-verification")
def resend_verification(request: EmailRequest):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT user_id, email_verified FROM users WHERE lower(email) = lower(%s);",
            (request.email.strip(),),
        )
        user = cursor.fetchone()
        if not user or user["email_verified"]:
            return {"message": "If this account needs verification, an email has been sent."}

        cursor.execute(
            """
            SELECT created_at FROM auth_tokens
            WHERE user_id = %s AND purpose = 'email_verification'
            ORDER BY created_at DESC LIMIT 1;
            """,
            (user["user_id"],),
        )
        latest = cursor.fetchone()
        if latest and datetime.utcnow() - latest["created_at"] < timedelta(seconds=60):
            return {"message": "If this account needs verification, an email has been sent."}

        token = create_auth_token(cursor, user["user_id"], "email_verification", timedelta(hours=24))
        lang = request.lang if request.lang in AUTH_EMAIL_COPY else "en"
        copy = get_auth_email_copy(lang)
        send_auth_email(
            request.email.strip(),
            copy["verify_subject"],
            copy["verify_heading"],
            copy["verify_body"],
            copy["verify_cta"],
            auth_link("/verify-email", token, lang, request.email.strip()),
            copy["expiry"].format(hours=24),
        )
        conn.commit()
        return {"message": "If this account needs verification, an email has been sent."}
    except (smtplib.SMTPException, RuntimeError, OSError, ValueError) as e:
        conn.rollback()
        logger.exception("Could not send a verification email")
        raise HTTPException(status_code=503, detail="email_delivery_failed") from e
    finally:
        cursor.close()
        conn.close()


@app.post("/api/auth/verify-email")
def verify_email(request: AuthTokenRequest):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT t.token_id, t.user_id, t.expires_at, t.used_at, u.email_verified, u.email
            FROM auth_tokens t JOIN users u ON u.user_id = t.user_id
            WHERE t.token_hash = %s AND t.purpose = 'email_verification';
            """,
            (hash_auth_token(request.token),),
        )
        token = cursor.fetchone()
        if not token:
            raise HTTPException(status_code=400, detail="invalid_or_expired")
        if token["email_verified"]:
            return {"status": "already_verified", "email": token["email"]}
        if not auth_token_is_usable(token):
            raise HTTPException(status_code=400, detail="invalid_or_expired")

        cursor.execute("UPDATE users SET email_verified = true WHERE user_id = %s;", (token["user_id"],))
        cursor.execute(
            """
            UPDATE auth_tokens SET used_at = CURRENT_TIMESTAMP
            WHERE user_id = %s AND purpose = 'email_verification' AND used_at IS NULL;
            """,
            (token["user_id"],),
        )
        conn.commit()
        return {"status": "verified", "email": token["email"]}
    except HTTPException:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


@app.post("/api/auth/request-password-reset")
def request_password_reset(request: EmailRequest):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT user_id FROM users WHERE lower(email) = lower(%s);", (request.email.strip(),))
        user = cursor.fetchone()
        if user:
            token = create_auth_token(cursor, user["user_id"], "password_reset", timedelta(hours=1))
            lang = request.lang if request.lang in AUTH_EMAIL_COPY else "en"
            copy = get_auth_email_copy(lang)
            send_auth_email(
                request.email.strip(),
                copy["reset_subject"],
                copy["reset_heading"],
                copy["reset_body"],
                copy["reset_cta"],
                auth_link("/reset-password", token, lang, request.email.strip()),
                copy["expiry"].format(hours=1),
            )
            conn.commit()
        return {"message": "If this email exists, we sent a link"}
    except (smtplib.SMTPException, RuntimeError, OSError, ValueError):
        conn.rollback()
        logger.exception("Could not send a password reset email")
        return {"message": "If this email exists, we sent a link"}
    finally:
        cursor.close()
        conn.close()


@app.post("/api/auth/reset-password")
def reset_password(request: PasswordResetRequest):
    validate_new_password(request.new_password)
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT token_id, user_id, expires_at, used_at FROM auth_tokens
            WHERE token_hash = %s AND purpose = 'password_reset' FOR UPDATE;
            """,
            (hash_auth_token(request.token),),
        )
        token = cursor.fetchone()
        if not auth_token_is_usable(token):
            raise HTTPException(status_code=400, detail="invalid_or_expired")

        cursor.execute(
            "UPDATE users SET password_hash = %s WHERE user_id = %s;",
            (hash_password(request.new_password), token["user_id"]),
        )
        cursor.execute(
            """
            UPDATE auth_tokens SET used_at = CURRENT_TIMESTAMP
            WHERE user_id = %s AND purpose = 'password_reset' AND used_at IS NULL;
            """,
            (token["user_id"],),
        )
        conn.commit()
        return {"message": "Password reset successful"}
    except HTTPException:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


@app.get("/api/auth/me")
def get_current_session_user(current_user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT user_id, full_name, email, role, avatar_url, email_verified FROM users WHERE user_id = %s;",
            (current_user_id,),
        )
        user = cursor.fetchone()
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        return serialize_user_payload(cursor, user)
    finally:
        cursor.close()
        conn.close()


@app.post("/api/login")
def login_user(request: LoginRequest, http_request: Request):
    # Brute-force protection: too many wrong passwords -> blocked for a while
    client_ip = http_request.client.host if http_request.client else "unknown"
    guard_key = login_guard.make_key(client_ip, request.email)
    wait_seconds = login_guard.seconds_blocked(guard_key)
    if wait_seconds:
        raise HTTPException(
            status_code=429,
            detail={"code": "too_many_attempts", "retry_after_minutes": (wait_seconds + 59) // 60},
        )

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT user_id, full_name, email, password_hash, role, avatar_url, email_verified, is_active "
            "FROM users WHERE lower(email) = lower(%s);",
            (request.email.strip(),),
        )
        user = cursor.fetchone()

        if not user or not verify_password(request.password_hash, user["password_hash"]):
            login_guard.register_failure(guard_key)
            raise HTTPException(status_code=401, detail="Invalid email or password")
        login_guard.register_success(guard_key)

        # Blocked (deactivated) accounts cannot sign in. Before, is_active was in the table but never checked.
        if not user["is_active"]:
            raise HTTPException(status_code=403, detail="account_disabled")

        # Role check: a volunteer cannot sign in through the organizer entrance and the other way round.
        # It runs only AFTER the password is correct, so a stranger cannot find out which role an email has.
        ensure_login_role(request.role, user["role"])
        access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        access_token = create_access_token(
            data={"sub": user["email"], "role": user["role"], "user_id": user["user_id"]},
            expires_delta=access_token_expires,
        )

        return {
            "message": "Login successful!",
            "access_token": access_token,
            "token_type": "bearer",
            "user": serialize_user_payload(cursor, user),
        }
    finally:
        cursor.close()
        conn.close()


@app.get("/api/organizers/{organizer_id}/public")
def get_public_organizer(organizer_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT u.user_id, u.full_name, u.avatar_url,
                   COALESCE(o.company_name, op.company_name) AS company_name,
                   COALESCE(o.website, op.website) AS website,
                   COALESCE(o.description, op.description) AS description,
                   COALESCE(o.contact_phone, op.contact_phone) AS contact_phone,
                   om.organization_id,
                   (SELECT COUNT(*) FROM projects p
                    WHERE (p.organizer_id = u.user_id OR (om.organization_id IS NOT NULL AND p.organization_id = om.organization_id))
                      AND p.status = 'open' AND p.deleted_at IS NULL) AS open_projects
            FROM users u
            LEFT JOIN organization_members om ON om.user_id = u.user_id AND om.status = 'active'
            LEFT JOIN organizations o ON o.organization_id = om.organization_id
            LEFT JOIN organization_profiles op ON op.user_id = u.user_id
            WHERE u.user_id = %s AND u.role IN ('organizer', 'admin');
            """,
            (organizer_id,),
        )
        organizer = cursor.fetchone()
        if not organizer:
            raise HTTPException(status_code=404, detail="Organizer not found")
        return organizer
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.get("/api/organizers/{organizer_id}/public/projects")
def get_public_organizer_projects(organizer_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            PROJECT_SELECT + """
            WHERE p.deleted_at IS NULL AND p.status = 'open'
              AND (
                p.organizer_id = %s
                OR p.organization_id = (
                    SELECT organization_id FROM organization_members
                    WHERE user_id = %s AND status = 'active' LIMIT 1
                )
              )
            ORDER BY p.start_datetime;
            """,
            (organizer_id, organizer_id),
        )
        return cursor.fetchall()
    finally:
        cursor.close()
        conn.close()


@app.delete("/api/account")
def delete_account(request: DeleteAccountRequest, current_user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT password_hash, role FROM users WHERE user_id = %s;", (current_user_id,))
        user = cursor.fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if not verify_password(request.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Incorrect password")

        if user["role"] in ("organizer", "admin"):
            member = get_user_org_membership(cursor, current_user_id)
            if member:
                org_id = member["organization_id"]
                cursor.execute(
                    "SELECT user_id FROM organization_members WHERE organization_id = %s AND user_id != %s AND status = 'active';",
                    (org_id, current_user_id),
                )
                other_active = cursor.fetchall()
                if member["org_role"] == "super_organizer":
                    if other_active:
                        raise HTTPException(
                            status_code=400,
                            detail="Transfer the super organizer role to a colleague before deleting your account",
                        )
                    cursor.execute(
                        "DELETE FROM registrations WHERE project_id IN (SELECT project_id FROM projects WHERE organization_id = %s);",
                        (org_id,),
                    )
                    cursor.execute("DELETE FROM projects WHERE organization_id = %s;", (org_id,))
                    cursor.execute("DELETE FROM organizations WHERE organization_id = %s;", (org_id,))
                else:
                    cursor.execute(
                        "SELECT user_id FROM organization_members WHERE organization_id = %s AND org_role = 'super_organizer' AND status = 'active' LIMIT 1;",
                        (org_id,),
                    )
                    super_row = cursor.fetchone()
                    if super_row:
                        cursor.execute(
                            "UPDATE projects SET organizer_id = %s WHERE organization_id = %s AND organizer_id = %s;",
                            (super_row["user_id"], org_id, current_user_id),
                        )
                    cursor.execute("DELETE FROM organization_members WHERE user_id = %s;", (current_user_id,))
            else:
                cursor.execute(
                    "DELETE FROM registrations WHERE project_id IN (SELECT project_id FROM projects WHERE organizer_id = %s);",
                    (current_user_id,),
                )
                cursor.execute("DELETE FROM projects WHERE organizer_id = %s;", (current_user_id,))

        cursor.execute("DELETE FROM registrations WHERE user_id = %s;", (current_user_id,))
        cursor.execute("DELETE FROM users WHERE user_id = %s;", (current_user_id,))
        conn.commit()
        return {"message": "Account deleted"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.post("/api/auth/change-password")
def change_password(request: ChangePasswordRequest, current_user_id: int = Depends(get_current_user_id)):
    validate_new_password(request.new_password)
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT password_hash FROM users WHERE user_id = %s;", (current_user_id,))
        user = cursor.fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="user_not_found")
        if not verify_password(request.current_password, user["password_hash"]):
            raise HTTPException(status_code=400, detail="current_password_wrong")
        cursor.execute(
            "UPDATE users SET password_hash = %s WHERE user_id = %s;",
            (hash_password(request.new_password), current_user_id),
        )
        conn.commit()
        return {"message": "Password changed"}
    except HTTPException:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


@app.get("/api/projects")
def get_projects():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(PROJECT_SELECT + " WHERE p.status IN ('open', 'full') AND p.deleted_at IS NULL ORDER BY p.start_datetime;")
    projects = cursor.fetchall()
    cursor.close()
    conn.close()
    return projects


@app.get("/api/projects/{project_id}")
def get_project(project_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(PROJECT_SELECT + " WHERE p.project_id = %s AND p.deleted_at IS NULL;", (project_id,))
        project = cursor.fetchone()
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        return project
    finally:
        cursor.close()
        conn.close()


def get_company_project(cursor, project_id: int, current_user_id: int, require_author_or_super: bool = True):
    cursor.execute(
        """
        SELECT p.project_id, p.organizer_id, p.organization_id, p.status, p.deleted_at, p.version,
               om.org_role, om.status AS member_status
        FROM projects p
        LEFT JOIN organization_members om
          ON om.organization_id = p.organization_id AND om.user_id = %s
        WHERE p.project_id = %s AND p.deleted_at IS NULL
        FOR UPDATE OF p;
        """,
        (current_user_id, project_id),
    )
    row = cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")
    if row["organization_id"] is not None:
        if not row["org_role"] or row["member_status"] != "active":
            raise HTTPException(status_code=403, detail="Only active members of this company can manage its projects")
        if require_author_or_super and row["org_role"] != "super_organizer" and row["organizer_id"] != current_user_id:
            raise HTTPException(status_code=403, detail="Only the project author or super organizer can modify this project")
    elif row["organizer_id"] != current_user_id:
        raise HTTPException(status_code=403, detail="Only the project organizer can manage this project")
    return row


@app.post("/api/projects")
def create_project(request: ProjectCreateRequest, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT role, email_verified FROM users WHERE user_id = %s;", (user_id,))
        user = cursor.fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        require_verified_email(user)
        if user['role'] not in ('organizer', 'admin'):
            raise HTTPException(status_code=403, detail="Only organizers can create projects")

        member = get_user_org_membership(cursor, user_id)
        if user['role'] == 'organizer':
            if not member or member["org_status"] != "active":
                raise HTTPException(status_code=403, detail="Your organization membership is pending approval")
            if member["org_verification"] != "approved":
                # a new company must be checked by the admin before it can publish projects
                raise HTTPException(status_code=403, detail="organization_not_verified")
        org_id = member["organization_id"] if member else None

        cursor.execute(
            """
            INSERT INTO projects (organizer_id, organization_id, title, description, address, city, category,
                                  start_datetime, end_datetime, max_capacity, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'open')
            RETURNING project_id;
            """,
            (user_id, org_id, request.title, request.description, request.address, request.city, request.category,
             request.start_datetime, request.end_datetime, request.max_capacity),
        )
        new_project = cursor.fetchone()
        conn.commit()
        return {"message": "Project created!", "project_id": new_project['project_id']}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.get("/api/organizers/{organizer_id}/projects")
def get_organizer_projects(organizer_id: int, current_user_id: int = Depends(get_current_user_id)):
    if current_user_id != organizer_id:
        raise HTTPException(status_code=403, detail="You can only access your own projects")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        member = get_user_org_membership(cursor, current_user_id)
        if member:
            if member["org_status"] != "active":
                return []
            cursor.execute(
                PROJECT_SELECT + " WHERE p.organization_id = %s AND p.deleted_at IS NULL ORDER BY p.start_datetime;",
                (member["organization_id"],),
            )
            return cursor.fetchall()
        cursor.execute(
            PROJECT_SELECT + " WHERE p.organizer_id = %s AND p.deleted_at IS NULL ORDER BY p.start_datetime;",
            (organizer_id,),
        )
        return cursor.fetchall()
    finally:
        cursor.close()
        conn.close()


@app.put("/api/projects/{project_id}")
def update_project(project_id: int, request: ProjectCreateRequest,
                   current_user_id: int = Depends(get_current_user_id)):
    if request.max_capacity < 1:
        raise HTTPException(status_code=400, detail="At least one volunteer spot is required")
    try:
        start_datetime = datetime.fromisoformat(request.start_datetime.replace("Z", "+00:00"))
        end_datetime = datetime.fromisoformat(request.end_datetime.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project date")
    if start_datetime.replace(tzinfo=None) >= end_datetime.replace(tzinfo=None):
        raise HTTPException(status_code=400, detail="The end must be after the start")

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        project = get_company_project(cursor, project_id, current_user_id, require_author_or_super=True)
        if request.version is not None and project["version"] != request.version:
            raise HTTPException(status_code=409, detail="Project was updated by another organizer. Please refresh.")
        cursor.execute(
            """
            SELECT COUNT(*) AS approved_count
            FROM registrations
            WHERE project_id = %s AND status IN ('confirmed', 'attended');
            """,
            (project_id,),
        )
        approved_count = cursor.fetchone()["approved_count"]
        if request.max_capacity < approved_count:
            raise HTTPException(status_code=400, detail="Capacity cannot be lower than the number of approved volunteers")
        cursor.execute(
            """
            UPDATE projects
            SET title = %s, description = %s, address = %s, city = %s, category = %s,
                start_datetime = %s, end_datetime = %s, max_capacity = %s,
                status = CASE WHEN status = 'full' AND %s > %s THEN 'open' ELSE status END,
                version = version + 1
            WHERE project_id = %s;
            """,
            (request.title, request.description, request.address, request.city, request.category,
             request.start_datetime, request.end_datetime, request.max_capacity,
             request.max_capacity, approved_count, project_id),
        )
        conn.commit()
        return {"message": "Project updated"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.put("/api/projects/{project_id}/applications")
def update_project_applications(project_id: int, request: ProjectApplicationsRequest,
                                current_user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        get_company_project(cursor, project_id, current_user_id, require_author_or_super=True)
        cursor.execute(
            "UPDATE projects SET applications_open = %s, version = version + 1 WHERE project_id = %s;",
            (request.is_open, project_id),
        )
        conn.commit()
        return {"message": "Project application setting updated"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.put("/api/projects/{project_id}/cancel")
def cancel_project(project_id: int, request: ProjectCancellationRequest,
                   current_user_id: int = Depends(get_current_user_id)):
    reason = (request.reason or "").strip() or None
    if reason and len(reason) > 500:
        raise HTTPException(status_code=400, detail="Cancellation reason cannot exceed 500 characters")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        get_company_project(cursor, project_id, current_user_id, require_author_or_super=True)
        cursor.execute(
            "UPDATE projects SET status = 'cancelled', cancellation_reason = %s, version = version + 1 WHERE project_id = %s;",
            (reason, project_id),
        )
        cursor.execute(
            """
            UPDATE registrations
            SET status = 'cancelled'
            WHERE project_id = %s AND status IN ('pending', 'confirmed');
            """,
            (project_id,),
        )
        conn.commit()
        return {"message": "Project cancelled"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: int, current_user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        get_company_project(cursor, project_id, current_user_id, require_author_or_super=True)
        cursor.execute("DELETE FROM registrations WHERE project_id = %s;", (project_id,))
        cursor.execute("DELETE FROM projects WHERE project_id = %s;", (project_id,))
        conn.commit()
        return {"message": "Project deleted"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.post("/api/projects/{project_id}/apply")
def apply_for_project(project_id: int, request: ApplyRequest, user_id: int = Depends(get_current_user_id)):
    motivation = request.motivation.strip()
    if len(motivation) < 20 or len(motivation) > 1000:
        raise HTTPException(status_code=400, detail="Motivation must be between 20 and 1000 characters")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT role, email_verified FROM users WHERE user_id = %s;", (user_id,))
        applicant = cursor.fetchone()
        if not applicant:
            raise HTTPException(status_code=404, detail="User not found")
        require_verified_email(applicant)
        if applicant["role"] != "volunteer":
            # Only volunteers take part in projects: organizers run them, initiators propose ideas
            raise HTTPException(status_code=403, detail="Only volunteers can apply")
        cursor.execute(
            "SELECT status, deleted_at, applications_open FROM projects WHERE project_id = %s FOR UPDATE;",
            (project_id,),
        )
        project = cursor.fetchone()
        if not project or project["deleted_at"]:
            raise HTTPException(status_code=404, detail="Project not found")
        if project["status"] != "open":
            raise HTTPException(status_code=400, detail="This project is not open")
        if not project["applications_open"]:
            raise HTTPException(status_code=400, detail="Applications for this project are closed")
        query = "INSERT INTO registrations (user_id, project_id, motivation) VALUES (%s, %s, %s) RETURNING registration_id;"
        cursor.execute(query, (user_id, project_id, motivation))
        conn.commit()
        return {"message": "Successfully applied for the project!", "project_id": project_id}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.get("/api/users/{user_id}/applications")
def get_user_applications(user_id: int, current_user_id: int = Depends(get_current_user_id)):
    if current_user_id != user_id:
        raise HTTPException(status_code=403, detail="You can only access your own applications")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        query = """
                SELECT r.registration_id,
                       r.status, r.motivation, r.rejection_reason, c.certificate_id,
                       p.project_id,
                       p.title,
                       p.description,
                       p.city,
                       p.start_datetime,
                       p.status AS project_status,
                       p.cancellation_reason,
                       p.category,
                       u.full_name as organizer_name
                FROM registrations r
                         JOIN projects p ON r.project_id = p.project_id
                         JOIN users u ON p.organizer_id = u.user_id
                         LEFT JOIN certificates c ON c.registration_id = r.registration_id
                WHERE r.user_id = %s;
                """
        cursor.execute(query, (user_id,))
        return cursor.fetchall()
    except Exception as e:
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


# ==========================================
# ИДЕЯЛАР ТАҚТАСЫ (3-РӨЛ / IDEA BOARD) ЭНДПОИНТТАРЫ
# ==========================================

@app.get("/api/ideas")
def get_ideas(category: str = None, status: str = None, sort: str = "votes"):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        query = """
            SELECT i.idea_id, i.author_id, i.title, i.description, i.category, i.city,
                   i.suggested_start, i.suggested_end, i.suggested_capacity,
                   i.status, i.rejection_reason, i.votes_count,
                   i.adopted_by_organizer_id, i.created_project_id, i.created_at,
                   u.full_name AS author_name, u.role AS author_role
            FROM project_ideas i
            JOIN users u ON i.author_id = u.user_id
            WHERE 1=1
        """
        params = []
        if category and category.strip() and category.lower() != "all":
            query += " AND lower(i.category) = lower(%s)"
            params.append(category.strip())
        if status and status.strip():
            query += " AND i.status = %s"
            params.append(status.strip())

        if sort == "newest":
            query += " ORDER BY i.created_at DESC, i.idea_id DESC;"
        else:
            query += " ORDER BY i.votes_count DESC, i.created_at DESC;"

        cursor.execute(query, tuple(params))
        return cursor.fetchall()
    except Exception as e:
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.post("/api/ideas")
def create_idea(request: IdeaCreateRequest, user_id: int = Depends(get_current_user_id)):
    title = (request.title or "").strip()
    description = (request.description or "").strip()
    if len(title) < 3 or len(title) > 150:
        raise HTTPException(status_code=400, detail="Title must be between 3 and 150 characters")
    if len(description) < 10 or len(description) > 2000:
        raise HTTPException(status_code=400, detail="Description must be between 10 and 2000 characters")
    if request.suggested_capacity < 1:
        raise HTTPException(status_code=400, detail="Suggested capacity must be at least 1")

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT user_id, email_verified FROM users WHERE user_id = %s;", (user_id,))
        user = cursor.fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        require_verified_email(user)

        cursor.execute(
            """
            INSERT INTO project_ideas (
                author_id, title, description, category, city,
                suggested_start, suggested_end, suggested_capacity, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'open')
            RETURNING idea_id, title, status, votes_count, created_at;
            """,
            (
                user_id,
                title,
                description,
                (request.category or "General").strip(),
                (request.city or "Almaty").strip(),
                request.suggested_start,
                request.suggested_end,
                request.suggested_capacity,
            ),
        )
        created = cursor.fetchone()
        conn.commit()
        return {"message": "Idea submitted successfully!", "idea": created}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.patch("/api/ideas/{idea_id}")
def update_idea(idea_id: int, request: IdeaUpdateRequest, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT author_id, status FROM project_ideas WHERE idea_id = %s FOR UPDATE;",
            (idea_id,),
        )
        idea = cursor.fetchone()
        if not idea:
            raise HTTPException(status_code=404, detail="Idea not found")
        if idea["author_id"] != user_id:
            raise HTTPException(status_code=403, detail="Only the idea author can edit this idea")
        if idea["status"] != "open":
            raise HTTPException(status_code=400, detail="Only open ideas can be edited")

        supplied = request.dict(exclude_unset=True)
        updates = []
        values = []

        if "title" in supplied and supplied["title"] is not None:
            t = supplied["title"].strip()
            if len(t) < 3 or len(t) > 150:
                raise HTTPException(status_code=400, detail="Title must be between 3 and 150 characters")
            updates.append("title = %s")
            values.append(t)

        if "description" in supplied and supplied["description"] is not None:
            d = supplied["description"].strip()
            if len(d) < 10 or len(d) > 2000:
                raise HTTPException(status_code=400, detail="Description must be between 10 and 2000 characters")
            updates.append("description = %s")
            values.append(d)

        for field in ("category", "city", "suggested_start", "suggested_end", "suggested_capacity"):
            if field in supplied and supplied[field] is not None:
                if field == "suggested_capacity" and supplied[field] < 1:
                    raise HTTPException(status_code=400, detail="Suggested capacity must be at least 1")
                updates.append(f"{field} = %s")
                values.append(supplied[field])

        if not updates:
            raise HTTPException(status_code=400, detail="No valid fields provided for update")

        values.append(idea_id)
        cursor.execute(
            f"UPDATE project_ideas SET {', '.join(updates)} WHERE idea_id = %s RETURNING idea_id, title, status, votes_count;",
            tuple(values),
        )
        updated = cursor.fetchone()
        conn.commit()
        return {"message": "Idea updated", "idea": updated}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.delete("/api/ideas/{idea_id}")
def delete_idea(idea_id: int, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT author_id FROM project_ideas WHERE idea_id = %s FOR UPDATE;",
            (idea_id,),
        )
        idea = cursor.fetchone()
        if not idea:
            raise HTTPException(status_code=404, detail="Idea not found")
        if idea["author_id"] != user_id:
            raise HTTPException(status_code=403, detail="Only the idea author can delete this idea")

        cursor.execute("DELETE FROM project_ideas WHERE idea_id = %s;", (idea_id,))
        conn.commit()
        return {"message": "Idea deleted"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.post("/api/ideas/{idea_id}/vote")
def toggle_idea_vote(idea_id: int, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT user_id, email_verified FROM users WHERE user_id = %s;", (user_id,))
        user = cursor.fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        require_verified_email(user)

        cursor.execute("SELECT idea_id, status FROM project_ideas WHERE idea_id = %s;", (idea_id,))
        idea = cursor.fetchone()
        if not idea:
            raise HTTPException(status_code=404, detail="Idea not found")
        if idea["status"] != "open":
            raise HTTPException(status_code=400, detail="Voting is allowed only on open ideas")

        cursor.execute(
            "SELECT vote_id FROM idea_votes WHERE idea_id = %s AND user_id = %s;",
            (idea_id, user_id),
        )
        existing = cursor.fetchone()

        if existing:
            cursor.execute("DELETE FROM idea_votes WHERE vote_id = %s;", (existing["vote_id"],))
            voted = False
        else:
            cursor.execute(
                "INSERT INTO idea_votes (idea_id, user_id) VALUES (%s, %s);",
                (idea_id, user_id),
            )
            voted = True

        cursor.execute("SELECT votes_count FROM project_ideas WHERE idea_id = %s;", (idea_id,))
        votes_count = cursor.fetchone()["votes_count"]
        conn.commit()
        return {"idea_id": idea_id, "voted": voted, "votes_count": votes_count}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.post("/api/ideas/{idea_id}/adopt")
def adopt_idea_into_project(idea_id: int, request: IdeaAdoptRequest, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT role, email_verified FROM users WHERE user_id = %s;", (user_id,))
        organizer = cursor.fetchone()
        if not organizer:
            raise HTTPException(status_code=404, detail="User not found")
        require_verified_email(organizer)
        if organizer["role"] not in ("organizer", "admin"):
            raise HTTPException(status_code=403, detail="Only organizers can adopt ideas into projects")

        cursor.execute(
            "SELECT * FROM project_ideas WHERE idea_id = %s FOR UPDATE;",
            (idea_id,),
        )
        idea = cursor.fetchone()
        if not idea:
            raise HTTPException(status_code=404, detail="Idea not found")
        if idea["status"] != "open":
            raise HTTPException(status_code=400, detail="Only open ideas can be adopted")

        member = get_user_org_membership(cursor, user_id)
        if organizer["role"] == "organizer":
            if not member or member["org_status"] != "active":
                raise HTTPException(status_code=403, detail="Your organization membership is pending approval")
            if member["org_verification"] != "approved":
                # a new company must be checked by the admin before it can publish projects
                raise HTTPException(status_code=403, detail="organization_not_verified")
        org_id = member["organization_id"] if member else None

        capacity = request.max_capacity if request.max_capacity is not None else idea["suggested_capacity"]
        if capacity < 1:
            raise HTTPException(status_code=400, detail="max_capacity must be at least 1")

        cursor.execute(
            """
            INSERT INTO projects (
                organizer_id, organization_id, title, description, address, city, category,
                start_datetime, end_datetime, max_capacity, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'open')
            RETURNING project_id;
            """,
            (
                user_id,
                org_id,
                idea["title"],
                idea["description"],
                request.address,
                (request.city or idea["city"]),
                (request.category or idea["category"]),
                request.start_datetime,
                request.end_datetime,
                capacity,
            ),
        )
        created_project = cursor.fetchone()

        cursor.execute(
            """
            UPDATE project_ideas
            SET status = 'adopted',
                adopted_by_organizer_id = %s,
                created_project_id = %s
            WHERE idea_id = %s;
            """,
            (user_id, created_project["project_id"], idea_id),
        )

        conn.commit()
        return {
            "message": "Idea adopted into project!",
            "idea_id": idea_id,
            "project_id": created_project["project_id"],
        }
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.get("/api/profile/{user_id}")
def get_user_profile(user_id: int, current_user_id: int = Depends(get_current_user_id)):
    if current_user_id != user_id:
        raise HTTPException(status_code=403, detail="You can only access your own profile")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT user_id, full_name, email, role, phone, avatar_url FROM users WHERE user_id = %s;", (user_id,))
        user = cursor.fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        profile_data = dict(user)

        if user['role'] in ('volunteer', 'initiator'):
            cursor.execute("SELECT skills, bio, phone FROM volunteer_profiles WHERE user_id = %s;", (user_id,))
            vol_profile = cursor.fetchone()
            if vol_profile:
                profile_data.update(vol_profile)
        elif user['role'] in ('organizer', 'admin'):
            member = get_user_org_membership(cursor, user_id)
            if member:
                profile_data.update(member)
            else:
                cursor.execute(
                    "SELECT company_name, website, description, contact_phone FROM organization_profiles WHERE user_id = %s;",
                    (user_id,),
                )
                org_profile = cursor.fetchone()
                if org_profile:
                    profile_data.update(org_profile)

        return profile_data
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.put("/api/profile/{user_id}")
def update_user_profile(user_id: int, request: ProfileUpdateRequest,
                        current_user_id: int = Depends(get_current_user_id)):
    if current_user_id != user_id:
        raise HTTPException(status_code=403, detail="You can only update your own profile")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT role FROM users WHERE user_id = %s;", (user_id,))
        user = cursor.fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        supplied = request.dict(exclude_unset=True)
        if 'avatar_url' in supplied:
            avatar = supplied['avatar_url']
            if avatar is not None:
                allowed = ('data:image/jpeg;base64,', 'data:image/png;base64,', 'data:image/webp;base64,')
                if not avatar.startswith(allowed) or len(avatar) > 300000:
                    raise HTTPException(status_code=400, detail="Avatar must be a valid JPEG, PNG or WebP image under 300 KB")
            cursor.execute("UPDATE users SET avatar_url = %s WHERE user_id = %s;", (avatar, user_id))

        if user['role'] in ('volunteer', 'initiator'):
            cursor.execute("INSERT INTO volunteer_profiles (user_id) VALUES (%s) ON CONFLICT DO NOTHING;", (user_id,))
            allowed_fields = ('skills', 'bio', 'phone')
            updates = [(field, supplied[field]) for field in allowed_fields
                       if field in supplied and supplied[field] is not None]
            if updates:
                assignments = ', '.join(f"{field} = %s" for field, _ in updates)
                values = [value for _, value in updates]
                cursor.execute(f"UPDATE volunteer_profiles SET {assignments} WHERE user_id = %s;", (*values, user_id))
        elif user['role'] in ('organizer', 'admin'):
            org_fields = ('company_name', 'website', 'description', 'contact_phone')
            updates = [(field, supplied[field]) for field in org_fields
                       if field in supplied and supplied[field] is not None]
            if updates:
                member = get_user_org_membership(cursor, user_id)
                if member:
                    if member["org_status"] != "active" or member["org_role"] != "super_organizer":
                        raise HTTPException(status_code=403, detail="Only the super organizer can edit company details")
                    assignments = ', '.join(f"{field} = %s" for field, _ in updates)
                    values = [value for _, value in updates]
                    cursor.execute(
                        f"UPDATE organizations SET {assignments} WHERE organization_id = %s;",
                        (*values, member["organization_id"]),
                    )
                    cursor.execute(
                        f"UPDATE organization_profiles SET {assignments} WHERE organization_id = %s;",
                        (*values, member["organization_id"]),
                    )
                else:
                    assignments = ', '.join(f"{field} = %s" for field, _ in updates)
                    values = [value for _, value in updates]
                    cursor.execute(
                        f"UPDATE organization_profiles SET {assignments} WHERE user_id = %s;",
                        (*values, user_id),
                    )

        conn.commit()
        return {"message": "Profile updated successfully!"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.get("/api/organization/members")
def list_org_members(current_user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        me = get_user_org_membership(cursor, current_user_id)
        if not me:
            return {"organization": None, "members": []}
        if me["org_status"] != "active":
            return {"organization": {"company_name": me["company_name"], "org_role": me["org_role"], "org_status": me["org_status"],
                                     "org_verification": me["org_verification"], "org_verification_note": me["org_verification_note"]}, "members": []}
        cursor.execute(
            """
            SELECT u.user_id, u.full_name, u.email, u.avatar_url,
                   om.org_role, om.status, om.joined_at
            FROM organization_members om
            JOIN users u ON u.user_id = om.user_id
            WHERE om.organization_id = %s
            ORDER BY (om.org_role = 'super_organizer') DESC, (om.status = 'pending') DESC, om.joined_at ASC;
            """,
            (me["organization_id"],),
        )
        return {"organization": me, "members": cursor.fetchall()}
    finally:
        cursor.close()
        conn.close()


@app.post("/api/organization/members/{target_user_id}")
def manage_org_member(
    target_user_id: int,
    body: OrganizationMemberAction,
    current_user_id: int = Depends(get_current_user_id),
):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        me = get_user_org_membership(cursor, current_user_id)
        if not me or me["org_status"] != "active" or me["org_role"] != "super_organizer":
            raise HTTPException(status_code=403, detail="Only super organizer can manage company team")
        if target_user_id == current_user_id:
            raise HTTPException(status_code=400, detail="Cannot apply this action to yourself")

        org_id = me["organization_id"]
        cursor.execute(
            "SELECT member_id, status FROM organization_members WHERE organization_id = %s AND user_id = %s FOR UPDATE;",
            (org_id, target_user_id),
        )
        target = cursor.fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Member not found")

        if body.action == "approve":
            cursor.execute("UPDATE organization_members SET status = 'active' WHERE member_id = %s;", (target["member_id"],))
            cursor.execute(
                """
                INSERT INTO organization_profiles (user_id, company_name, website, description, contact_phone, organization_id)
                SELECT %s, company_name, website, description, contact_phone, organization_id
                FROM organizations WHERE organization_id = %s
                ON CONFLICT (user_id) DO UPDATE SET
                    company_name = EXCLUDED.company_name,
                    website = EXCLUDED.website,
                    description = EXCLUDED.description,
                    contact_phone = EXCLUDED.contact_phone,
                    organization_id = EXCLUDED.organization_id;
                """,
                (target_user_id, org_id),
            )
        elif body.action == "remove":
            cursor.execute(
                "UPDATE projects SET organizer_id = %s WHERE organization_id = %s AND organizer_id = %s;",
                (current_user_id, org_id, target_user_id),
            )
            cursor.execute("DELETE FROM organization_members WHERE member_id = %s;", (target["member_id"],))
        elif body.action == "make_super":
            if target["status"] != "active":
                raise HTTPException(status_code=400, detail="Approve this organizer before transferring super role")
            cursor.execute(
                "UPDATE organization_members SET org_role = 'organizer' WHERE organization_id = %s AND user_id = %s;",
                (org_id, current_user_id),
            )
            cursor.execute(
                "UPDATE organization_members SET org_role = 'super_organizer' WHERE member_id = %s;",
                (target["member_id"],),
            )
        else:
            raise HTTPException(status_code=400, detail="Unknown action")

        conn.commit()
        return {"message": "Member updated"}
    except HTTPException:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


@app.get("/api/organizers/{organizer_id}/applications")
def get_organizer_applications(organizer_id: int, current_user_id: int = Depends(get_current_user_id)):
    if current_user_id != organizer_id:
        raise HTTPException(status_code=403, detail="You can only access your own organizer applications")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        member = get_user_org_membership(cursor, current_user_id)
        if member:
            if member["org_status"] != "active":
                return []
            cursor.execute(
                """
                SELECT r.registration_id, r.status, r.registered_at, r.motivation, r.rejection_reason,
                       r.hours_contributed, c.certificate_id,
                       p.project_id, p.title as project_title,
                       u.user_id as volunteer_id, u.full_name as volunteer_name, u.email as volunteer_email,
                       u.avatar_url as volunteer_avatar_url, vp.skills, vp.phone as volunteer_phone
                FROM registrations r
                JOIN projects p ON r.project_id = p.project_id
                JOIN users u ON r.user_id = u.user_id
                LEFT JOIN certificates c ON c.registration_id = r.registration_id
                LEFT JOIN volunteer_profiles vp ON u.user_id = vp.user_id
                WHERE p.organization_id = %s AND p.deleted_at IS NULL;
                """,
                (member["organization_id"],),
            )
            return cursor.fetchall()

        cursor.execute(
            """
            SELECT r.registration_id, r.status, r.registered_at, r.motivation, r.rejection_reason,
                   r.hours_contributed, c.certificate_id,
                   p.project_id, p.title as project_title,
                   u.user_id as volunteer_id, u.full_name as volunteer_name, u.email as volunteer_email,
                   u.avatar_url as volunteer_avatar_url, vp.skills, vp.phone as volunteer_phone
            FROM registrations r
            JOIN projects p ON r.project_id = p.project_id
            JOIN users u ON r.user_id = u.user_id
            LEFT JOIN certificates c ON c.registration_id = r.registration_id
            LEFT JOIN volunteer_profiles vp ON u.user_id = vp.user_id
            WHERE p.organizer_id = %s AND p.deleted_at IS NULL;
            """,
            (organizer_id,),
        )
        return cursor.fetchall()
    except Exception as e:
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.put("/api/applications/{registration_id}/status")
def update_application_status(registration_id: int, request: StatusUpdateRequest,
                              current_user_id: int = Depends(get_current_user_id)):
    if request.status not in ['confirmed', 'cancelled', 'pending']:
        raise HTTPException(status_code=400, detail="Invalid status value")
    if request.status == 'cancelled':
        reason = (request.rejection_reason or '').strip()
        if len(reason) < 5 or len(reason) > 500:
            raise HTTPException(status_code=400, detail="Rejection reason must be between 5 and 500 characters")

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT r.registration_id, r.status AS current_status, r.project_id,
                   p.organizer_id, p.organization_id, p.status AS project_status, p.max_capacity,
                   om.status AS member_status
            FROM registrations r
            JOIN projects p ON p.project_id = r.project_id
            LEFT JOIN organization_members om
              ON om.organization_id = p.organization_id AND om.user_id = %s
            WHERE r.registration_id = %s AND p.deleted_at IS NULL
            FOR UPDATE OF r, p;
            """,
            (current_user_id, registration_id),
        )
        application = cursor.fetchone()
        if not application:
            raise HTTPException(status_code=404, detail="Application not found")

        if application["organization_id"] is not None:
            if application["member_status"] != "active":
                raise HTTPException(status_code=403, detail="Only active company organizers can change this application")
        elif application["organizer_id"] != current_user_id:
            raise HTTPException(status_code=403, detail="Only the project organizer can change this application")

        if application["project_status"] == "cancelled":
            raise HTTPException(status_code=400, detail="Cannot change applications of a cancelled project")

        if request.expected_status and application["current_status"] != request.expected_status:
            raise HTTPException(status_code=409, detail="Application was already processed by another organizer. Please refresh.")

        if request.status == 'confirmed' and application["current_status"] != 'confirmed':
            cursor.execute(
                "SELECT COUNT(*) AS cnt FROM registrations WHERE project_id = %s AND status IN ('confirmed', 'attended');",
                (application["project_id"],),
            )
            if cursor.fetchone()["cnt"] >= application["max_capacity"]:
                raise HTTPException(status_code=409, detail="Project is already full")

        reason = (request.rejection_reason or '').strip() if request.status == 'cancelled' else None
        cursor.execute(
            "UPDATE registrations SET status = %s, rejection_reason = %s WHERE registration_id = %s RETURNING registration_id, status, rejection_reason;",
            (request.status, reason, registration_id),
        )
        updated = cursor.fetchone()

        if request.status != 'confirmed':
            cursor.execute(
                """
                UPDATE projects SET status = 'open'
                WHERE project_id = %s AND status = 'full'
                  AND (SELECT COUNT(*) FROM registrations WHERE project_id = %s AND status IN ('confirmed', 'attended')) < max_capacity;
                """,
                (application["project_id"], application["project_id"]),
            )

        conn.commit()
        return {"message": f"Application status updated to {request.status}", "application": updated}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.delete("/api/applications/{registration_id}")
def remove_volunteer_application(registration_id: int, current_user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT user_id FROM registrations WHERE registration_id = %s;", (registration_id,))
        application = cursor.fetchone()
        if not application:
            raise HTTPException(status_code=404, detail="Application not found")
        if application["user_id"] != current_user_id:
            raise HTTPException(status_code=403, detail="You can only withdraw your own application")
        cursor.execute("DELETE FROM registrations WHERE registration_id = %s;", (registration_id,))
        conn.commit()
        return {"message": "Volunteer application successfully deleted"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()
        
FONTS_DIR = os.path.join(os.path.dirname(__file__), "fonts")

LEVELS = [
    {"key": "seedling", "name": "Seedling", "min_hours": 0,
     "base": "#0B5444", "ink": "#FFFFFF", "accent": "#E2BC55", "dots": ("#FFFFFF", 0.05),
     "metal": ("#F6E3A1", "#D9B04C", "#9C7420"), "inner": "#0A3A2F",
     "emblem": "#F6E3A1", "rim": "#FFF4C9"},
    {"key": "sprout", "name": "Sprout", "min_hours": 10,
     "base": "#1F7A3D", "ink": "#FFFFFF", "accent": "#F2D77E", "dots": ("#FFFFFF", 0.06),
     "metal": ("#FFFFFF", "#DDE2E6", "#8E98A1"), "inner": "#0F3D1C",
     "emblem": "#F4F6F8", "rim": "#FFFFFF"},
    {"key": "tree", "name": "Tree", "min_hours": 25,
     "base": "#8A5A2B", "ink": "#FFFFFF", "accent": "#F6D38B", "dots": ("#FFFFFF", 0.06),
     "metal": ("#FFF3C4", "#F0D27A", "#B58A2E"), "inner": "#3B2410",
     "emblem": "#F6E3A1", "rim": "#FFF0C0"},
    {"key": "grove", "name": "Grove", "min_hours": 50,
     "base": "#9AA4AE", "ink": "#1B2530", "accent": "#243447", "dots": ("#000000", 0.06),
     "metal": ("#6B7580", "#3A434D", "#1A2027"), "inner": "#10151A",
     "emblem": "#E8EBEE", "rim": "#1B2530"},
    {"key": "forest", "name": "Forest", "min_hours": 100,
     "base": "#C9A23A", "ink": "#2B1B05", "accent": "#5A1F2B", "dots": ("#000000", 0.06),
     "metal": ("#B04A5A", "#7A1F2E", "#45101A"), "inner": "#2A0A10",
     "emblem": "#F2D77E", "rim": "#2B1B05"},
]
RECOMMENDATION_MIN_HOURS = 50


def get_level_info(total_hours) -> dict:
    total = float(total_hours or 0)
    index = 0
    for i, level in enumerate(LEVELS):
        if total >= level["min_hours"]:
            index = i
    current = LEVELS[index]
    nxt = LEVELS[index + 1] if index + 1 < len(LEVELS) else None
    if nxt:
        span = nxt["min_hours"] - current["min_hours"]
        progress = round((total - current["min_hours"]) / span * 100)
        hours_to_next = round(nxt["min_hours"] - total, 2)
    else:
        progress = 100
        hours_to_next = 0
    return {
        "total_hours": total,
        "level": index + 1,
        "level_key": current["key"],
        "level_name": current["name"],
        "next_level_key": nxt["key"] if nxt else None,
        "next_level_hours": nxt["min_hours"] if nxt else None,
        "hours_to_next": hours_to_next,
        "progress_percent": max(0, min(100, progress)),
    }

def shade(hex_color, dl=0.0, ds=0.0):
    r, g, b = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    l = max(0.0, min(1.0, l + dl))
    s = max(0.0, min(1.0, s + ds))
    return Color(*colorsys.hls_to_rgb(h, l, s))

def load_font(alias, filenames, fallback):
    for filename in filenames:
        path = os.path.join(FONTS_DIR, filename)
        if os.path.exists(path):
            if alias not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(alias, path))
            return alias
    return fallback


def font_supports(font_name, text):
    try:
        cmap = pdfmetrics.getFont(font_name).face.charToGlyph
    except AttributeError:
        # Built-in PDF fonts (Helvetica, Times-Roman) have Latin letters only,
        # so a Cyrillic or Kazakh name would come out as "NO GLYPH" boxes.
        try:
            text.encode("latin-1")
            return True
        except UnicodeEncodeError:
            return False
    return all(ord(ch) in cmap for ch in text if not ch.isspace())


def gradient_rect(pdf, x, y, w, h, line, colors, positions=None):
    pdf.saveState()
    path = pdf.beginPath()
    path.rect(x, y, w, h)
    pdf.clipPath(path, stroke=0, fill=0)
    pdf.linearGradient(line[0], line[1], line[2], line[3], colors, positions)
    pdf.restoreState()


def fill_polygon(pdf, points, color):
    path = pdf.beginPath()
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)
    path.close()
    pdf.setFillColor(color)
    pdf.drawPath(path, stroke=0, fill=1)


def draw_text(pdf, text, x, y, font, size, color, align="left", spacing=0.0, fake_bold=False):
    width = pdfmetrics.stringWidth(text, font, size) + spacing * len(text)
    if align == "center":
        x -= width / 2
    elif align == "right":
        x -= width
    pdf.saveState()
    pdf.setStrokeColor(color)
    pdf.setLineWidth(0.5)
    t = pdf.beginText(x, y)
    t.setFont(font, size)
    t.setCharSpace(spacing)
    t.setFillColor(color)
    if fake_bold:
        t.setTextRenderMode(2)
    t.textOut(text)
    pdf.drawText(t)
    pdf.restoreState()


def draw_star(pdf, cx, cy, r, color):
    points = []
    for i in range(10):
        radius = r if i % 2 == 0 else r * 0.42
        angle = math.radians(90 + i * 36)
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    fill_polygon(pdf, points, color)


def draw_wreath(pdf, cx, cy, radius, color, k=1.0):
    pdf.setFillColor(color)
    for side in (-1, 1):
        for i in range(8):
            ang = 270 + side * (12 + i * 15)
            rad = math.radians(ang)
            pdf.saveState()
            pdf.translate(cx + radius * math.cos(rad), cy + radius * math.sin(rad))
            pdf.rotate(ang + 90 if side == 1 else ang - 90)
            pdf.ellipse(-6.5 * k, -2.4 * k, 6.5 * k, 2.4 * k, stroke=0, fill=1)
            pdf.restoreState()

def draw_medal(pdf, cx, cy, r, font, theme, label):
    metal_light, metal, metal_dark = (HexColor(c) for c in theme["metal"])
    inner = HexColor(theme["inner"])
    emblem = HexColor(theme["emblem"])
    rim = HexColor(theme["rim"])
    k = r / 50

    # Soft shadow under the medal
    pdf.saveState()
    pdf.setFillColor(HexColor("#000000"))
    pdf.setFillAlpha(0.18)
    pdf.circle(cx + 5 * k, cy - 8 * k, r + 10 * k, stroke=0, fill=1)
    pdf.setFillAlpha(0.30)
    pdf.circle(cx + 3 * k, cy - 5 * k, r + 6 * k, stroke=0, fill=1)
    pdf.restoreState()

    # Ribbon tails
    top = cy - r + 8 * k
    for dx, color in ((-16 * k, metal_dark), (14 * k, metal)):
        fill_polygon(pdf, [
            (cx + dx - 13 * k, top), (cx + dx + 13 * k, top),
            (cx + dx + 13 * k, top - 64 * k), (cx + dx, top - 50 * k),
            (cx + dx - 13 * k, top - 64 * k),
        ], color)

    # Contrast rim, then the metal disc
    pdf.setFillColor(rim)
    pdf.circle(cx, cy, r + 4 * k, stroke=0, fill=1)
    pdf.setFillColor(metal_dark)
    pdf.circle(cx, cy, r, stroke=0, fill=1)

    pdf.saveState()
    ring = pdf.beginPath()
    ring.circle(cx, cy, r - 3 * k)
    pdf.clipPath(ring, stroke=0, fill=0)
    pdf.linearGradient(cx - r, cy + r, cx + r, cy - r, (metal_light, metal, metal_dark), (0, 0.5, 1))
    pdf.restoreState()

    pdf.setFillColor(metal_light)
    pdf.circle(cx, cy, r - 8 * k, stroke=0, fill=1)
    pdf.setFillColor(metal)
    pdf.circle(cx, cy, r - 10 * k, stroke=0, fill=1)
    pdf.setFillColor(inner)
    pdf.circle(cx, cy, r - 14 * k, stroke=0, fill=1)

    draw_wreath(pdf, cx, cy, r - 21 * k, emblem, k)
    draw_star(pdf, cx, cy + 10 * k, 5 * k, emblem)
    draw_text(pdf, label, cx, cy - 4 * k, font, 6.5 * k, emblem, align="center", spacing=0.6, fake_bold=True)

def build_certificate_pdf(c) -> bytes:
    sans = load_font("CertSans", ["DejaVuSans.ttf"], "Helvetica")
    serif = load_font("CertSerif", ["DejaVuSerif.ttf"], "Times-Roman")
    script = load_font("CertScript", ["Script.ttf", "DejaVuSerif-Italic.ttf"], serif)

    theme = LEVELS[c["level"]["level"] - 1]
    accent = HexColor(theme["accent"])
    ink = HexColor(theme["ink"])

    def S(dl):
        return shade(theme["base"], dl)

    page = landscape(A4)
    W, H = page
    M = 24
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=page)

    # Background
    gradient_rect(pdf, 0, 0, W, H, (0, H, W, 0), (S(-0.08), S(0), S(-0.06)), (0, 0.5, 1))

    # Subtle dotted pattern
    pdf.setFillColor(HexColor(theme["dots"][0]))
    pdf.setFillAlpha(theme["dots"][1])
    row, y = 0, M
    while y < H - M:
        x = M + (10 if row % 2 else 0)
        while x < W - M:
            pdf.circle(x, y, 1.1, stroke=0, fill=1)
            x += 20
        y += 14
        row += 1
    pdf.setFillAlpha(1)

    def top(t):
        return H - t

    # Low-poly facets (top-left)
    facets = [
        ([(M, top(M)), (70, top(M)), (M, top(70))], 0.28),
        ([(M, top(M)), (135, top(M)), (M, top(140))], 0.20),
        ([(135, top(M)), (M, top(140)), (120, top(190))], 0.11),
        ([(M, top(140)), (120, top(190)), (M, top(280))], 0.16),
        ([(120, top(190)), (M, top(280)), (110, top(330))], 0.06),
        ([(M, top(280)), (110, top(330)), (M, top(400))], 0.11),
    ]
    for points, dl in facets:
        fill_polygon(pdf, points, S(dl))

    # Drape with folds
    drape_x, drape_w = 150, 112
    widths = [14, 18, 16, 20, 16, 14, 14]
    offsets = [-0.02, 0.05, 0.0, 0.10, 0.01, 0.04, -0.04]
    x = drape_x
    for w, dl in zip(widths, offsets):
        gradient_rect(pdf, x, M, w, H - 2 * M, (x, 0, x + w, 0),
                      (S(-0.08), S(dl), S(-0.06)), (0, 0.5, 1))
        x += w

    # Medal
    medal_cx = drape_x + drape_w / 2
    draw_medal(pdf, medal_cx, H * 0.50, 64, sans, theme, "VOLUNTEER")

    # Frame
    pdf.setStrokeColor(accent)
    pdf.setLineWidth(1.4)
    pdf.rect(M, M, W - 2 * M, H - 2 * M, stroke=1, fill=0)

    # Texts
    left = 300
    right = W - 70
    width = right - left

    draw_text(pdf, "CERTIFICATE", left, top(150), serif, 40, ink, spacing=3)
    draw_text(pdf, "OF APPRECIATION", left, top(178), serif, 13, ink, spacing=2)
    draw_text(pdf, "PROUDLY PRESENTED TO", left, top(222), sans, 12, ink, spacing=1.5, fake_bold=True)

    name = c["volunteer_name"][:50]
    name_font = script if font_supports(script, name) else sans
    size = 46
    while pdfmetrics.stringWidth(name, name_font, size) > width and size > 20:
        size -= 2
    draw_text(pdf, name, left, top(292), name_font, size, accent)

    hours = f"{float(c['hours']):g}"
    text = (f"for volunteering in the project \u201c{c['project_title'][:80]}\u201d "
            f"and contributing {hours} hours of service to the community.")
    lines = simpleSplit(text, sans, 12, width)
    line_y = top(340)
    for line in lines[:4]:
        draw_text(pdf, line, left, line_y, sans, 12, ink)
        line_y -= 18

    # Date and organizer lines
    base = top(488)
    pdf.setStrokeColor(accent)
    pdf.setLineWidth(0.8)
    pdf.line(left, base, left + 150, base)
    pdf.line(left + 270, base, left + 420, base)

    draw_text(pdf, f"{c['issued_at']:%d.%m.%Y}", left + 75, base + 6, sans, 11, ink, align="center")
    issuer = (c["issuer_name"] or "")[:30]
    draw_text(pdf, issuer, left + 345, base + 6, sans, 11, ink, align="center")
    draw_text(pdf, "DATE", left + 75, base - 14, sans, 8, ink, align="center", spacing=1.2, fake_bold=True)
    draw_text(pdf, "ORGANIZER", left + 345, base - 14, sans, 8, ink, align="center", spacing=1.2, fake_bold=True)

    draw_text(pdf, f"Certificate ID: {c['certificate_code']}", (left + right) / 2, M + 14,
              sans, 8, accent, align="center")

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()

@app.post("/api/applications/{registration_id}/certificate")
def issue_certificate(registration_id: int, request: CertificateIssueRequest,
                      current_user_id: int = Depends(get_current_user_id)):
    if request.hours <= 0 or request.hours > 999:
        raise HTTPException(status_code=400, detail="Hours must be between 0 and 999")

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT r.registration_id, r.user_id AS volunteer_id, r.status, r.project_id,
                   p.organizer_id, p.organization_id, om.status AS member_status
            FROM registrations r
            JOIN projects p ON p.project_id = r.project_id
            LEFT JOIN organization_members om
              ON om.organization_id = p.organization_id AND om.user_id = %s
            WHERE r.registration_id = %s AND p.deleted_at IS NULL
            FOR UPDATE OF r;
            """,
            (current_user_id, registration_id),
        )
        application = cursor.fetchone()
        if not application:
            raise HTTPException(status_code=404, detail="Application not found")

        if application["organization_id"] is not None:
            if application["member_status"] != "active":
                raise HTTPException(status_code=403, detail="Only active company organizers can issue certificates")
        elif application["organizer_id"] != current_user_id:
            raise HTTPException(status_code=403, detail="Only the project organizer can issue certificates")

        if application["status"] not in ("confirmed", "attended"):
            raise HTTPException(status_code=400, detail="Only confirmed volunteers can receive a certificate")

        cursor.execute("SELECT 1 FROM certificates WHERE registration_id = %s;", (registration_id,))
        if cursor.fetchone():
            raise HTTPException(status_code=409, detail="Certificate was already issued")

        cursor.execute(
            "UPDATE registrations SET status = 'attended', hours_contributed = %s WHERE registration_id = %s;",
            (request.hours, registration_id),
        )
        cursor.execute(
            """
            INSERT INTO certificates (registration_id, volunteer_id, project_id, issued_by, hours)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING certificate_id, certificate_code;
            """,
            (registration_id, application["volunteer_id"], application["project_id"],
             current_user_id, request.hours),
        )
        cert = cursor.fetchone()
        conn.commit()
        return {
            "message": "Certificate issued",
            "certificate_id": cert["certificate_id"],
            "certificate_code": str(cert["certificate_code"]),
        }
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.get("/api/users/{user_id}/certificates")
def get_user_certificates(user_id: int, current_user_id: int = Depends(get_current_user_id)):
    if current_user_id != user_id:
        raise HTTPException(status_code=403, detail="You can only access your own certificates")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT c.certificate_id, c.hours, c.issued_at, c.certificate_code,
                   p.title AS project_title
            FROM certificates c
            JOIN projects p ON p.project_id = c.project_id
            WHERE c.volunteer_id = %s
            ORDER BY c.issued_at DESC;
            """,
            (user_id,),
        )
        return cursor.fetchall()
    finally:
        cursor.close()
        conn.close()


@app.get("/api/certificates/{certificate_id}/pdf")
def download_certificate_pdf(certificate_id: int, current_user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT c.certificate_id, c.volunteer_id, c.hours, c.certificate_code, c.issued_at,
                   v.full_name AS volunteer_name,
                   p.title AS project_title, p.organizer_id, p.organization_id,
                   COALESCE(o.company_name, ou.full_name) AS issuer_name,
                   om.status AS member_status
            FROM certificates c
            JOIN users v ON v.user_id = c.volunteer_id
            JOIN projects p ON p.project_id = c.project_id
            JOIN users ou ON ou.user_id = p.organizer_id
            LEFT JOIN organizations o ON o.organization_id = p.organization_id
            LEFT JOIN organization_members om
              ON om.organization_id = p.organization_id AND om.user_id = %s
            WHERE c.certificate_id = %s;
            """,
            (current_user_id, certificate_id),
        )
        cert = cursor.fetchone()
        if not cert:
            raise HTTPException(status_code=404, detail="Certificate not found")

        allowed = (
            cert["volunteer_id"] == current_user_id
            or cert["organizer_id"] == current_user_id
            or cert["member_status"] == "active"
        )
        if not allowed:
            raise HTTPException(status_code=403, detail="You cannot access this certificate")

        cursor.execute(
            """
            SELECT COALESCE(SUM(hours), 0) AS total
            FROM certificates
            WHERE volunteer_id = %s AND (issued_at, certificate_id) <= (%s, %s);
            """,
            (cert["volunteer_id"], cert["issued_at"], cert["certificate_id"]),
        )
        row = cursor.fetchone()
        total = row["total"] if row else cert["hours"]

        cert = dict(cert)
        cert["total_hours"] = total
        cert["level"] = get_level_info(total)

        return Response(
            content=build_certificate_pdf(cert),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="certificate-{certificate_id}.pdf"'},
        )
    finally:
        cursor.close()
        conn.close()

@app.get("/api/certificates/verify/{code}")
def verify_certificate(code: str):
    try:
        uuid.UUID(code)
    except ValueError:
        raise HTTPException(status_code=404, detail="Certificate not found")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT v.full_name AS volunteer_name, p.title AS project_title,
                   c.hours, c.issued_at
            FROM certificates c
            JOIN users v ON v.user_id = c.volunteer_id
            JOIN projects p ON p.project_id = c.project_id
            WHERE c.certificate_code = %s;
            """,
            (code,),
        )
        cert = cursor.fetchone()
        if not cert:
            raise HTTPException(status_code=404, detail="Certificate not found")
        return {"valid": True, **cert}
    finally:
        cursor.close()
        conn.close()
        
def fit_text(text, font, size, max_width):
    text = text or ""
    if pdfmetrics.stringWidth(text, font, size) <= max_width:
        return text
    while text and pdfmetrics.stringWidth(text + "…", font, size) > max_width:
        text = text[:-1]
    return text + "…"

LETTER_NAVY = "#1F3A70"
LETTER_BLUE = "#2D8FD5"
LETTER_TEXT = "#2B2F36"
LETTER_GRAY = "#6B7280"

LETTER_CONTACTS = {
    "phone": os.getenv("LETTER_PHONE", "+7 707 684 5132"),
    "address": os.getenv("LETTER_ADDRESS", "Almaty, Kazakhstan"),
    "website": os.getenv("LETTER_WEBSITE", "helpinghands.com"),
}


def draw_justified(pdf, text, x, y, width, font, size, color, leading):
    lines = simpleSplit(text, font, size, width)
    for index, line in enumerate(lines):
        words = line.split(" ")
        if index < len(lines) - 1 and len(words) > 1:
            words_width = sum(pdfmetrics.stringWidth(w, font, size) for w in words)
            gap = (width - words_width) / (len(words) - 1)
            cursor = x
            for word in words:
                draw_text(pdf, word, cursor, y, font, size, color)
                cursor += pdfmetrics.stringWidth(word, font, size) + gap
        else:
            draw_text(pdf, line, x, y, font, size, color)
        y -= leading
    return y


def draw_logo(pdf, cx, cy, r, navy, blue):
    s = r / 30
    pdf.setStrokeColor(navy)
    pdf.setLineWidth(6 * s)
    pdf.circle(cx, cy, r - 3 * s, stroke=1, fill=0)

    pdf.setFillColor(blue)
    pdf.circle(cx - 6.5 * s, cy + 5 * s, 8.5 * s, stroke=0, fill=1)
    pdf.circle(cx + 6.5 * s, cy + 5 * s, 8.5 * s, stroke=0, fill=1)
    fill_polygon(pdf, [(cx - 14.2 * s, cy + 2.6 * s), (cx + 14.2 * s, cy + 2.6 * s), (cx, cy - 13 * s)], blue)

    pdf.setStrokeColor(navy)
    pdf.setLineWidth(3.2 * s)
    pdf.setLineCap(1)
    pdf.arc(cx - 17 * s, cy - 21 * s, cx + 17 * s, cy + 9 * s, 205, 130)


def draw_contact_icon(pdf, cx, cy, kind, navy):
    white = HexColor("#FFFFFF")
    pdf.setFillColor(navy)
    pdf.circle(cx, cy, 13, stroke=0, fill=1)
    pdf.setFillColor(white)
    pdf.setStrokeColor(white)
    if kind == "phone":
        pdf.setLineWidth(3.4)
        pdf.setLineCap(1)
        pdf.arc(cx + 3 - 7, cy + 3 - 7, cx + 3 + 7, cy + 3 + 7, 180, 90)
        pdf.setFillColor(white)
        pdf.circle(cx - 4, cy + 3, 2.4, stroke=0, fill=1)
        pdf.circle(cx + 3, cy - 4, 2.4, stroke=0, fill=1)
    elif kind == "pin":
        pdf.circle(cx, cy + 2.2, 5, stroke=0, fill=1)
        fill_polygon(pdf, [(cx - 4.4, cy + 0.2), (cx + 4.4, cy + 0.2), (cx, cy - 7)], white)
        pdf.setFillColor(navy)
        pdf.circle(cx, cy + 2.2, 2, stroke=0, fill=1)
    elif kind == "mail":
        pdf.roundRect(cx - 7, cy - 4.6, 14, 9.2, 1.5, stroke=0, fill=1)
        pdf.setStrokeColor(navy)
        pdf.setLineWidth(1)
        pdf.line(cx - 6.2, cy + 3.6, cx, cy - 0.8)
        pdf.line(cx + 6.2, cy + 3.6, cx, cy - 0.8)


def long_date(value):
    return value.strftime("%B ") + str(value.day) + value.strftime(", %Y")

def build_recommendation_letter_pdf(data) -> bytes:
    sans = load_font("CertSans", ["DejaVuSans.ttf"], "Helvetica")
    serif = load_font("CertSerif", ["DejaVuSerif.ttf"], "Times-Roman")
    script = load_font("CertScript", ["Script.ttf", "DejaVuSerif-Italic.ttf"], serif)

    navy = HexColor(LETTER_NAVY)
    blue = HexColor(LETTER_BLUE)
    ink = HexColor(LETTER_TEXT)
    gray = HexColor(LETTER_GRAY)

    W, H = A4
    left, right = 60, W - 60
    width = right - left
    center = W / 2

    def top(t):
        return H - t

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)

    # Logo and brand name
    draw_logo(pdf, center, top(82), 30, navy, blue)
    brand_size = 17
    first, second = "HELPING ", "HANDS"
    w1 = pdfmetrics.stringWidth(first, sans, brand_size)
    w2 = pdfmetrics.stringWidth(second, sans, brand_size)
    start = center - (w1 + w2) / 2
    draw_text(pdf, first, start, top(140), sans, brand_size, navy, fake_bold=True)
    draw_text(pdf, second, start + w1, top(140), sans, brand_size, blue, fake_bold=True)

    # Title
    draw_text(pdf, "LETTER OF RECOMMENDATION", center, top(190), sans, 15, navy,
              align="center", spacing=5.5, fake_bold=True)

    # Recipient and date
    draw_text(pdf, "Letter to:", left, top(240), sans, 10, ink, fake_bold=True)
    draw_text(pdf, "Admissions committee or employer", left, top(258), sans, 10, ink, fake_bold=True)
    draw_text(pdf, "Any organization concerned", left, top(272), sans, 10, ink)
    draw_text(pdf, "Date:", right, top(240), sans, 10, ink, align="right", fake_bold=True)
    draw_text(pdf, long_date(datetime.utcnow()), right, top(256), sans, 10, ink, align="right")

    draw_text(pdf, "To Whom It May Concern:", left, top(305), sans, 10, ink, fake_bold=True)

    # Introduction
    level = data["level"]
    items = data["items"]
    intro = (
        f"This letter confirms that {data['volunteer_name']} has volunteered through the Helping Hands "
        f"platform, which connects volunteers with local social, environmental and community projects. "
        f"The volunteer completed {data['total_hours']:g} hours across {len(items)} project(s) and has "
        f"reached the level \u201c{level['level_name']}\u201d (level {level['level']} of {len(LEVELS)}). "
        f"The completed projects are listed below."
    )
    y = draw_justified(pdf, intro, left, top(330), width, sans, 10, ink, 15)

    # Projects table
    y -= 12
    draw_text(pdf, "PROJECT", left, y, sans, 8, navy, spacing=1, fake_bold=True)
    draw_text(pdf, "ORGANIZER", left + 245, y, sans, 8, navy, spacing=1, fake_bold=True)
    draw_text(pdf, "DATE", left + 380, y, sans, 8, navy, spacing=1, fake_bold=True)
    draw_text(pdf, "HOURS", right, y, sans, 8, navy, align="right", spacing=1, fake_bold=True)
    y -= 6
    pdf.setStrokeColor(navy)
    pdf.setLineWidth(0.8)
    pdf.line(left, y, right, y)
    y -= 15

    max_rows = 6
    for item in items[:max_rows]:
        draw_text(pdf, fit_text(item["project_title"], sans, 9.5, 235), left, y, sans, 9.5, ink)
        draw_text(pdf, fit_text(item["issuer_name"], sans, 9.5, 125), left + 245, y, sans, 9.5, ink)
        draw_text(pdf, f"{item['issued_at']:%d.%m.%Y}", left + 380, y, sans, 9.5, ink)
        draw_text(pdf, f"{float(item['hours']):g}", right, y, sans, 9.5, ink, align="right")
        y -= 16
    if len(items) > max_rows:
        draw_text(pdf, f"... and {len(items) - max_rows} more project(s)", left, y, sans, 9.5, gray)
        y -= 16
    pdf.setStrokeColor(HexColor("#D5DAE3"))
    pdf.setLineWidth(0.5)
    pdf.line(left, y + 8, right, y + 8)

    # Closing paragraph
    y -= 14
    closing = (
        "The hours above were confirmed by the organizers of each project and recorded as certificates "
        "on the Helping Hands platform. Every certificate has a unique code that can be verified online. "
        "This letter was generated automatically from those records and states facts only."
    )
    y = draw_justified(pdf, closing, left, y, width, sans, 10, ink, 15)

    # Signature
    y -= 14
    draw_text(pdf, "Best regards,", left, y, sans, 10, ink)
    y -= 34
    draw_text(pdf, "Helping Hands", left, y, script, 24, blue)
    y -= 24
    draw_text(pdf, "Helping Hands Volunteer Platform", left, y, sans, 10, ink, fake_bold=True)
    y -= 14
    draw_text(pdf, "Automatically generated document", left, y, sans, 10, ink)

    # Footer
    pdf.setStrokeColor(navy)
    pdf.setLineWidth(2.2)
    pdf.line(left, 100, right, 100)

    columns = [
        ("phone", [LETTER_CONTACTS["phone"], ""]),
        ("pin", [part.strip() for part in LETTER_CONTACTS["address"].split(",", 1)]),
        ("website", [LETTER_CONTACTS["website"]]),
    ]
    col_x = [left, left + 140, left + 280]
    for (kind, lines), x in zip(columns, col_x):
        draw_contact_icon(pdf, x + 13, 66, kind, navy)
        text_y = 70
        for line in lines:
            if line:
                draw_text(pdf, fit_text(line, sans, 9, right - (x + 33)), x + 33, text_y, sans, 9, ink)
            text_y -= 14

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


@app.get("/api/users/{user_id}/progress")
def get_user_progress(user_id: int, current_user_id: int = Depends(get_current_user_id)):
    if current_user_id != user_id:
        raise HTTPException(status_code=403, detail="You can only access your own progress")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT COALESCE(SUM(hours), 0) AS total_hours, COUNT(*) AS certificates_count "
            "FROM certificates WHERE volunteer_id = %s;",
            (user_id,),
        )
        row = cursor.fetchone()
        info = get_level_info(row["total_hours"])
        info["certificates_count"] = row["certificates_count"]
        info["letter_min_hours"] = RECOMMENDATION_MIN_HOURS
        info["letter_available"] = info["total_hours"] >= RECOMMENDATION_MIN_HOURS
        return info
    finally:
        cursor.close()
        conn.close()


@app.get("/api/users/{user_id}/recommendation-letter")
def download_recommendation_letter(user_id: int, current_user_id: int = Depends(get_current_user_id)):
    if current_user_id != user_id:
        raise HTTPException(status_code=403, detail="You can only download your own letter")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT full_name FROM users WHERE user_id = %s;", (user_id,))
        user = cursor.fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        cursor.execute(
            """
            SELECT c.hours, c.issued_at, p.title AS project_title,
                   COALESCE(o.company_name, ou.full_name) AS issuer_name
            FROM certificates c
            JOIN projects p ON p.project_id = c.project_id
            JOIN users ou ON ou.user_id = p.organizer_id
            LEFT JOIN organizations o ON o.organization_id = p.organization_id
            WHERE c.volunteer_id = %s
            ORDER BY c.issued_at;
            """,
            (user_id,),
        )
        items = cursor.fetchall()
        total = sum(float(item["hours"]) for item in items)
        if total < RECOMMENDATION_MIN_HOURS:
            raise HTTPException(status_code=403, detail="Not enough volunteer hours for a recommendation letter")
        data = {
            "volunteer_name": user["full_name"],
            "total_hours": total,
            "items": items,
            "level": get_level_info(total),
        }
        return Response(
            content=build_recommendation_letter_pdf(data),
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="recommendation-letter.pdf"'},
        )
    finally:
        cursor.close()
        conn.close()

# ==========================================
# ADMIN PANEL (role = 'admin' only)
# ==========================================
# Every /api/admin/* endpoint first checks the role in the DATABASE (not only in the token),
# so a volunteer who edits the frontend or calls the API directly still gets 403.

ADMIN_ROLES = ("volunteer", "organizer", "initiator", "admin")
PROJECT_STATUSES = ("draft", "open", "full", "completed", "cancelled")
IDEA_STATUSES = ("open", "adopted", "rejected")


class AdminUserCreate(BaseModel):
    full_name: str
    email: str
    password: str
    role: str = "volunteer"


class AdminUserUpdate(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None
    email_verified: Optional[bool] = None


class AdminProjectUpdate(BaseModel):
    title: Optional[str] = None
    city: Optional[str] = None
    category: Optional[str] = None
    status: Optional[str] = None
    max_capacity: Optional[int] = None


class AdminIdeaUpdate(BaseModel):
    title: Optional[str] = None
    status: Optional[str] = None
    rejection_reason: Optional[str] = None


def require_admin(cursor, user_id: int):
    cursor.execute("SELECT role, is_active FROM users WHERE user_id = %s;", (user_id,))
    row = cursor.fetchone()
    if not row or row["role"] != "admin" or not row["is_active"]:
        raise HTTPException(status_code=403, detail="admin_only")


@app.get("/api/admin/stats")
def admin_stats(user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        cursor.execute("SELECT role, COUNT(*) AS n FROM users GROUP BY role;")
        by_role = {r["role"]: r["n"] for r in cursor.fetchall()}
        counts = {}
        for key, sql in (
            ("projects", "SELECT COUNT(*) AS n FROM projects;"),
            ("applications", "SELECT COUNT(*) AS n FROM registrations;"),
            ("ideas", "SELECT COUNT(*) AS n FROM project_ideas;"),
            ("organizations", "SELECT COUNT(*) AS n FROM organizations;"),
            ("organizations_pending", "SELECT COUNT(*) AS n FROM organizations WHERE verification_status = 'pending';"),
            ("certificates", "SELECT COUNT(*) AS n FROM certificates;"),
        ):
            cursor.execute(sql)
            counts[key] = cursor.fetchone()["n"]
        return {"users_total": sum(by_role.values()), "users_by_role": by_role, **counts}
    finally:
        cursor.close()
        conn.close()


# ---------- Users: Create / Read / Update / Delete ----------

@app.get("/api/admin/users")
def admin_list_users(q: Optional[str] = None, role: Optional[str] = None, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        where, params = [], []
        if q:
            where.append("(u.full_name ILIKE %s OR u.email ILIKE %s)")
            params += [f"%{q.strip()}%", f"%{q.strip()}%"]
        if role:
            where.append("u.role = %s")
            params.append(role)
        cursor.execute(
            "SELECT u.user_id, u.full_name, u.email, u.role, u.is_active, u.email_verified, u.created_at, "
            "o.company_name "
            "FROM users u "
            "LEFT JOIN organization_members m ON m.user_id = u.user_id "
            "LEFT JOIN organizations o ON o.organization_id = m.organization_id "
            + ("WHERE " + " AND ".join(where) + " " if where else "")
            + "ORDER BY u.created_at DESC, u.user_id DESC LIMIT 500;",
            params,
        )
        return cursor.fetchall()
    finally:
        cursor.close()
        conn.close()


@app.post("/api/admin/users")
def admin_create_user(request: AdminUserCreate, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        role = (request.role or "volunteer").strip().lower()
        if role not in ADMIN_ROLES:
            raise HTTPException(status_code=400, detail="Invalid role")
        if not request.full_name.strip() or "@" not in request.email:
            raise HTTPException(status_code=400, detail="Name and a valid email are required")
        validate_new_password(request.password)
        cursor.execute("SELECT 1 FROM users WHERE lower(email) = lower(%s);", (request.email.strip(),))
        if cursor.fetchone():
            raise HTTPException(status_code=400, detail="already_exists")
        # Accounts created by the admin are trusted, so their email counts as verified
        cursor.execute(
            "INSERT INTO users (full_name, email, password_hash, role, email_verified) "
            "VALUES (%s, %s, %s, %s, true) RETURNING user_id, full_name, email, role, is_active, email_verified, created_at;",
            (request.full_name.strip(), request.email.strip(), hash_password(request.password), role),
        )
        new_user = cursor.fetchone()
        if role in ("volunteer", "initiator"):
            cursor.execute("INSERT INTO volunteer_profiles (user_id) VALUES (%s) ON CONFLICT DO NOTHING;", (new_user["user_id"],))
        conn.commit()
        return new_user
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.put("/api/admin/users/{target_id}")
def admin_update_user(target_id: int, request: AdminUserUpdate, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        if target_id == user_id and (request.role not in (None, "admin") or request.is_active is False):
            raise HTTPException(status_code=400, detail="You cannot remove your own admin access")
        fields, params = [], []
        if request.full_name is not None:
            if not request.full_name.strip():
                raise HTTPException(status_code=400, detail="Name cannot be empty")
            fields.append("full_name = %s"); params.append(request.full_name.strip())
        if request.role is not None:
            if request.role not in ADMIN_ROLES:
                raise HTTPException(status_code=400, detail="Invalid role")
            fields.append("role = %s"); params.append(request.role)
        if request.is_active is not None:
            fields.append("is_active = %s"); params.append(request.is_active)
        if request.email_verified is not None:
            fields.append("email_verified = %s"); params.append(request.email_verified)
        if not fields:
            raise HTTPException(status_code=400, detail="Nothing to update")
        params.append(target_id)
        cursor.execute(
            f"UPDATE users SET {', '.join(fields)} WHERE user_id = %s "
            "RETURNING user_id, full_name, email, role, is_active, email_verified, created_at;",
            params,
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        if row["role"] in ("volunteer", "initiator"):
            cursor.execute("INSERT INTO volunteer_profiles (user_id) VALUES (%s) ON CONFLICT DO NOTHING;", (target_id,))
        conn.commit()
        return row
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.delete("/api/admin/users/{target_id}")
def admin_delete_user(target_id: int, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        if target_id == user_id:
            raise HTTPException(status_code=400, detail="You cannot delete your own account here")
        cursor.execute("SELECT COUNT(*) AS n FROM projects WHERE organizer_id = %s;", (target_id,))
        if cursor.fetchone()["n"]:
            # projects.organizer_id is ON DELETE RESTRICT: projects must not lose their organizer
            raise HTTPException(status_code=409, detail="user_has_projects")
        cursor.execute("DELETE FROM users WHERE user_id = %s RETURNING user_id;", (target_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="User not found")
        conn.commit()
        return {"deleted": target_id}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


# ---------- Projects: Read / Update / Delete ----------

@app.get("/api/admin/projects")
def admin_list_projects(q: Optional[str] = None, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        params = []
        where = ""
        if q:
            where = "WHERE p.title ILIKE %s OR p.city ILIKE %s OR o.company_name ILIKE %s "
            params = [f"%{q.strip()}%"] * 3
        cursor.execute(
            "SELECT p.project_id, p.title, p.city, p.category, p.status, p.max_capacity, p.start_datetime, "
            "u.full_name AS organizer_name, o.company_name, "
            "(SELECT COUNT(*) FROM registrations r WHERE r.project_id = p.project_id) AS applications "
            "FROM projects p JOIN users u ON u.user_id = p.organizer_id "
            "LEFT JOIN organizations o ON o.organization_id = p.organization_id "
            + where + "ORDER BY p.start_datetime DESC LIMIT 500;",
            params,
        )
        return cursor.fetchall()
    finally:
        cursor.close()
        conn.close()


@app.put("/api/admin/projects/{project_id}")
def admin_update_project(project_id: int, request: AdminProjectUpdate, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        fields, params = [], []
        for name in ("title", "city", "category"):
            value = getattr(request, name)
            if value is not None:
                if not value.strip():
                    raise HTTPException(status_code=400, detail=f"{name} cannot be empty")
                fields.append(f"{name} = %s"); params.append(value.strip())
        if request.status is not None:
            if request.status not in PROJECT_STATUSES:
                raise HTTPException(status_code=400, detail="Invalid status")
            fields.append("status = %s"); params.append(request.status)
        if request.max_capacity is not None:
            if request.max_capacity < 1:
                raise HTTPException(status_code=400, detail="Capacity must be at least 1")
            fields.append("max_capacity = %s"); params.append(request.max_capacity)
        if not fields:
            raise HTTPException(status_code=400, detail="Nothing to update")
        params.append(project_id)
        cursor.execute(
            f"UPDATE projects SET {', '.join(fields)} WHERE project_id = %s "
            "RETURNING project_id, title, city, category, status, max_capacity;",
            params,
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Project not found")
        conn.commit()
        return row
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.delete("/api/admin/projects/{project_id}")
def admin_delete_project(project_id: int, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        # registrations.project_id is ON DELETE RESTRICT, so applications go first (certificates cascade with them)
        cursor.execute("DELETE FROM registrations WHERE project_id = %s;", (project_id,))
        cursor.execute("DELETE FROM projects WHERE project_id = %s RETURNING project_id;", (project_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Project not found")
        conn.commit()
        return {"deleted": project_id}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


# ---------- Ideas: Read / Update / Delete ----------

@app.get("/api/admin/ideas")
def admin_list_ideas(q: Optional[str] = None, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        params = []
        where = ""
        if q:
            where = "WHERE i.title ILIKE %s OR i.city ILIKE %s OR u.full_name ILIKE %s "
            params = [f"%{q.strip()}%"] * 3
        cursor.execute(
            "SELECT i.idea_id, i.title, i.category, i.city, i.status, i.votes_count, i.created_at, "
            "i.created_project_id, u.full_name AS author_name "
            "FROM project_ideas i JOIN users u ON u.user_id = i.author_id "
            + where + "ORDER BY i.created_at DESC LIMIT 500;",
            params,
        )
        return cursor.fetchall()
    finally:
        cursor.close()
        conn.close()


@app.put("/api/admin/ideas/{idea_id}")
def admin_update_idea(idea_id: int, request: AdminIdeaUpdate, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        fields, params = [], []
        if request.title is not None:
            if not request.title.strip():
                raise HTTPException(status_code=400, detail="Title cannot be empty")
            fields.append("title = %s"); params.append(request.title.strip())
        if request.status is not None:
            if request.status not in IDEA_STATUSES:
                raise HTTPException(status_code=400, detail="Invalid status")
            fields.append("status = %s"); params.append(request.status)
        if request.rejection_reason is not None:
            fields.append("rejection_reason = %s"); params.append(request.rejection_reason.strip() or None)
        if not fields:
            raise HTTPException(status_code=400, detail="Nothing to update")
        params.append(idea_id)
        cursor.execute(
            f"UPDATE project_ideas SET {', '.join(fields)} WHERE idea_id = %s "
            "RETURNING idea_id, title, status, rejection_reason;",
            params,
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Idea not found")
        conn.commit()
        return row
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.delete("/api/admin/ideas/{idea_id}")
def admin_delete_idea(idea_id: int, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        cursor.execute("DELETE FROM project_ideas WHERE idea_id = %s RETURNING idea_id;", (idea_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Idea not found")
        conn.commit()
        return {"deleted": idea_id}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()



# ---------- Organizations: Read / verify (Update) / Delete ----------
# New companies start as 'pending' and cannot publish projects until the admin approves them.

ORG_VERIFICATION = ("pending", "approved", "rejected")


class AdminOrganizationUpdate(BaseModel):
    company_name: Optional[str] = None
    website: Optional[str] = None
    description: Optional[str] = None
    verification_status: Optional[str] = None
    verification_note: Optional[str] = None


@app.get("/api/admin/organizations")
def admin_list_organizations(q: Optional[str] = None, status: Optional[str] = None, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        where, params = [], []
        if q:
            where.append("(o.company_name ILIKE %s OR o.website ILIKE %s OR su.email ILIKE %s)")
            params += [f"%{q.strip()}%"] * 3
        if status:
            where.append("o.verification_status = %s")
            params.append(status)
        cursor.execute(
            "SELECT o.organization_id, o.company_name, o.website, o.description, o.invite_code, "
            "o.verification_status, o.verification_note, o.verified_at, o.created_at, "
            "su.full_name AS owner_name, su.email AS owner_email, "
            "(SELECT COUNT(*) FROM organization_members m WHERE m.organization_id = o.organization_id) AS members_count, "
            "(SELECT COUNT(*) FROM projects p WHERE p.organization_id = o.organization_id AND p.deleted_at IS NULL) AS projects_count "
            "FROM organizations o "
            "LEFT JOIN organization_members sm ON sm.organization_id = o.organization_id AND sm.org_role = 'super_organizer' AND sm.status = 'active' "
            "LEFT JOIN users su ON su.user_id = sm.user_id "
            + ("WHERE " + " AND ".join(where) + " " if where else "")
            + "ORDER BY (o.verification_status = 'pending') DESC, o.created_at DESC LIMIT 500;",
            params,
        )
        return cursor.fetchall()
    finally:
        cursor.close()
        conn.close()


@app.put("/api/admin/organizations/{organization_id}")
def admin_update_organization(organization_id: int, request: AdminOrganizationUpdate, user_id: int = Depends(get_current_user_id)):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        fields, params = [], []
        if request.company_name is not None:
            if not request.company_name.strip():
                raise HTTPException(status_code=400, detail="Company name cannot be empty")
            fields.append("company_name = %s"); params.append(request.company_name.strip())
        for name in ("website", "description"):
            value = getattr(request, name)
            if value is not None:
                fields.append(f"{name} = %s"); params.append(value.strip() or None)
        if request.verification_status is not None:
            if request.verification_status not in ORG_VERIFICATION:
                raise HTTPException(status_code=400, detail="Invalid verification status")
            fields.append("verification_status = %s"); params.append(request.verification_status)
            fields.append("verified_at = CASE WHEN %s = 'pending' THEN NULL ELSE CURRENT_TIMESTAMP END")
            params.append(request.verification_status)
        if request.verification_note is not None:
            fields.append("verification_note = %s"); params.append(request.verification_note.strip() or None)
        if not fields:
            raise HTTPException(status_code=400, detail="Nothing to update")
        params.append(organization_id)
        cursor.execute(
            f"UPDATE organizations SET {', '.join(fields)} WHERE organization_id = %s "
            "RETURNING organization_id, company_name, website, description, verification_status, verification_note, verified_at;",
            params,
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Organization not found")
        conn.commit()
        return row
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()


@app.delete("/api/admin/organizations/{organization_id}")
def admin_delete_organization(organization_id: int, user_id: int = Depends(get_current_user_id)):
    """Deletes the company with its projects. Member accounts stay; they simply have no company any more."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        require_admin(cursor, user_id)
        # registrations.project_id is ON DELETE RESTRICT, so applications go first (certificates cascade with them)
        cursor.execute(
            "DELETE FROM registrations WHERE project_id IN (SELECT project_id FROM projects WHERE organization_id = %s);",
            (organization_id,),
        )
        cursor.execute("DELETE FROM projects WHERE organization_id = %s;", (organization_id,))
        cursor.execute("DELETE FROM organizations WHERE organization_id = %s RETURNING organization_id;", (organization_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Organization not found")
        conn.commit()
        return {"deleted": organization_id}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=safe_error_detail(e))
    finally:
        cursor.close()
        conn.close()

# ==========================================
# GLOBAL SEARCH: projects + ideas + organizations
# ==========================================
SEARCH_TYPES = ("projects", "ideas", "organizations")


@app.get("/api/search")
def global_search(q: str = "", types: Optional[str] = None, limit: int = 8):
    """One search box for three kinds of data.

    Each table is searched with ILIKE (case-insensitive "contains") on several text columns.
    Results are ordered so that matches in the title/name come first. The value of q is always
    passed as a query parameter (%s), never pasted into the SQL text, so SQL injection is impossible.
    """
    text = (q or "").strip()
    if len(text) < 2:
        return {"query": text, "projects": [], "ideas": [], "organizations": [], "total": 0}
    wanted = [x for x in (types or ",".join(SEARCH_TYPES)).split(",") if x in SEARCH_TYPES]
    limit = max(1, min(limit, 30))
    like = f"%{text}%"
    result = {"query": text, "projects": [], "ideas": [], "organizations": []}

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        if "projects" in wanted:
            cursor.execute(
                """
                SELECT p.project_id, p.title, p.description, p.city, p.category, p.status, p.start_datetime,
                       COALESCE(o.company_name, u.full_name) AS organizer_name
                FROM projects p
                JOIN users u ON u.user_id = p.organizer_id
                LEFT JOIN organizations o ON o.organization_id = p.organization_id
                WHERE p.deleted_at IS NULL
                  AND (p.title ILIKE %s OR p.description ILIKE %s OR p.city ILIKE %s
                       OR p.category ILIKE %s OR o.company_name ILIKE %s)
                ORDER BY (p.title ILIKE %s) DESC, (p.status = 'open') DESC, p.start_datetime DESC
                LIMIT %s;
                """,
                (like, like, like, like, like, like, limit),
            )
            result["projects"] = cursor.fetchall()

        if "ideas" in wanted:
            cursor.execute(
                """
                SELECT i.idea_id, i.title, i.description, i.city, i.category, i.status, i.votes_count,
                       u.full_name AS author_name
                FROM project_ideas i
                JOIN users u ON u.user_id = i.author_id
                WHERE i.title ILIKE %s OR i.description ILIKE %s OR i.city ILIKE %s OR i.category ILIKE %s
                ORDER BY (i.title ILIKE %s) DESC, i.votes_count DESC
                LIMIT %s;
                """,
                (like, like, like, like, like, limit),
            )
            result["ideas"] = cursor.fetchall()

        if "organizations" in wanted:
            cursor.execute(
                """
                SELECT o.organization_id, o.company_name, o.description, o.website,
                       (SELECT m.user_id FROM organization_members m
                         WHERE m.organization_id = o.organization_id AND m.status = 'active'
                         ORDER BY (m.org_role = 'super_organizer') DESC LIMIT 1) AS organizer_id,
                       (SELECT COUNT(*) FROM projects p
                         WHERE p.organization_id = o.organization_id AND p.deleted_at IS NULL) AS projects_count
                FROM organizations o
                WHERE o.verification_status = 'approved'
                  AND (o.company_name ILIKE %s OR o.description ILIKE %s OR o.website ILIKE %s)
                ORDER BY (o.company_name ILIKE %s) DESC, o.company_name
                LIMIT %s;
                """,
                (like, like, like, like, limit),
            )
            result["organizations"] = cursor.fetchall()

        result["total"] = sum(len(result[k]) for k in SEARCH_TYPES)
        return result
    finally:
        cursor.close()
        conn.close()
