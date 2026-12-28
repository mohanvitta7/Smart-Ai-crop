from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

SOIL_TYPES = (
    "Black Soil",
    "Red Soil",
    "Sandy Soil",
    "Sandy Loam",
    "Clay Soil",
    "Alluvial Soil",
    "Laterite Soil",
    "Mixed Soil",
    "Other / Don't Know",
)

WATER_SOURCES = (
    "Borewell",
    "Open Well",
    "Canal Irrigation",
    "River / Lift Irrigation",
    "Farm Pond / Tank",
    "Rainwater Only",
    "Other",
)

GROWING_SEASONS = (
    "Kharif (June – October)",
    "Rabi (November – February)",
    "Summer (March – May)",
)


class SoilInput(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    N: float = Field(..., ge=0, le=300, description="Nitrogen (dataset scale)")
    P: float = Field(..., ge=0, le=300, description="Phosphorus (dataset scale)")
    K: float = Field(..., ge=0, le=400, description="Potassium (dataset scale)")
    ph: float = Field(..., ge=0, le=14, description="Soil pH")
    soil_source: Literal["manual_entry", "lab_measured", "external_record"] = "manual_entry"


class WeatherSourceInfo(BaseModel):
    mode: Literal["manual", "automatic"] = "manual"
    provider: Optional[str] = None
    source_label: Optional[str] = None
    retrieved_at: Optional[str] = None
    observed_at: Optional[str] = None
    data_kind: Optional[str] = None


class RecommendRequest(SoilInput):
    temperature: float = Field(..., ge=-10, le=60, description="°C")
    humidity: float = Field(..., ge=0, le=100, description="%")
    rainfall: float = Field(..., ge=0, le=3000, description="mm")
    state: Optional[str] = Field(None, max_length=80)
    district: Optional[str] = Field(None, max_length=80)
    subdistrict: Optional[str] = Field(None, max_length=100)
    village: Optional[str] = Field(None, max_length=80)
    soil_type: Optional[str] = Field(None, max_length=60)
    water_sources: list[str] = Field(default_factory=list)
    water_availability: Optional[str] = Field(None, max_length=60)
    irrigation_frequency: Optional[str] = Field(None, max_length=60)
    seasonal_water_shortage: bool = False
    growing_season: Optional[str] = Field(None, max_length=60)
    weather_source: WeatherSourceInfo = WeatherSourceInfo()
    is_sample_data: bool = False

    @field_validator("soil_type")
    @classmethod
    def validate_soil_type(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in SOIL_TYPES:
            raise ValueError(f"Unsupported soil_type '{value}'. Allowed: {', '.join(SOIL_TYPES)}")
        return value

    @field_validator("water_sources")
    @classmethod
    def validate_water_sources(cls, values: list[str]) -> list[str]:
        deduped: list[str] = []
        for item in values:
            if item not in WATER_SOURCES:
                raise ValueError(f"Unsupported water source '{item}'. Allowed: {', '.join(WATER_SOURCES)}")
            if item not in deduped:
                deduped.append(item)
        return deduped

    @field_validator("growing_season")
    @classmethod
    def validate_growing_season(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in GROWING_SEASONS:
            raise ValueError(f"Unsupported growing_season '{value}'. Allowed: {', '.join(GROWING_SEASONS)}")
        return value
