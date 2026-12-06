from django.http import JsonResponse


def health(request):
    """Liveness endpoint.

    Confirms the API process is up. A database readiness check is
    intentionally not included here yet; it belongs to the observability
    work (Phase 10), and the main dev DB is unmigrated by design (Path 2).
    """
    return JsonResponse({"status": "ok", "service": "jobpilot-api"})
