import logging
import re

from django.db import IntegrityError, transaction

from apps.candidates.models import (
    CandidateCertification,
    CandidateEducation,
    CandidateExperience,
    CandidateProfile,
    CandidateSkill,
    JobPreference,
    Skill,
)

logger = logging.getLogger(__name__)

_WHITESPACE = re.compile(r"\s+")


# Fields on CandidateProfile that a draft is allowed to set. Anything not in
# this set (including `user`/`user_id`, the pk, and any FK) is dropped with a
# WARNING — draft data originates from extracted resume text, which is
# untrusted input and re-pointing `user` would be an IDOR.
def _allowed_profile_fields() -> frozenset[str]:
    return frozenset(
        f.name
        for f in CandidateProfile._meta.get_fields()
        if hasattr(f, "attname")  # concrete field, not a reverse relation
        and not f.is_relation
        and not f.primary_key
    )


def normalize_skill_name(name):
    return _WHITESPACE.sub(" ", name).strip()


@transaction.atomic
def create_onboarding_records(user):
    """Create the empty profile and preferences row for a newly registered user."""
    user_id = getattr(user, "pk", None)
    logger.info("Onboarding record creation started: user_id=%s", user_id)

    try:
        profile = CandidateProfile.objects.create(user=user)
    except IntegrityError:
        # Usually a race: registration flow triggered onboarding twice, or
        # backfill ran for a user that already has a profile. Caller should
        # treat as a "already onboarded" condition; we just log and re-raise.
        logger.warning("Onboarding profile already exists: user_id=%s", user_id, exc_info=True)
        raise
    except Exception:
        logger.exception("Failed to create candidate profile: user_id=%s", user_id)
        raise

    try:
        JobPreference.objects.create(candidate_profile=profile)
    except Exception:
        # Atomic block will roll back the profile creation above; log the
        # failure so the operator can see why the user has no onboarding data.
        logger.exception(
            "Failed to create job preferences: user_id=%s profile_id=%s",
            user_id,
            profile.pk,
        )
        raise

    logger.info(
        "Onboarding records created: user_id=%s profile_id=%s",
        user_id,
        profile.pk,
    )
    return profile


@transaction.atomic
def add_candidate_skill(candidate_profile, name, proficiency_level=None, years_of_experience=None):
    """Resolve (or create) the shared skill, then associate it with the profile."""
    profile_id = getattr(candidate_profile, "pk", None)
    clean = normalize_skill_name(name)
    logger.info(
        "Skill association requested: profile_id=%s skill_name=%r",
        profile_id,
        clean,
    )

    if not clean:
        logger.warning(
            "Skill association rejected: empty skill name for profile_id=%s",
            profile_id,
        )
        raise ValueError("Skill name must not be blank.")

    try:
        skill = Skill.objects.filter(name__iexact=clean).first()
    except Exception:
        logger.exception(
            "Failed to look up skill: profile_id=%s skill_name=%r",
            profile_id,
            clean,
        )
        raise

    if skill is None:
        try:
            skill = Skill.objects.create(name=clean)
            logger.info("Skill created: skill_id=%s skill_name=%r", skill.pk, clean)
        except IntegrityError:
            # Race: another request created the same skill between our lookup
            # and our insert. Re-fetch so this call still succeeds instead of
            # failing the whole transaction on a benign race.
            logger.info(
                "Skill creation race detected; re-fetching: skill_name=%r",
                clean,
            )
            try:
                skill = Skill.objects.get(name__iexact=clean)
            except Skill.DoesNotExist:
                logger.error(
                    "Skill %r disappeared after IntegrityError on create",
                    clean,
                )
                raise
            except Exception:
                logger.exception("Failed to re-fetch skill after race: skill_name=%r", clean)
                raise

    try:
        association = CandidateSkill.objects.create(
            candidate_profile=candidate_profile,
            skill=skill,
            proficiency_level=proficiency_level,
            years_of_experience=years_of_experience,
        )
    except IntegrityError:
        # Candidate already has this skill; caller should turn this into a
        # 400 in the view layer. Log the ids so the offending row is visible.
        logger.warning(
            "Skill already associated with candidate: profile_id=%s skill_id=%s",
            profile_id,
            skill.pk,
            exc_info=True,
        )
        raise
    except Exception:
        logger.exception(
            "Failed to create skill association: profile_id=%s skill_id=%s",
            profile_id,
            skill.pk,
        )
        raise

    logger.info(
        "Skill associated: candidate_skill_id=%s profile_id=%s skill_id=%s",
        association.pk,
        profile_id,
        skill.pk,
    )
    return association


