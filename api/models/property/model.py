from datetime import datetime
from decimal import Decimal
from sqlalchemy import JSON, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from api.models.base import Base


class Property(Base):
    __tablename__ = "rental_property"

    property_id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    
    description:Mapped[str]=mapped_column(String(1000),nullable=False)
    
    lat: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    lon: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)

    rent: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="BDT")
    number_of_bedrooms: Mapped[int] = mapped_column(Integer, nullable=False)
    number_of_bathrooms: Mapped[int] = mapped_column(Integer, nullable=False)
    
    policy: Mapped[dict[str, list[str]]] = mapped_column(JSON, default=dict)
    amenity: Mapped[list[str]] = mapped_column(JSON, default=list)

    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

