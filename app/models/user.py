"""User Model - Multi-Tenant User Account with Role-Based Access Control

Represents a user (restaurant owner/staff) in the OpsMind AI system.
Each user belongs to exactly one tenant and has a specific role with permissions.
"""

from enum import Enum
from sqlalchemy import String, ForeignKey, Boolean, Integer, Enum as SQLEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import BaseModel


class UserRole(str, Enum):
    """
    Role enumeration for Role-Based Access Control (RBAC).
    
    Roles define what operations a user can perform:
    - OWNER: Full access to all restaurant data and operations
    - MANAGER: Access to inventory, staff, and operational analytics
    - STAFF: Access to order taking, table management, basic operations
    - CHEF: Kitchen board only (prepare orders, mark ready, hand over)
    """
    OWNER = "owner"          # Full access
    MANAGER = "manager"      # Inventory, staff, operational data
    STAFF = "staff"          # Orders, tables, customer service
    CHEF = "chef"            # Kitchen: receives orders and marks them ready


class User(BaseModel):
    """
    Multi-tenant user account with Role-Based Access Control.
    
    Attributes:
        id: Unique auto-incremented identifier
        tenant_id: Foreign key to parent tenant (restaurant)
        email: User email (unique within tenant)
        hashed_password: Argon2id password hash (legacy bcrypt remains verifiable)
        role: UserRole enum - OWNER, MANAGER, or STAFF (Day 25 RBAC)
        is_active: Whether user account is active
        is_admin: Deprecated (kept for backward compatibility, use role instead)
        created_at: Timestamp when created
        updated_at: Timestamp of last update
    """
    
    __tablename__ = "users"
    
    id: Mapped[int] = mapped_column(primary_key=True)
    
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    
    role: Mapped[UserRole] = mapped_column(
        SQLEnum(UserRole),
        nullable=False,
        default=UserRole.STAFF,
        index=True  # Index for fast role-based queries
    )
    
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    token_version: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )

    # True while a staff/manager account still has the one-time temporary password
    # the owner set for them. They must change it before using the app; cleared on
    # first successful password change. Owners self-register, so this is never set
    # for them.
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )

    # Relationship to tenant
    tenant = relationship("Tenant", back_populates="users")

    # Relationship to refresh tokens
    refresh_tokens = relationship("RefreshToken", back_populates="user", cascade="all, delete-orphan")
    
    def __repr__(self) -> str:
        return f"<User(id={self.id}, email={self.email}, role={self.role}, tenant_id={self.tenant_id})>"
    
    
    
    
    def can_view_financials(self) -> bool:
        """Check if user can view financial data (profit, margins, costs)."""
        return self.role in (UserRole.OWNER, UserRole.MANAGER)
