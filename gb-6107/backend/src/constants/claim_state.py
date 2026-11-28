from enum import StrEnum


class ClaimListState(StrEnum):
    OPEN = "open"          # 还有未领板件，可继续翻屏
    FINISHED = "finished"  # 最后一屏已确认


class ClaimScreenState(StrEnum):
    PENDING = "pending"      # 已开屏未确认，中断恢复时原样返回
    CONFIRMED = "confirmed"  # 已确认，名单已推进过这一屏
