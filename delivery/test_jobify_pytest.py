import io
import json
import pytest
from django.urls import reverse

from delivery.models import AppliedJob, Customer, JobNotification, SavedJob


class _FakeHTTPResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False


@pytest.fixture
def jobseeker(db):
    return Customer.objects.create(
        username="john_doe",
        password="password123",
        email="john@example.com",
        mobile="9876543210",
        address="Bangalore",
    )


@pytest.fixture
def admin_user(db):
    return Customer.objects.create(
        username="athira",
        password="adminpassword",
        email="athira@example.com",
        mobile="9876543211",
        address="Kochi",
    )


@pytest.fixture
def sample_job(db):
    return JobNotification.objects.create(
        job_title="Backend Python Developer",
        company_name="CloudCraft",
        job_description="Build Django web applications and REST APIs.",
        job_role="Software Engineer",
        required_skills="Python, Django, SQL",
        experience_required="1-3 years",
        job_location="Bangalore",
        employment_type="Full-Time",
        salary_package="8 LPA",
        number_of_openings=2,
        apply_link="https://example.com/apply",
        job_status="Active",
    )


@pytest.mark.django_db
@pytest.mark.parametrize("url_name", ["index", "open_signup", "open_signin"])
def test_public_pages_render_ok(client, url_name):
    response = client.get(reverse(url_name))
    assert response.status_code == 200


def test_google_site_verification_file(client):
    response = client.get("/googledc87081f309c16cf.html")
    assert response.status_code == 200
    assert response.content.decode("utf-8") == "google-site-verification: googledc87081f309c16cf.html"


@pytest.mark.django_db
def test_signup_creates_customer_and_blocks_duplicates(client):
    resp = client.post(
        reverse("signup"),
        {
            "username": "new_user",
            "password": "secret",
            "email": "new@example.com",
            "mobile": "9123456789",
            "address": "Chennai",
        },
    )
    assert resp.status_code == 200
    assert Customer.objects.filter(username="new_user").exists()

    dup_resp = client.post(
        reverse("signup"),
        {
            "username": "new_user",
            "password": "secret",
            "email": "new@example.com",
            "mobile": "9123456789",
            "address": "Chennai",
        },
    )
    assert dup_resp.status_code == 200
    assert b"Duplicate username!" in dup_resp.content


@pytest.mark.django_db
def test_signin_redirects_by_role_and_signout_clears_session(client, jobseeker, admin_user):
    js_resp = client.post(
        reverse("signin"),
        {"username": jobseeker.username, "password": jobseeker.password},
    )
    assert js_resp.status_code == 302
    assert js_resp.url == reverse("jobseeker_home", kwargs={"username": jobseeker.username})
    assert client.session["username"] == jobseeker.username

    out_resp = client.get(reverse("signout"))
    assert out_resp.status_code == 302
    assert out_resp.url == reverse("open_signin")
    assert "username" not in client.session

    admin_resp = client.post(
        reverse("signin"),
        {"username": admin_user.username, "password": admin_user.password},
    )
    assert admin_resp.status_code == 302
    assert admin_resp.url == reverse("admin_home")


@pytest.mark.django_db
def test_signin_rejects_invalid_credentials(client, jobseeker):
    resp = client.post(
        reverse("signin"),
        {"username": jobseeker.username, "password": "wrong_password"},
    )
    assert resp.status_code == 200
    assert b"Please signup before signin" in resp.content


@pytest.mark.django_db
def test_admin_job_crud_flow(client, admin_user):
    add_resp = client.post(
        reverse("open_add_job"),
        {
            "job_title": "Data Analyst",
            "company_name": "DataWorks",
            "job_role": "Analyst",
            "employment_type": "Full-Time",
            "experience_required": "0-2 years",
            "required_skills": "SQL, Python, Excel",
            "job_location": "Hyderabad",
            "salary_package": "5 LPA",
            "number_of_openings": "3",
            "application_deadline": "2026-12-31",
            "job_status": "Active",
            "apply_link": "https://dataworks.example.com/apply",
            "job_description": "Analyze business metrics.",
        },
    )
    assert add_resp.status_code == 302
    assert add_resp.url == reverse("show_job")

    created_job = JobNotification.objects.get(job_title="Data Analyst")
    assert created_job.number_of_openings == 3

    update_resp = client.post(
        reverse("update_job", kwargs={"id": created_job.id}),
        {
            "job_title": "Senior Data Analyst",
            "company_name": "DataWorks",
            "job_role": "Analyst",
            "employment_type": "Full-Time",
            "experience_required": "2+ years",
            "job_location": "Remote",
            "salary_package": "9 LPA",
            "number_of_openings": "2",
            "application_deadline": "2026-12-31",
            "job_status": "Closed",
            "required_skills": "SQL, Python",
            "apply_link": "https://dataworks.example.com/apply",
            "company_logo": "https://example.com/logo.png",
            "job_description": "Lead analytics.",
        },
    )
    assert update_resp.status_code == 302
    created_job.refresh_from_db()
    assert created_job.job_title == "Senior Data Analyst"
    assert created_job.job_status == "Closed"

    del_resp = client.get(reverse("delete_job", kwargs={"job_id": created_job.id}))
    assert del_resp.status_code == 302
    assert not JobNotification.objects.filter(id=created_job.id).exists()


@pytest.mark.django_db
def test_jobseeker_save_remove_and_apply_flow(client, jobseeker, sample_job):
    save_resp = client.get(
        reverse("save_job", kwargs={"job_id": sample_job.id, "username": jobseeker.username})
    )
    assert save_resp.status_code == 302
    saved = SavedJob.objects.get(customer=jobseeker, job=sample_job)

    remove_resp = client.get(
        reverse(
            "remove_saved_job",
            kwargs={"saved_id": saved.id, "username": jobseeker.username},
        )
    )
    assert remove_resp.status_code == 302
    assert not SavedJob.objects.filter(id=saved.id).exists()

    apply_resp = client.get(
        reverse("apply_job", kwargs={"job_id": sample_job.id, "username": jobseeker.username})
    )
    assert apply_resp.status_code == 302
    assert AppliedJob.objects.filter(customer=jobseeker, job=sample_job, status="Pending").exists()

    dup_apply = client.get(
        reverse("apply_job", kwargs={"job_id": sample_job.id, "username": jobseeker.username})
    )
    assert dup_apply.status_code == 200
    assert b"already applied" in dup_apply.content


@pytest.mark.django_db
def test_chatbot_stream_endpoint_with_pytest_monkeypatch(client, jobseeker, sample_job, monkeypatch):
    sse_payload = (
        'data: {"choices":[{"delta":{"content":"CloudCraft "}}]}\n\n'
        'data: {"choices":[{"delta":{"content":"is hiring in Bangalore."}}]}\n\n'
        'data: [DONE]\n\n'
    ).encode("utf-8")

    monkeypatch.setattr(
        "delivery.chatbot_service.urlopen",
        lambda _req, timeout=120: _FakeHTTPResponse(sse_payload),
    )

    session = client.session
    session["username"] = jobseeker.username
    session.save()

    resp = client.post(
        reverse("chatbot_stream"),
        data=json.dumps({"message": "Find Python jobs in Bangalore"}),
        content_type="application/json",
    )
    assert resp.status_code == 200
    streamed = b"".join(resp.streaming_content).decode("utf-8")
    assert "CloudCraft is hiring in Bangalore." in streamed
