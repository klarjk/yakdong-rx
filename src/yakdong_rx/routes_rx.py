"""처방전 API 라우터. 선언만 한다 — 001-N7이 이어받아 라우트를 더한다."""
from __future__ import annotations

from fastapi import APIRouter

# 접두·태그 줄은 001-N18이 쓰고 이후 아무도 고치지 않는다(ADR-002 2-2).
router = APIRouter(prefix="/api/prescription", tags=["prescription"])
