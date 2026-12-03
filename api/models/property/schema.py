from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class PropertyBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, examples=["Sunset Villa"])
    country: str = Field(..., min_length=1, max_length=50, examples=["Bangladesh"])
    city: str = Field(..., min_length=1, max_length=50, examples=["Dhaka"])

    lat: Annotated[
        Decimal,
        Field(ge=-90, le=90, max_digits=10, decimal_places=7, examples=["23.8103310"]),
    ]
    lon: Annotated[
        Decimal,
        Field(ge=-180, le=180, max_digits=10, decimal_places=7, examples=["90.4125180"]),
    ]

    rent: int = Field(..., ge=0, examples=[25000])
    currency: str = Field(default="BDT", min_length=1, max_length=10, examples=["BDT"])
    number_of_bedrooms: int = Field(..., ge=0, le=100, examples=[2])
    number_of_bathrooms: int = Field(..., ge=0, le=100, examples=[2])

    policy: dict[str, list[str]] = Field(
        default_factory=dict,
        examples=[{"house_rules": ["No smoking", "No pets"], "check_in": ["After 2 PM"]}],
    )
    amenity: list[str] = Field(
        default_factory=list,
        examples=[["WiFi", "Air Conditioning", "Parking"]],
    )
    description:str=Field( min_length=1, max_length=1000)


class PropertyCreate(PropertyBase):
    
    property_id: str



class PropertyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    country: str | None = Field(default=None, min_length=1, max_length=50)
    city: str | None = Field(default=None, min_length=1, max_length=50)
    lat: Annotated[
        Decimal | None,
        Field(default=None, ge=-90, le=90, max_digits=10, decimal_places=7),
    ]
    lon: Annotated[
        Decimal | None,
        Field(default=None, ge=-180, le=180, max_digits=10, decimal_places=7),
    ]
    rent: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=1, max_length=10)
    number_of_bedrooms: int | None = Field(default=None, ge=0, le=100)
    number_of_bathrooms: int | None = Field(default=None, ge=0, le=100)
    policy: dict[str, list[str]] | None = None
    amenity: list[str] | None = None
    description: str | None = Field(default=None, min_length=1, max_length=1000)


class PropertyResponse(PropertyBase):
    model_config = ConfigDict(from_attributes=True)

    property_id: str
    created_at: datetime
    updated_at: datetime
