"""Arbeitnow Job Board API integration helpers."""

from datetime import datetime, timezone
import html
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.utils.html import strip_tags

from .models import JobNotification

ARBEITNOW_API_URL = "https://www.arbeitnow.com/api/job-board-api"


class ArbeitnowAPIError(Exception):
    """Raised when fetching or parsing data from the Arbeitnow API fails."""


def _clean_html_description(raw_html):
    """Convert Arbeitnow HTML job description into readable plain text."""
    if not raw_html:
        return ""
    text = re.sub(r"(?i)<br\s*/?>", "\n", str(raw_html))
    text = re.sub(r"(?i)</(p|div|h[1-6]|tr)>", "\n\n", text)
    text = re.sub(r"(?i)<li[^>]*>", "\n• ", text)
    text = strip_tags(text)
    text = html.unescape(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _map_employment_type(job_types):
    """Map Arbeitnow job_types list to JobNotification.EMPLOYMENT_TYPES."""
    joined = " ".join(str(t).lower() for t in (job_types or []))
    if "intern" in joined or "working student" in joined or "werkstudent" in joined:
        return "Internship"
    if "part" in joined or "teilzeit" in joined:
        return "Part-Time"
    return "Full-Time"


def _format_created_at(created_at):
    """Convert Arbeitnow unix timestamp or string into a readable date string."""
    if created_at is None or created_at == "":
        return ""
    if isinstance(created_at, (int, float)) or str(created_at).isdigit():
        dt = datetime.fromtimestamp(int(created_at), tz=timezone.utc)
        return dt.strftime("%Y-%m-%d")
    return str(created_at)


def normalize_arbeitnow_job(raw):
    """Normalize a single Arbeitnow API job object into app-friendly fields."""
    slug = str(raw.get("slug") or "").strip()
    title = str(raw.get("title") or "Untitled Role").strip()
    company_name = str(raw.get("company_name") or "Unknown Company").strip()
    tags = [str(tag).strip() for tag in (raw.get("tags") or []) if str(tag).strip()]
    job_types = [str(jt).strip() for jt in (raw.get("job_types") or raw.get("jobTypes") or []) if str(jt).strip()]
    remote = bool(raw.get("remote", False))
    raw_location = str(raw.get("location") or "").strip()
    if remote and raw_location and "remote" not in raw_location.lower():
        location_display = f"{raw_location} (Remote)"
    elif raw_location:
        location_display = raw_location
    else:
        location_display = "Remote" if remote else "Not specified"

    description_text = _clean_html_description(raw.get("description", ""))
    skills_text = ", ".join(tags)[:300] if tags else "See job description"
    job_role = (tags[0] if tags else title)[:150]
    apply_link = str(raw.get("url") or "").strip()[:500]
    employment_type = _map_employment_type(job_types)
    created_display = _format_created_at(raw.get("created_at"))

    return {
        "slug": slug,
        "title": title,
        "company_name": company_name,
        "description": description_text,
        "remote": remote,
        "url": apply_link,
        "tags": tags,
        "job_types": job_types,
        "location": location_display,
        "created_at": created_display,
        "visa_sponsorship": bool(raw.get("visa_sponsorship", False)),
        # Mapped JobNotification model attributes
        "job_title": title[:200],
        "job_role": job_role,
        "required_skills": skills_text,
        "job_location": location_display[:150],
        "employment_type": employment_type,
        "experience_required": "See description",
        "salary_package": "Competitive / Not disclosed",
        "apply_link": apply_link,
    }


def fetch_arbeitnow_jobs(page=1, timeout=10):
    """Fetch a page of job postings from the public Arbeitnow Job Board API."""
    try:
        page_num = max(1, int(page))
    except (TypeError, ValueError):
        page_num = 1

    url = f"{ARBEITNOW_API_URL}?page={page_num}"
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "JobifyDjangoApp/1.0 (+https://www.arbeitnow.com/)",
        },
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise ArbeitnowAPIError(f"Arbeitnow API returned HTTP {exc.code}.") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise ArbeitnowAPIError(f"Unable to reach Arbeitnow API: {exc}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ArbeitnowAPIError("Arbeitnow API returned invalid JSON.") from exc

    raw_jobs = payload.get("data")
    if not isinstance(raw_jobs, list):
        raise ArbeitnowAPIError("Unexpected response format from Arbeitnow API.")

    jobs = [normalize_arbeitnow_job(item) for item in raw_jobs if isinstance(item, dict) and item.get("slug")]
    links = payload.get("links") or {}
    meta = payload.get("meta") or {}

    return {
        "jobs": jobs,
        "current_page": meta.get("current_page") or page_num,
        "has_next": bool(links.get("next")),
        "has_prev": bool(links.get("prev")) or page_num > 1,
        "per_page": meta.get("per_page") or len(jobs),
    }


def filter_arbeitnow_jobs(jobs, search="", location="", remote_only=False):
    """Filter normalized Arbeitnow jobs by search text, location, and remote flag."""
    search_q = (search or "").strip().lower()
    location_q = (location or "").strip().lower()

    filtered = []
    for job in jobs:
        if remote_only and not job.get("remote"):
            continue
        if location_q and location_q not in job.get("location", "").lower():
            continue
        if search_q:
            haystack = " ".join([
                job.get("title", ""),
                job.get("company_name", ""),
                job.get("required_skills", ""),
                job.get("description", ""),
            ]).lower()
            if search_q not in haystack:
                continue
        filtered.append(job)
    return filtered


def get_or_create_job_from_arbeitnow(normalized_job):
    """Persist a normalized Arbeitnow job as a JobNotification if not already imported."""
    slug = normalized_job.get("slug")
    if not slug:
        raise ValueError("Arbeitnow job is missing a slug.")

    return JobNotification.objects.get_or_create(
        external_slug=slug,
        defaults={
            "job_title": normalized_job["job_title"],
            "company_name": normalized_job["company_name"][:200],
            "job_description": normalized_job["description"] or normalized_job["job_title"],
            "job_role": normalized_job["job_role"],
            "required_skills": normalized_job["required_skills"],
            "experience_required": normalized_job["experience_required"],
            "job_location": normalized_job["job_location"],
            "employment_type": normalized_job["employment_type"],
            "salary_package": normalized_job["salary_package"],
            "number_of_openings": 1,
            "application_deadline": None,
            "apply_link": normalized_job["apply_link"],
            "job_status": "Active",
            "source": "arbeitnow",
            "remote": bool(normalized_job.get("remote", False)),
        },
    )


def import_arbeitnow_jobs(page=1, limit=25, search="", location="", remote_only=False):
    """Fetch jobs from Arbeitnow and save new entries into JobNotification."""
    result = fetch_arbeitnow_jobs(page=page)
    matched = filter_arbeitnow_jobs(
        result["jobs"],
        search=search,
        location=location,
        remote_only=remote_only,
    )

    try:
        max_items = max(1, min(100, int(limit)))
    except (TypeError, ValueError):
        max_items = 25

    created_count = 0
    skipped_count = 0
    for item in matched[:max_items]:
        _, created = get_or_create_job_from_arbeitnow(item)
        if created:
            created_count += 1
        else:
            skipped_count += 1

    return {
        "created": created_count,
        "skipped": skipped_count,
        "fetched": len(result["jobs"]),
        "total_matched": len(matched),
        "has_next": result["has_next"],
        "current_page": result["current_page"],
    }
