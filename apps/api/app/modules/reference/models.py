from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPk


class Province(Base):
    __tablename__ = "provinces"

    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    name_fa: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    name_en: Mapped[str] = mapped_column(String(80), nullable=False)


class City(UUIDPk, Base):
    __tablename__ = "cities"
    __table_args__ = (UniqueConstraint("province_code", "name_fa"),)

    province_code: Mapped[str] = mapped_column(
        String(8), ForeignKey("provinces.code", ondelete="RESTRICT"), nullable=False, index=True
    )
    name_fa: Mapped[str] = mapped_column(String(80), nullable=False)
    name_en: Mapped[str] = mapped_column(String(80), nullable=False)
    is_capital: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # Only codes verified at seed time; extend via migration after checking official sources.
    iata_code: Mapped[str | None] = mapped_column(String(3), unique=True)
    search_text: Mapped[str] = mapped_column(String(200), nullable=False, index=True)

    @property
    def ref(self) -> uuid.UUID:
        return self.id
