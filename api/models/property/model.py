from datetime import datetime
from decimal import Decimal
from sqlalchemy import JSON, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from api.models.base import Base


class Property(Base):
    __tablename__ = "rental_property"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    
    latitude: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    
    policy: Mapped[dict[str, list[str]]] = mapped_column(JSON, default=dict)
    amenity: Mapped[list[str]] = mapped_column(JSON, default=list)

    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:
        return f"<Property(id={self.id}, name={self.name!r}, city={self.city!r})>"
