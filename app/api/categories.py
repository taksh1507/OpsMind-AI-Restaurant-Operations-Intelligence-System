"""Category Management API Router

Handles CRUD operations for menu categories.
Uses get_current_user dependency to ensure tenant isolation.
"""

from fastapi import APIRouter, Depends, HTTPException, Response, status, Query
from app.api.pagination import paginate
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db
from app.api.deps import get_current_user, get_current_manager
from app.models import User, Category
from app.models.schemas import CategoryCreate, CategoryResponse, CategoryUpdate


router = APIRouter(prefix="/categories", tags=["categories"])


@router.post(
    "",
    response_model=CategoryResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_manager)],
)
async def create_category(
    request: CategoryCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Create a new menu category for the authenticated user's restaurant.
    
    The tenant_id is automatically extracted from the JWT token via get_current_user.
    This ensures the category belongs to the authenticated user's restaurant.
    
    Args:
        request: Category creation request
        current_user: Authenticated user with tenant context (injected)
        db: Database session (injected)
        
    Returns:
        Created category with all details
        
    Raises:
        HTTPException 401: If user is not authenticated
        HTTPException 500: If database error occurs
    """
    try:
        # Create new category scoped to user's tenant
        new_category = Category(
            tenant_id=current_user.tenant_id,  # Auto-scoped to user's restaurant
            name=request.name,
            description=request.description,
            is_active=request.is_active
        )
        
        db.add(new_category)
        await db.commit()
        await db.refresh(new_category)
        
        return new_category
    
    except Exception:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=safe_error_detail()
        )


@router.get("", response_model=list[CategoryResponse])
async def list_categories(
    include_inactive: bool = False,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    response: Response = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List all menu categories for the authenticated user's restaurant.

    Uses tenant_id from get_current_user to ensure data isolation.
    Restaurant A can only see their own categories, not Restaurant B's.

    By default only active categories are returned; the management UI passes
    include_inactive=True so the owner can see and re-activate archived ones.

    Args:
        include_inactive: When True, also return categories marked inactive
        current_user: Authenticated user with tenant context (injected)
        db: Database session (injected)

    Returns:
        List of categories belonging to the user's restaurant

    Raises:
        HTTPException 401: If user is not authenticated
    """
    try:
        # Query only categories for this user's tenant
        query = (
            select(Category)
            .where(Category.tenant_id == current_user.tenant_id)
            .order_by(Category.created_at, Category.id)
        )
        if not include_inactive:
            query = query.where(Category.is_active == True)

        return await paginate(db, query, response, limit, offset)
    
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=safe_error_detail()
        )


@router.get("/{category_id}", response_model=CategoryResponse)
async def get_category(
    category_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get a specific category by ID.
    
    Verifies the category belongs to the authenticated user's restaurant.
    Prevents cross-tenant access (Restaurant A cannot see Restaurant B's categories).
    
    Args:
        category_id: ID of the category to retrieve
        current_user: Authenticated user with tenant context (injected)
        db: Database session (injected)
        
    Returns:
        Category details
        
    Raises:
        HTTPException 401: If user is not authenticated
        HTTPException 403: If category belongs to different tenant
        HTTPException 404: If category not found
    """
    try:
        # Query category with both ID and tenant_id (security check)
        result = await db.execute(
            select(Category).where(
                (Category.id == category_id) &
                (Category.tenant_id == current_user.tenant_id)
            )
        )
        
        category = result.scalar_one_or_none()
        
        if category is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Category not found or access denied"
            )
        
        return category
    
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=safe_error_detail()
        )


@router.put(
    "/{category_id}",
    response_model=CategoryResponse,
    dependencies=[Depends(get_current_manager)],
)
async def update_category(
    category_id: int,
    request: CategoryUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Update a menu category.
    
    Only allows updating categories that belong to the authenticated user's restaurant.
    
    Args:
        category_id: ID of the category to update
        request: Updated category data
        current_user: Authenticated user with tenant context (injected)
        db: Database session (injected)
        
    Returns:
        Updated category
        
    Raises:
        HTTPException 401: If user is not authenticated
        HTTPException 403: If category belongs to different tenant
        HTTPException 404: If category not found
    """
    try:
        # Verify category belongs to user's tenant
        result = await db.execute(
            select(Category).where(
                (Category.id == category_id) &
                (Category.tenant_id == current_user.tenant_id)
            )
        )
        
        category = result.scalar_one_or_none()
        
        if category is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Category not found or access denied"
            )
        
        # Update allowed fields
        if request.name is not None:
            category.name = request.name
        if request.description is not None:
            category.description = request.description
        if request.is_active is not None:
            category.is_active = request.is_active
        
        await db.commit()
        await db.refresh(category)
        
        return category
    
    except HTTPException:
        raise
    except Exception:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=safe_error_detail()
        )


@router.delete(
    "/{category_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(get_current_manager)],
)
async def delete_category(
    category_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Delete a menu category.
    
    Only allows deleting categories that belong to the authenticated user's restaurant.
    Cascading delete removes all associated menu items.
    
    Args:
        category_id: ID of the category to delete
        current_user: Authenticated user with tenant context (injected)
        db: Database session (injected)
        
    Raises:
        HTTPException 401: If user is not authenticated
        HTTPException 403: If category belongs to different tenant
        HTTPException 404: If category not found
    """
    try:
        # Verify category belongs to user's tenant
        result = await db.execute(
            select(Category).where(
                (Category.id == category_id) &
                (Category.tenant_id == current_user.tenant_id)
            )
        )
        
        category = result.scalar_one_or_none()
        
        if category is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Category not found or access denied"
            )
        
        await db.delete(category)
        await db.commit()
    
    except HTTPException:
        raise
    except Exception:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=safe_error_detail()
        )

from app.core.errors import safe_error_detail
