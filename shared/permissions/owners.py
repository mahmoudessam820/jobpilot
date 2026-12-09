from rest_framework.permissions import BasePermission


class IsOwner(BasePermission):
    """Allow object access only to the owning user.

    Ownership resolves via `obj.user` or `obj.candidate_profile.user`.
    Wired into UUID-addressed candidate resources, profile singleton route needs no identifier and therefore no lookup.
    """

    def has_object_permission(self, request, view, obj):
        owner = getattr(obj, "user", None)
        if owner is None:
            owner = getattr(getattr(obj, "candidate_profile", None), "user", None)
        return owner is not None and owner == request.user
