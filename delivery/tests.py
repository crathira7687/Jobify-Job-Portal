from datetime import timedelta
import io
import json
from unittest.mock import patch
from urllib.error import URLError

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .arbeitnow import (
    ArbeitnowAPIError,
    fetch_arbeitnow_jobs,
    filter_arbeitnow_jobs,
    import_arbeitnow_jobs,
    normalize_arbeitnow_job,
)
from .chatbot_service import (
    WELCOME_MESSAGE,
    build_admin_context,
    build_jobseeker_context,
)
from .models import AppliedJob, Customer, JobNotification, SavedJob


SAMPLE_API_PAYLOAD = {
    "data": [
        {
            "slug": "senior-python-django-dev-123",
            "company_name": "Berlin Tech GmbH",
            "title": "Senior Python / Django Developer",
            "description": "<p>Build <strong>scalable</strong> APIs.</p><ul><li>Django</li><li>PostgreSQL</li></ul>",
            "remote": True,
            "url": "https://www.arbeitnow.com/jobs/companies/berlin-tech/senior-python-django-dev-123",
            "tags": ["Python", "Django", "Backend"],
            "job_types": ["full-time"],
            "location": "Berlin",
            "created_at": 1735344000,
            "visa_sponsorship": True,
        },
        {
            "slug": "frontend-intern-456",
            "company_name": "Munich Studio",
            "title": "Frontend Working Student",
            "description": "<p>React and TypeScript work.</p>",
            "remote": False,
            "url": "https://www.arbeitnow.com/jobs/companies/munich-studio/frontend-intern-456",
            "tags": ["React", "TypeScript"],
            "job_types": ["working student"],
            "location": "Munich",
            "created_at": 1735344000,
            "visa_sponsorship": False,
        },
    ],
    "links": {
        "first": "https://www.arbeitnow.com/api/job-board-api?page=1",
        "last": None,
        "prev": None,
        "next": "https://www.arbeitnow.com/api/job-board-api?page=2",
    },
    "meta": {
        "current_page": 1,
        "per_page": 100,
    },
}


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False


class ArbeitnowServiceTests(TestCase):
    def test_normalize_arbeitnow_job_maps_fields_and_cleans_html(self):
        normalized = normalize_arbeitnow_job(SAMPLE_API_PAYLOAD["data"][0])
        self.assertEqual(normalized["slug"], "senior-python-django-dev-123")
        self.assertEqual(normalized["job_title"], "Senior Python / Django Developer")
        self.assertEqual(normalized["employment_type"], "Full-Time")
        self.assertEqual(normalized["location"], "Berlin (Remote)")
        self.assertEqual(normalized["required_skills"], "Python, Django, Backend")
        self.assertIn("Build scalable APIs.", normalized["description"])
        self.assertNotIn("<p>", normalized["description"])
        self.assertTrue(normalized["visa_sponsorship"])

    def test_normalize_maps_internship_type(self):
        normalized = normalize_arbeitnow_job(SAMPLE_API_PAYLOAD["data"][1])
        self.assertEqual(normalized["employment_type"], "Internship")
        self.assertEqual(normalized["location"], "Munich")

    @patch("delivery.arbeitnow.urlopen")
    def test_fetch_arbeitnow_jobs_success(self, mock_urlopen):
        mock_urlopen.return_value = _FakeResponse(json.dumps(SAMPLE_API_PAYLOAD).encode("utf-8"))
        result = fetch_arbeitnow_jobs(page=1)
        self.assertEqual(len(result["jobs"]), 2)
        self.assertTrue(result["has_next"])
        self.assertFalse(result["has_prev"])
        self.assertEqual(result["current_page"], 1)

    @patch("delivery.arbeitnow.urlopen", side_effect=URLError("offline"))
    def test_fetch_arbeitnow_jobs_network_error(self, _mock_urlopen):
        with self.assertRaises(ArbeitnowAPIError):
            fetch_arbeitnow_jobs(page=1)

    def test_filter_arbeitnow_jobs(self):
        jobs = [normalize_arbeitnow_job(item) for item in SAMPLE_API_PAYLOAD["data"]]
        only_remote = filter_arbeitnow_jobs(jobs, remote_only=True)
        self.assertEqual(len(only_remote), 1)
        self.assertEqual(only_remote[0]["slug"], "senior-python-django-dev-123")

        by_search = filter_arbeitnow_jobs(jobs, search="react")
        self.assertEqual(len(by_search), 1)
        self.assertEqual(by_search[0]["slug"], "frontend-intern-456")

    @patch("delivery.arbeitnow.urlopen")
    def test_import_arbeitnow_jobs_skips_duplicates(self, mock_urlopen):
        mock_urlopen.return_value = _FakeResponse(json.dumps(SAMPLE_API_PAYLOAD).encode("utf-8"))
        first_run = import_arbeitnow_jobs(page=1, limit=10)
        self.assertEqual(first_run["created"], 2)
        self.assertEqual(first_run["skipped"], 0)
        self.assertEqual(JobNotification.objects.filter(source="arbeitnow").count(), 2)

        mock_urlopen.return_value = _FakeResponse(json.dumps(SAMPLE_API_PAYLOAD).encode("utf-8"))
        second_run = import_arbeitnow_jobs(page=1, limit=10)
        self.assertEqual(second_run["created"], 0)
        self.assertEqual(second_run["skipped"], 2)
        self.assertEqual(JobNotification.objects.filter(source="arbeitnow").count(), 2)


class ArbeitnowViewsTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(
            username="alice",
            password="secret",
            email="alice@example.com",
            mobile="9876543210",
            address="Bangalore",
        )
        self.admin = Customer.objects.create(
            username="athira",
            password="secret",
            email="athira@example.com",
            mobile="9876543211",
            address="Kochi",
        )

    @patch("delivery.arbeitnow.urlopen")
    def test_arbeitnow_jobs_view_renders_and_filters(self, mock_urlopen):
        mock_urlopen.return_value = _FakeResponse(json.dumps(SAMPLE_API_PAYLOAD).encode("utf-8"))
        response = self.client.get(reverse("arbeitnow_jobs"), {"remote_only": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Senior Python / Django Developer")
        self.assertNotContains(response, "Frontend Working Student")

    @patch("delivery.arbeitnow.urlopen", side_effect=ArbeitnowAPIError("API unavailable"))
    def test_arbeitnow_jobs_view_handles_api_failure_gracefully(self, _mock_urlopen):
        response = self.client.get(reverse("arbeitnow_jobs"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "API unavailable")

    @patch("delivery.arbeitnow.urlopen")
    def test_sync_arbeitnow_jobs_view_imports_records(self, mock_urlopen):
        mock_urlopen.return_value = _FakeResponse(json.dumps(SAMPLE_API_PAYLOAD).encode("utf-8"))
        response = self.client.post(
            reverse("sync_arbeitnow_jobs"),
            {"page": "1", "limit": "10", "next": "show_job"},
        )
        self.assertRedirects(response, reverse("show_job"))
        self.assertEqual(JobNotification.objects.filter(source="arbeitnow").count(), 2)

    @patch("delivery.arbeitnow.urlopen")
    def test_jobseeker_can_save_and_apply_from_arbeitnow_feed(self, mock_urlopen):
        mock_urlopen.return_value = _FakeResponse(json.dumps(SAMPLE_API_PAYLOAD).encode("utf-8"))
        session = self.client.session
        session["username"] = "alice"
        session.save()

        # Populate session cache by visiting the feed
        self.client.get(reverse("arbeitnow_jobs"))

        save_resp = self.client.post(
            reverse(
                "arbeitnow_job_action",
                kwargs={"slug": "senior-python-django-dev-123", "action": "save"},
            ),
            {"page": "1"},
        )
        self.assertRedirects(save_resp, reverse("saved_jobs", kwargs={"username": "alice"}))
        self.assertEqual(SavedJob.objects.filter(customer=self.customer).count(), 1)

        apply_resp = self.client.post(
            reverse(
                "arbeitnow_job_action",
                kwargs={"slug": "senior-python-django-dev-123", "action": "apply"},
            ),
            {"page": "1"},
        )
        self.assertRedirects(apply_resp, reverse("application_history", kwargs={"username": "alice"}))
        self.assertEqual(AppliedJob.objects.filter(customer=self.customer).count(), 1)

    def test_jobseeker_home_filters_jobs(self):
        JobNotification.objects.create(
            job_title="Python Backend Engineer",
            company_name="Acme",
            job_description="Django API work",
            job_role="Backend",
            required_skills="Python, Django",
            experience_required="2 years",
            job_location="Remote",
            employment_type="Full-Time",
            salary_package="10 LPA",
        )
        JobNotification.objects.create(
            job_title="UI Designer",
            company_name="Beta",
            job_description="Figma design",
            job_role="Design",
            required_skills="Figma",
            experience_required="1 year",
            job_location="Pune",
            employment_type="Internship",
            salary_package="3 LPA",
        )
        response = self.client.get(
            reverse("jobseeker_home", kwargs={"username": "alice"}),
            {"search": "Python", "employment_type": "Full-Time"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Python Backend Engineer")
        self.assertNotContains(response, "UI Designer")


class ChatbotTests(TestCase):
    def setUp(self):
        today = timezone.localdate()
        self.alice = Customer.objects.create(
            username="alice",
            password="alice_secret_password",
            email="alice@example.com",
            mobile="9876543210",
            address="Bangalore",
        )
        self.bob = Customer.objects.create(
            username="bob",
            password="bob_secret_password",
            email="bob@example.com",
            mobile="9876543212",
            address="Chennai",
        )
        self.admin = Customer.objects.create(
            username="athira",
            password="admin_secret_password",
            email="athira@example.com",
            mobile="9876543211",
            address="Kochi",
        )
        self.python_job = JobNotification.objects.create(
            job_title="Python Django Developer",
            company_name="TechNova",
            job_description="Build Django REST APIs and SQL schemas.",
            job_role="Backend Developer",
            required_skills="Python, Django, SQL",
            experience_required="0-2 years",
            job_location="Bangalore",
            employment_type="Full-Time",
            salary_package="6 LPA",
            application_deadline=today + timedelta(days=5),
            job_status="Active",
        )
        self.closed_job = JobNotification.objects.create(
            job_title="Legacy QA Analyst",
            company_name="OldCorp",
            job_description="Manual regression testing.",
            job_role="QA",
            required_skills="Testing",
            experience_required="1 year",
            job_location="Pune",
            employment_type="Full-Time",
            salary_package="4 LPA",
            job_status="Closed",
        )
        AppliedJob.objects.create(customer=self.alice, job=self.python_job, status="Shortlisted")
        AppliedJob.objects.create(customer=self.bob, job=self.closed_job, status="Rejected")
        SavedJob.objects.create(customer=self.alice, job=self.python_job)

    def test_unauthenticated_requests_are_rejected(self):
        self.assertEqual(self.client.get(reverse("chatbot_history")).status_code, 401)
        self.assertEqual(
            self.client.post(
                reverse("chatbot_message"),
                data=json.dumps({"message": "hello"}),
                content_type="application/json",
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(reverse("chatbot_clear"), data="{}", content_type="application/json").status_code,
            401,
        )

    def test_csrf_is_enforced_on_chatbot_post_endpoints(self):
        csrf_client = Client(enforce_csrf_checks=True)
        session = csrf_client.session
        session["username"] = "alice"
        session.save()

        resp = csrf_client.post(
            reverse("chatbot_message"),
            data=json.dumps({"message": "hello"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 403)

    def test_widget_renders_for_signed_in_users_only(self):
        anon_home = self.client.get(reverse("index"))
        self.assertNotContains(anon_home, "jobify-chatbot-root")

        session = self.client.session
        session["username"] = "alice"
        session.save()

        js_home = self.client.get(reverse("jobseeker_home", kwargs={"username": "alice"}))
        self.assertContains(js_home, "jobify-chatbot-root")
        self.assertContains(js_home, WELCOME_MESSAGE)

        admin_home = self.client.get(reverse("admin_home"))
        self.assertContains(admin_home, "jobify-chatbot-root")

    def test_jobseeker_context_excludes_admin_stats_and_other_users_or_passwords(self):
        ctx = build_jobseeker_context(self.alice, "find python jobs in bangalore")
        serialized = json.dumps(ctx)
        self.assertIn("Python Django Developer", serialized)
        self.assertIn("Shortlisted", serialized)
        self.assertNotIn("alice_secret_password", serialized)
        self.assertNotIn("bob_secret_password", serialized)
        self.assertNotIn("Legacy QA Analyst", json.dumps(ctx["my_applications"]))
        self.assertNotIn("application_statistics", ctx)

    def test_admin_context_includes_job_and_application_statistics_without_passwords(self):
        ctx = build_admin_context(self.admin, "how many jobs and applications")
        serialized = json.dumps(ctx)
        self.assertEqual(ctx["job_statistics"]["total_jobs"], 2)
        self.assertEqual(ctx["job_statistics"]["active_jobs"], 1)
        self.assertEqual(ctx["job_statistics"]["closed_jobs"], 1)
        self.assertEqual(ctx["application_statistics"]["total_applications"], 2)
        self.assertEqual(ctx["application_statistics"]["shortlisted"], 1)
        self.assertEqual(ctx["application_statistics"]["rejected"], 1)
        self.assertEqual(len(ctx["jobs_approaching_deadline_within_14_days"]), 1)
        self.assertNotIn("admin_secret_password", serialized)
        self.assertNotIn("alice_secret_password", serialized)

    def test_empty_message_returns_400(self):
        session = self.client.session
        session["username"] = "alice"
        session.save()
        resp = self.client.post(
            reverse("chatbot_message"),
            data=json.dumps({"message": "   "}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("error", resp.json())

    @override_settings(AI_PROVIDER="openai", OPENAI_API_KEY="")
    def test_missing_api_key_handled_gracefully(self):
        session = self.client.session
        session["username"] = "alice"
        session.save()
        resp = self.client.post(
            reverse("chatbot_message"),
            data=json.dumps({"message": "Find Python jobs"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 503)
        self.assertIn("not configured", resp.json()["error"])

    @override_settings(AI_PROVIDER="openai", OPENAI_API_KEY="sk-test-fake-key")
    @patch("delivery.chatbot_service.urlopen", side_effect=URLError("connection refused"))
    def test_network_error_from_ai_api_handled_gracefully(self, _mock_urlopen):
        session = self.client.session
        session["username"] = "alice"
        session.save()
        resp = self.client.post(
            reverse("chatbot_message"),
            data=json.dumps({"message": "Find Python jobs"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 503)
        data = resp.json()
        self.assertIn("Unable to reach the AI service", data["error"])
        self.assertNotIn("sk-test-fake-key", data["error"])

    @override_settings(AI_PROVIDER="ollama", AI_MODEL="llama3.2", OPENAI_API_KEY="")
    @patch("delivery.chatbot_service.urlopen", side_effect=URLError("connection refused"))
    def test_local_slm_unreachable_returns_ollama_hint(self, _mock_urlopen):
        session = self.client.session
        session["username"] = "alice"
        session.save()
        resp = self.client.post(
            reverse("chatbot_message"),
            data=json.dumps({"message": "Find Python jobs"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 503)
        self.assertIn("Ollama is running", resp.json()["error"])

    @override_settings(AI_PROVIDER="ollama", AI_MODEL="llama3.2", OPENAI_API_KEY="")
    @patch("delivery.chatbot_service.urlopen")
    def test_local_slm_live_streaming_sse_and_history_persistence(self, mock_urlopen):
        sse_body = (
            'data: {"choices":[{"delta":{"content":"TechNova "}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"is hiring "}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"in Bangalore."}}]}\n\n'
            'data: [DONE]\n\n'
        ).encode("utf-8")
        mock_urlopen.return_value = _FakeResponse(sse_body)

        session = self.client.session
        session["username"] = "alice"
        session.save()

        resp = self.client.post(
            reverse("chatbot_stream"),
            data=json.dumps({"message": "Find Python jobs"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/event-stream", resp["Content-Type"])

        stream_text = b"".join(resp.streaming_content).decode("utf-8")
        self.assertIn("event: meta", stream_text)
        self.assertIn("event: token", stream_text)
        self.assertIn("TechNova ", stream_text)
        self.assertIn("event: done", stream_text)
        self.assertIn("TechNova is hiring in Bangalore.", stream_text)

        sent_req = mock_urlopen.call_args[0][0]
        sent_payload = json.loads(sent_req.data.decode("utf-8"))
        self.assertTrue(sent_payload["stream"])
        self.assertEqual(sent_payload["model"], "llama3.2")
        self.assertNotIn("Authorization", sent_req.headers)

        hist_resp = self.client.get(reverse("chatbot_history"))
        self.assertEqual(hist_resp.status_code, 200)
        history = hist_resp.json()["history"]
        self.assertEqual(len(history), 2)
        self.assertEqual(history[1]["content"], "TechNova is hiring in Bangalore.")

    @override_settings(AI_PROVIDER="ollama", AI_MODEL="llama3.2", OPENAI_API_KEY="")
    @patch("delivery.chatbot_service.urlopen", side_effect=URLError("connection refused"))
    def test_streaming_handles_slm_connection_error_gracefully(self, _mock_urlopen):
        session = self.client.session
        session["username"] = "alice"
        session.save()

        resp = self.client.post(
            reverse("chatbot_stream"),
            data=json.dumps({"message": "Find Python jobs"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        stream_text = b"".join(resp.streaming_content).decode("utf-8")
        self.assertIn("event: error", stream_text)
        self.assertIn("Ollama is running", stream_text)

    @override_settings(AI_PROVIDER="openai", OPENAI_API_KEY="sk-test-fake-key", OPENAI_MODEL="gpt-4o-mini")
    @patch("delivery.chatbot_service.urlopen")
    def test_chatbot_conversation_history_and_clear(self, mock_urlopen):
        api_reply = {
            "choices": [
                {"message": {"content": "TechNova has an Active Python Django Developer role in Bangalore (6 LPA)."}}
            ]
        }
        mock_urlopen.return_value = _FakeResponse(json.dumps(api_reply).encode("utf-8"))

        session = self.client.session
        session["username"] = "alice"
        session.save()

        msg_resp = self.client.post(
            reverse("chatbot_message"),
            data=json.dumps({"message": "Find Python jobs in Bangalore"}),
            content_type="application/json",
        )
        self.assertEqual(msg_resp.status_code, 200)
        msg_data = msg_resp.json()
        self.assertEqual(msg_data["role"], "job_seeker")
        self.assertIn("TechNova", msg_data["reply"])
        self.assertEqual(len(msg_data["history"]), 2)

        # Verify OpenAI payload received grounded DB facts in system prompt
        sent_req = mock_urlopen.call_args[0][0]
        sent_payload = json.loads(sent_req.data.decode("utf-8"))
        self.assertEqual(sent_payload["model"], "gpt-4o-mini")
        self.assertIn("TechNova", sent_payload["messages"][0]["content"])
        self.assertIn("Shortlisted", sent_payload["messages"][0]["content"])

        hist_resp = self.client.get(reverse("chatbot_history"))
        self.assertEqual(hist_resp.status_code, 200)
        self.assertEqual(len(hist_resp.json()["history"]), 2)

        clear_resp = self.client.post(
            reverse("chatbot_clear"),
            data="{}",
            content_type="application/json",
        )
        self.assertEqual(clear_resp.status_code, 200)
        self.assertEqual(clear_resp.json()["status"], "cleared")

        hist_after = self.client.get(reverse("chatbot_history"))
        self.assertEqual(hist_after.json()["history"], [])

    @override_settings(AI_PROVIDER="openai", OPENAI_API_KEY="sk-test-fake-key")
    @patch("delivery.chatbot_service.urlopen")
    def test_admin_receives_admin_role_and_stats(self, mock_urlopen):
        api_reply = {
            "choices": [
                {"message": {"content": "There are 2 total jobs (1 Active, 1 Closed) and 2 total applications."}}
            ]
        }
        mock_urlopen.return_value = _FakeResponse(json.dumps(api_reply).encode("utf-8"))

        session = self.client.session
        session["username"] = "athira"
        session.save()

        resp = self.client.post(
            reverse("chatbot_message"),
            data=json.dumps({"message": "How many jobs and applications do we have?"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["role"], "administrator")
        self.assertIn("2 total jobs", resp.json()["reply"])

