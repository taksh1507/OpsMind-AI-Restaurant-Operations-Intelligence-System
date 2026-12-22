"""Database Models Module

SQLAlchemy ORM models for multi-tenant architecture:
- base.py: Base model with common fields (created_at, updated_at)
- tenant.py: Tenant (Restaurant) model
- user.py: User account model
- menu.py: Category, MenuItem, Ingredient, and Recipe models
- sales.py: Sale and SaleItem models for transaction tracking
- review.py: Review model
- staff.py: Staff, Shift models
- recommendation.py: AI-generated recommendations tracking
- aicache.py: AI response caching to reduce API quota usage (Day 16)
- schemas.py: Pydantic request/response schemas
"""

from .base import Base, BaseModel
from .tenant import Tenant, SubscriptionStatus
from .tenant_settings import TenantSettings
from .user import User, UserRole
from .customer import Customer
from .menu import Category, MenuItem, Ingredient, Recipe
from .sales import Sale, SaleItem, PaymentMethod
from .review import Review
from .staff import Staff, Shift, StaffRole
from .recommendation import Recommendation, RecommendationCategory, RecommendationStatus
from .aicache import AICache
from .ai_usage import AIUsage
from .ai_usage_budget import AIUsageBudget
from .refresh_token import RefreshToken
from .training_job import TrainingJob
from .password_reset import PasswordResetToken
from .order_event import OrderEvent
from .schemas import (
    RegisterRequest,
    LoginRequest,
    TenantSchema,
    UserSchema,
    TokenResponse,
    RegisterResponse,
)
from .customer_schema import CustomerSchema

__all__ = [
    "PasswordResetToken",
    "OrderEvent",
    "TrainingJob",
    "ImportedOrder",
    "Base",
    "BaseModel",
    "Tenant",
    "SubscriptionStatus",
    "TenantSettings",
    "User",
    "UserRole",
    "Customer",
    "Category",
    "CustomerSchema",
    "MenuItem",
    "Ingredient",
    "Recipe",
    "Sale",
    "SaleItem",
    "PaymentMethod",
    "Review",
    "Staff",
    "Shift",
    "StaffRole",
    "Recommendation",
    "RecommendationCategory",
    "RecommendationStatus",
    "AICache",
    "AIUsage",
    "AIUsageBudget",
    "RefreshToken",
    "RegisterRequest",
    "LoginRequest",
    "TenantSchema",
    "UserSchema",
    "TokenResponse",
    "RegisterResponse",
]
from .imported_order import ImportedOrder
from .dining import (  # noqa: E402
    BlockedSlot, MenuItemDetail, MenuItemOption, OpeningHours, RestaurantProfile,
    RestaurantTable, SpecialDay,
)
from .commerce import (  # noqa: E402
    AppOrder, AppOrderEvent, AppOrderItem, AuditLog, CustomerAccount, CustomerCode,
    CustomerSession, Notification, Payment, PaymentEvent, PickupAttempt, PickupSession,
    PushToken, Refund, Reservation,
)
