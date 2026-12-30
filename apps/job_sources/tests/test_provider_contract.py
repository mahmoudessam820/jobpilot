from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from apps.job_sources.adapters import (
    BoardReference,
    FetchResult,
    NormalizedJob,
    ProviderAdapter,
    ProviderConfigError,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    RawItem,
    SourceType,
    WorkplaceType,
    get_adapter,
    register_adapter,
)


def test_normalized_job_minimal_valid():
    job = NormalizedJob(external_id="ext-1", title="Backend Engineer")
    assert job.workplace_type == WorkplaceType.UNKNOWN
    assert job.required_skills == []
    assert job.salary_min is None


def test_normalized_job_rejects_missing_required_fields():
    with pytest.raises(ValidationError):
        NormalizedJob(external_id="", title="")


def test_normalized_job_rejects_bad_currency_and_salary_order():
    with pytest.raises(ValidationError):
        NormalizedJob(external_id="e", title="t", currency="euro")
    with pytest.raises(ValidationError):
        NormalizedJob(external_id="e", title="t", salary_min=100, salary_max=50)


def test_normalized_job_ignores_unknown_provider_fields():
    job = NormalizedJob(external_id="e", title="t", mystery_field="dropped")
    assert not hasattr(job, "mystery_field")


def test_error_taxonomy_retryable_flags():
    assert ProviderRateLimitError.retryable is True
    assert ProviderTimeoutError.retryable is True
    assert ProviderConfigError.retryable is False
    assert issubclass(ProviderConfigError, ProviderError)


def test_registry_unknown_provider_raises():
    with pytest.raises(ProviderConfigError):
        get_adapter("no-such-provider")


def test_registry_register_and_get():
    class ContractDummyAdapter(ProviderAdapter):
        provider_key = "contract-dummy"
        display_name = "Contract Dummy"
        source_type = SourceType.PUBLIC_API

        def fetch_jobs(self, board=None, since=None):
            return FetchResult(items=[], fetched_at=datetime.now(UTC))

        def normalize(self, raw: RawItem) -> NormalizedJob:
            return NormalizedJob(external_id=raw.external_id, title="Dummy")

    register_adapter(ContractDummyAdapter)
    assert get_adapter("contract-dummy") is ContractDummyAdapter
    assert BoardReference(board_identifier="acme").configuration == {}


def test_operational_defaults():
    class DefaultsDummyAdapter(ProviderAdapter):
        provider_key = "defaults-dummy"
        display_name = "Defaults Dummy"
        source_type = SourceType.ATS

        def fetch_jobs(self, board=None, since=None):
            raise NotImplementedError

        def normalize(self, raw):
            raise NotImplementedError

    assert DefaultsDummyAdapter.timeout_seconds == 10.0
    assert DefaultsDummyAdapter.max_response_bytes == 2_000_000
    assert DefaultsDummyAdapter.rate_limit_policy.requests_per_minute == 30
    assert DefaultsDummyAdapter.rate_limit_policy.max_concurrency == 1