def _replace_collection(profile, draft, key, model, related_name):
    """Replace one candidate-owned collection from a draft, atomically.

    - Absent key: collection left untouched.
    - Present key: existing rows for ``related_name`` are deleted, then items
    from the draft are created in order. Any failure raises and the caller's
    ``@transaction.atomic`` rolls back both the delete and the partial
    inserts.
    """
    if key not in draft:
        return

    items = draft[key]
    if not isinstance(items, list):
        logger.warning(
            "Draft key %r is not a list; rejecting: profile_id=%s type=%s",
            key,
            profile.pk,
            type(items).__name__,
        )
        raise ValueError(f"Draft key {key!r} must be a list.")

    existing = getattr(profile, related_name)
    deleted_count, _ = existing.all().delete()
    logger.info(
        "Replacing %s collection: profile_id=%s deleted=%d incoming=%d",
        key,
        profile.pk,
        deleted_count,
        len(items),
    )

    created = 0
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            logger.warning(
                "Skipping non-mapping %s item %d: profile_id=%s type=%s",
                key,
                idx,
                profile.pk,
                type(item).__name__,
            )
            continue

        try:
            model.objects.create(candidate_profile=profile, **item)
            created += 1
        except TypeError as exc:
            # Most likely an unknown key in the draft. Log the key names (not
            # values — the values may be PII) so the bad draft is diagnosable.
            logger.warning(
                "Invalid %s item %d: profile_id=%s error=%s keys=%s",
                key,
                idx,
                profile.pk,
                exc,
                sorted(item.keys()),
            )
            raise
        except IntegrityError:
            logger.warning(
                "Constraint violation creating %s item %d: profile_id=%s keys=%s",
                key,
                idx,
                profile.pk,
                sorted(item.keys()),
                exc_info=True,
            )
            raise
        except Exception:
            logger.exception(
                "Unexpected error creating %s item %d: profile_id=%s",
                key,
                idx,
                profile.pk,
            )
            raise

    logger.info(
        "Replaced %s collection: profile_id=%s created=%d/%d",
        key,
        profile.pk,
        created,
        len(items),
    )


@transaction.atomic
def apply_approved_data(profile, draft):
    """Apply candidate-approved draft data to candidate-owned models.

    Collection keys present in the draft replace that collection; absent
    keys leave existing rows untouched.
    """
    profile_id = getattr(profile, "pk", None)
    logger.info("Applying approved draft: profile_id=%s", profile_id)

    # profile fields
    profile_data = draft.get("profile")
    if profile_data:
        if not isinstance(profile_data, dict):
            logger.warning(
                "Draft 'profile' is not a mapping: profile_id=%s type=%s",
                profile_id,
                type(profile_data).__name__,
            )
            raise ValueError("Draft 'profile' must be a mapping.")

        allowed = _allowed_profile_fields()
        applied, rejected = [], []

        for field, value in profile_data.items():
            if field in allowed:
                setattr(profile, field, value)
                applied.append(field)
            else:
                rejected.append(field)

        if rejected:
            # Unknown / protected field names — most likely a draft shape
            # mismatch or a malicious payload trying to set `user_id`.
            logger.warning(
                "Ignored disallowed profile fields: profile_id=%s fields=%s",
                profile_id,
                rejected,
            )

        if applied:
            try:
                profile.save()
            except IntegrityError:
                logger.warning(
                    "Profile save conflict: profile_id=%s fields=%s",
                    profile_id,
                    applied,
                    exc_info=True,
                )
                raise
            except Exception:
                logger.exception(
                    "Failed to save profile fields: profile_id=%s fields=%s",
                    profile_id,
                    applied,
                )
                raise
            logger.info(
                "Applied profile fields: profile_id=%s fields=%s",
                profile_id,
                applied,
            )

    # skills (uses add_candidate_skill, which logs its own failures)
    if "skills" in draft:
        items = draft["skills"]
        if not isinstance(items, list):
            logger.warning(
                "Draft 'skills' is not a list: profile_id=%s type=%s",
                profile_id,
                type(items).__name__,
            )
            raise ValueError("Draft 'skills' must be a list.")

        deleted_count, _ = profile.skills.all().delete()
        logger.info(
            "Replacing skills collection: profile_id=%s deleted=%d incoming=%d",
            profile_id,
            deleted_count,
            len(items),
        )

        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                logger.warning(
                    "Skipping non-mapping skills item %d: profile_id=%s type=%s",
                    idx,
                    profile_id,
                    type(item).__name__,
                )
                continue
            if "name" not in item:
                logger.warning(
                    "Skills item %d missing 'name': profile_id=%s keys=%s",
                    idx,
                    profile_id,
                    sorted(item.keys()),
                )
                raise ValueError(f"Skills item {idx} must include 'name'.")
            add_candidate_skill(
                profile,
                item["name"],
                item.get("proficiency_level"),
                item.get("years_of_experience"),
            )

    # experience / education / certifications
    _replace_collection(profile, draft, "experience", CandidateExperience, "experiences")
    _replace_collection(profile, draft, "education", CandidateEducation, "educations")
    _replace_collection(profile, draft, "certifications", CandidateCertification, "certifications")

    logger.info("Approved draft applied: profile_id=%s", profile_id)
    return profile
