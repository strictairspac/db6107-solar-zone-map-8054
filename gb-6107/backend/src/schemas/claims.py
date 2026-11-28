import re

from pydantic import BaseModel, Field, field_validator

from src.domain.claim import MAX_SCREEN_SIZE
from src.utils.serial import canonical_json


class WarrantyInput(BaseModel):
    batch_code: str = Field(min_length=1, max_length=48)
    title: str = Field(min_length=2, max_length=120)
    records: list[dict] = Field(min_length=1, max_length=4096)

    @field_validator("batch_code")
    @classmethod
    def check_code(cls, value):
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", value):
            raise ValueError("质保批编号须为 1 至 48 位字母、数字、下划线或连字符")
        return value

    @field_validator("title")
    @classmethod
    def check_title(cls, value):
        if len(value.strip()) < 2:
            raise ValueError("请输入至少两个字符的批次名称")
        return value.strip()

    @field_validator("records")
    @classmethod
    def check_records(cls, records):
        seen = set()
        for row in records:
            if not {"serial", "power_cw"}.issubset(row):
                raise ValueError("每条记录需要 serial 和 power_cw")
            serial, power = row["serial"], row["power_cw"]
            if not isinstance(serial, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", serial):
                raise ValueError("板件编号须为 1 至 32 位字母、数字、下划线或连字符")
            if serial in seen:
                raise ValueError(f"批内板件重复：{serial}")
            if power is not None and (type(power) is not int or not 0 <= power <= 500000):
                raise ValueError("功率需为空（缺测）或 0 至 500000 之间的整数厘瓦")
            seen.add(serial)
        return records


class WarrantyEntry(WarrantyInput):
    id: int
    created_by: str


class ClaimListInput(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    target_cw: int = Field(strict=True, ge=0, le=500000)
    screen_size: int = Field(strict=True, ge=1, le=MAX_SCREEN_SIZE)

    @field_validator("title")
    @classmethod
    def check_title(cls, value):
        if len(value.strip()) < 2:
            raise ValueError("请输入至少两个字符的名单名称")
        return value.strip()


class ClaimScreenEntry(BaseModel):
    id: int
    list_id: int
    screen_no: int
    status: str
    payload: dict
    opened_by: str
    confirmed_by: str | None
    created_at: int
    confirmed_at: int | None


class ClaimListEntry(BaseModel):
    id: int
    code: str
    title: str
    target_cw: int
    screen_size: int
    snapshot: dict
    consumed_serials: list[str]
    status: str
    created_by: str
    created_at: int
    current_screen: ClaimScreenEntry | None = None


class ClaimConfirm(BaseModel):
    # 允许窗口带回它看到的待确认屏编号，服务端仍以库内状态为准做幂等。
    expected_screen_no: int | None = None
