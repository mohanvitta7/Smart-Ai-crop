from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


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
    weather_source: WeatherSourceInfo = WeatherSourceInfo()
    is_sample_data: bool = False
