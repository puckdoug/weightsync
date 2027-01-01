from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class WeightMeasurement:
    timestamp: datetime
    weight_kg: float
    height_m: float | None = None
    bmi: float | None = None
    fat_ratio: float | None = None
    fat_mass_kg: float | None = None
    fat_free_mass_kg: float | None = None
    muscle_mass_kg: float | None = None
    bone_mass_kg: float | None = None
    hydration_kg: float | None = None
    percent_hydration: float | None = None


@dataclass(frozen=True)
class SyncResult:
    destination: str
    ok: bool
    message: str
    uploaded: int = 0
