"""처방 서식 API 라우터. 선언만 한다 — 001-N10이 이어받는다."""
from __future__ import annotations

from fastapi import APIRouter

# 접두·태그 줄은 001-N18이 쓰고 이후 아무도 고치지 않는다(ADR-002 2-2).
router = APIRouter(prefix="/api/formula", tags=["formula"])
