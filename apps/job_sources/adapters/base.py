"""Provider adapter contract.

Responsibilities of an adapter:
  * fetch raw records within the declared rate-limit/timeout envelope;
  * map provider formats onto NormalizedJob (converging to frozen vocabularies);
  * raise taxonomy errors instead of leaking provider quirks upward.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SourceType(str, Enum):
    """Mirrors the frozen v3 source_type values."""

    PUBLIC_API = "public_api"
    ATS = "ats"
    MANUAL = "manual"


class WorkplaceType(str, Enum):
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"
    UNKNOWN = "unknown"


class EmploymentType(str, Enum):
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    CONTRACT = "contract"
    INTERN = "intern"
    UNKNOWN = "unknown"


class Seniority(str, Enum):
    INTERN = "intern"
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
    UNKNOWN = "unknown"


class NormalizedJob(BaseModel):
    """Validated internal representation of one provider record (PR-1)."""

    model_config = ConfigDict(extra="ignore")

    external_id: str = Field(min_length=1, max_length=255)
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    location: str | None = Field(default=None, max_length=255)
    workplace_type: WorkplaceType = WorkplaceType.UNKNOWN
    employment_type: EmploymentType = EmploymentType.UNKNOWN
    seniority: Seniority = Seniority.UNKNOWN
    salary_min: int | None = Field(default=None, ge=0)
    salary_max: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    required_skills: list[str] = Field(default_factory=list)
    company_name: str | None = Field(default=None, max_length=255)
    company_url: str | None = Field(default=None, max_length=500)
    source_url: str | None = Field(default=None, max_length=500)
    published_at: datetime | None = None
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def _salary_range_consistent(self):
        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_max < self.salary_min
        ):
            raise ValueError("salary_max cannot be lower than salary_min.")
        return self


@dataclass(frozen=True)
class BoardReference:
    """Model-free board configuration handed to adapters."""

    board_identifier: str
    board_url: str | None = None
    configuration: dict = field(default_factory=dict)


@dataclass(frozen=True)
class RawItem:
    """One untrusted provider record plus its provenance hints."""

    external_id: str
    payload: dict
    source_url: str | None = None


@dataclass(frozen=True)
class FetchResult:
    items: list[RawItem]
    fetched_at: datetime
    provider_meta: dict = field(default_factory=dict)


@dataclass(frozen=True)
class RateLimitPolicy:
    requests_per_minute: int = 30
    max_concurrency: int = 1
    backoff_seconds: float = 5.0
    honor_retry_after: bool = True


class ProviderAdapter(ABC):
    """Contract every provider adapter must implement."""

    provider_key: ClassVar[str]
    display_name: ClassVar[str]
    source_type: ClassVar[SourceType]
    terms_url: ClassVar[str | None] = None
    permitted_use_notes: ClassVar[str | None] = None
    timeout_seconds: ClassVar[float] = 10.0
    max_response_bytes: ClassVar[int] = 2_000_000
    rate_limit_policy: ClassVar[RateLimitPolicy] = RateLimitPolicy()

    @abstractmethod
    def fetch_jobs(
        self, board: BoardReference | None, since: datetime | None = None
    ) -> FetchResult:
        """Fetch raw records within the declared operational envelope."""

    @abstractmethod
    def normalize(self, raw: RawItem) -> NormalizedJob:
        """Map one raw record onto the frozen normalized schema."""
