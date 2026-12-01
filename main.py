
import logging

from fastapi import (
    FastAPI,
    HTTPException,
    Depends,
    Query,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import desc
from github_auth import router as github_router

from database import Base, engine, get_db
from models import User, Review
from schemas import RegisterRequest, LoginRequest
from auth import (
    hash_password,
    verify_password,
    create_access_token,
    get_current_user,
)
from reviewer import review_code


logging.basicConfig(level=logging.INFO)

# Importing User and Review above ensures both models are registered.
# This creates any missing tables without deleting existing user data.
Base.metadata.create_all(bind=engine)


app = FastAPI(
    title="PR Guardian",
    description="AI-powered code review platform",
    version="1.3.0"
)
app.include_router(github_router)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ReviewRequest(BaseModel):
    code: str = Field(min_length=1, max_length=30000)


@app.get("/")
def home():
    return {"message": "Welcome to PR Guardian!"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/auth/register")
def register(
    request: RegisterRequest,
    db: Session = Depends(get_db)
):
    email = str(request.email).strip().lower()

    existing_user = db.query(User).filter(
        User.email == email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists."
        )

    user = User(
        email=email,
        password_hash=hash_password(request.password)
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return {
        "success": True,
        "message": "Account created successfully.",
        "user": {
            "id": user.id,
            "email": user.email
        }
    }


@app.post("/auth/login")
def login(
    request: LoginRequest,
    db: Session = Depends(get_db)
):
    email = str(request.email).strip().lower()

    user = db.query(User).filter(
        User.email == email
    ).first()

    if (
        user is None
        or not verify_password(
            request.password,
            user.password_hash
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password."
        )

    token = create_access_token(user.id)

    return {
        "success": True,
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email
        }
    }


@app.post("/auth/token")
def login_for_swagger(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    email = form_data.username.strip().lower()

    user = db.query(User).filter(
        User.email == email
    ).first()

    if (
        user is None
        or not verify_password(
            form_data.password,
            user.password_hash
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"}
        )

    token = create_access_token(user.id)

    return {
        "access_token": token,
        "token_type": "bearer"
    }


@app.get("/auth/me")
def current_account(
    current_user: User = Depends(get_current_user)
):
    return {
        "id": current_user.id,
        "email": current_user.email
    }


@app.post("/review")
def review(
    request: ReviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    try:
        result = review_code(request.code)

        saved_review = Review(
            user_id=current_user.id,
            code=request.code,
            review_data=result
        )

        db.add(saved_review)
        db.commit()
        db.refresh(saved_review)

        return {
            "success": True,
            "review_id": saved_review.id,
            "review": result,
            "created_at": saved_review.created_at
        }

    except Exception:
        db.rollback()
        logging.exception("PR Guardian review failed")

        raise HTTPException(
            status_code=500,
            detail="Review failed. Check the backend terminal for details."
        )


@app.get("/reviews/history")
def review_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0)
):
    reviews = (
        db.query(Review)
        .filter(Review.user_id == current_user.id)
        .order_by(desc(Review.created_at), desc(Review.id))
        .offset(offset)
        .limit(limit)
        .all()
    )

    total = db.query(Review).filter(
        Review.user_id == current_user.id
    ).count()

    history = []

    for item in reviews:
        data = item.review_data or {}

        history.append({
            "id": item.id,
            "summary": data.get("summary", "Code review completed"),
            "quality_score": data.get("quality_score", 0),
            "findings_count": data.get("findings_count", 0),
            "created_at": item.created_at
        })

    return {
        "success": True,
        "total": total,
        "limit": limit,
        "offset": offset,
        "reviews": history
    }


@app.get("/reviews/{review_id}")
def get_review(
    review_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    saved_review = (
        db.query(Review)
        .filter(
            Review.id == review_id,
            Review.user_id == current_user.id
        )
        .first()
    )

    if saved_review is None:
        raise HTTPException(
            status_code=404,
            detail="Review not found."
        )

    return {
        "success": True,
        "id": saved_review.id,
        "code": saved_review.code,
        "review": saved_review.review_data,
        "created_at": saved_review.created_at
    }
