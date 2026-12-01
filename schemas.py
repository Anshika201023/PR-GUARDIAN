
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: int
    email: EmailStr


class ReviewHistoryItem(BaseModel):
    id: int
    summary: str
    quality_score: int
    findings_count: int
    created_at: datetime


class ReviewHistoryDetail(BaseModel):
    id: int
    code: str
    review: dict
    created_at: datetime
