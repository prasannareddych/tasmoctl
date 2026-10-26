from datetime import time
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class DeviceBase(BaseModel):
    name: str = Field(default="", description="Friendly name of the device")
    ip: str = Field(..., description="IP address or hostname of Tasmota device")
    port: int = Field(default=80, ge=1, le=65535, description="Port number (usually 80)")


class DeviceCreate(DeviceBase):
    pass


class DeviceUpdate(BaseModel):
    name: str | None = None
    ip: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)


class DeviceResponse(DeviceBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    schedule_count: int = 0
    live_state: str | None = None


class ScheduleBase(BaseModel):
    label: str = Field(default="", description="Descriptive label for schedule")
    start_time: str = Field(..., description="Start time in HH:MM format (24-hour)")
    end_time: str = Field(..., description="End time in HH:MM format (24-hour)")
    start_action: Literal["ON", "OFF", "NOTHING"] = Field(
        default="ON",
        description="Action to perform at start time (ON, OFF, or NOTHING)"
    )
    end_action: Literal["ON", "OFF", "NOTHING"] = Field(
        default="OFF",
        description="Action to perform at end time (ON, OFF, or NOTHING)"
    )
    target_state: str = Field(
        default="ON",
        description="Maintained for backwards-compatibility; defaults to start_action"
    )
    mode: Literal["set_and_forget", "strict_enforce"] = Field(
        default="set_and_forget",
        description="set_and_forget triggers at start/end and allows manual overrides; strict_enforce continuously enforces target state during window."
    )
    enabled: int = Field(default=1, ge=0, le=1, description="1 if active, 0 if disabled")

    @field_validator("start_time", "end_time")
    @classmethod
    def validate_time_format(cls, v: str) -> str:
        try:
            time.fromisoformat(v)
            return v
        except ValueError:
            raise ValueError("Time must be in valid HH:MM format (e.g. 09:30 or 22:00)")


class ScheduleCreate(ScheduleBase):
    pass


class ScheduleUpdate(BaseModel):
    label: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    start_action: Literal["ON", "OFF", "NOTHING"] | None = None
    end_action: Literal["ON", "OFF", "NOTHING"] | None = None
    target_state: str | None = None
    mode: Literal["set_and_forget", "strict_enforce"] | None = None
    enabled: int | None = Field(default=None, ge=0, le=1)

    @field_validator("start_time", "end_time")
    @classmethod
    def validate_optional_time(cls, v: str | None) -> str | None:
        if v is not None:
            try:
                time.fromisoformat(v)
            except ValueError:
                raise ValueError("Time must be in valid HH:MM format (e.g. 09:30 or 22:00)")
        return v


class ScheduleResponse(ScheduleBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    device_id: int
    device_name: str | None = None
    ip: str | None = None


class ToggleResponse(BaseModel):
    status: Literal["OK", "FAILED"]
    device_id: int
    ip: str
    state: str | None = None
    error: str | None = None


class EventLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    ts: str
    device_ip: str
    action: str
    result: str
    detail: str | None = None
