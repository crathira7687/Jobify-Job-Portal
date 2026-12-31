import json
from django.contrib import messages
from django.db.models import Q
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from urllib.parse import urlencode

from .arbeitnow import (
    ArbeitnowAPIError,
    fetch_arbeitnow_jobs,
    filter_arbeitnow_jobs,
    get_or_create_job_from_arbeitnow,
    import_arbeitnow_jobs,
)
from .chatbot_service import (
    MAX_HISTORY_TURNS,
    WELCOME_MESSAGE,
    ChatbotServiceError,
    generate_chatbot_reply,
    is_admin_customer,
    sanitize_user_message,
    stream_chatbot_reply,
)
from .models import JobNotification, Customer, SavedJob, AppliedJob


# Home Page
def index(request):
    return render(request, 'delivery/index.html')


def google_site_verification(request):
    return HttpResponse(
        'google-site-verification: googledc87081f309c16cf.html',
        content_type='text/html; charset=utf-8',
    )


# Admin Home Page
def admin_home(request):
    return render(request, 'delivery/admin_home.html')


# Open Signup Page
def open_signup(request):
    return render(request, 'delivery/signup.html')


# Signup Function
def signup(request):
    if request.method == 'POST':

        username = request.POST.get('username')
        password = request.POST.get('password')
        email = request.POST.get('email')
        mobile = request.POST.get('mobile')
        address = request.POST.get('address')

        try:
            Customer.objects.get(username=username)
            return HttpResponse("Duplicate username!")

        except Customer.DoesNotExist:
            Customer.objects.create(
                username=username,
                password=password,
                email=email,
                mobile=mobile,
                address=address
            )

            return render(request, 'delivery/signin.html')

    return render(request, 'delivery/signup.html')


# Open Signin Page
def open_signin(request):
    return render(request, 'delivery/signin.html')



# Signin Function
def signin(request):
    if request.method == 'POST':

        username = request.POST.get('username')
        password = request.POST.get('password')

        try:
            Customer.objects.get(
                username=username,
                password=password
            )

            request.session['username'] = username

            # Admin Login
            if username.lower() == 'athira':
                return redirect('admin_home')

            # Jobseeker Login
            else:
                return redirect('jobseeker_home', username=username)

        except Customer.DoesNotExist:
            return HttpResponse("Please signup before signin")

    return render(request, 'delivery/signin.html')

# Signout Function
def signout(request):
    request.session.flush()
    return redirect('open_signin')


# Open Add Job Page

# Open Add Job Page and Save New Job
def open_add_job(request):

    if request.method == 'POST':

        job_title = request.POST.get('job_title', '').strip()
        company_name = request.POST.get('company_name', '').strip()

        job_description = request.POST.get('job_description', '').strip()
        job_role = request.POST.get('job_role', '').strip()
        required_skills = request.POST.get('required_skills', '').strip()
        experience_required = request.POST.get('experience_required', '').strip()
        job_location = request.POST.get('job_location', '').strip()
        employment_type = request.POST.get('employment_type', 'Full-Time').strip()
        salary_package = request.POST.get('salary_package', '').strip()
        number_of_openings_raw = request.POST.get('number_of_openings', '1').strip()
        application_deadline = request.POST.get('application_deadline') or None
        job_status = request.POST.get('job_status', 'Active').strip() or 'Active'
        apply_link = request.POST.get('apply_link', '').strip()
        company_logo = request.POST.get('company_logo', '').strip()

        if not job_title or not company_name:
            return HttpResponse("Job Title and Company Name are required!")

        try:
            number_of_openings = max(1, int(number_of_openings_raw))
        except ValueError:
            number_of_openings = 1

        job_kwargs = {
            "job_title": job_title,
            "company_name": company_name,
            "job_description": job_description,
            "job_role": job_role,
            "required_skills": required_skills,
            "experience_required": experience_required,
            "job_location": job_location,
            "employment_type": employment_type,
            "salary_package": salary_package,
            "number_of_openings": number_of_openings,
            "application_deadline": application_deadline,
            "job_status": job_status,
            "apply_link": apply_link,
        }
        if company_logo:
            job_kwargs["company_logo"] = company_logo

        JobNotification.objects.create(**job_kwargs)

        return redirect('show_job')

    return render(request, 'delivery/open_add_job.html')


# Edit Existing Job
# Open Update Job Page

# Open Update Job Page
def open_update_job(request, id):

    job = get_object_or_404(JobNotification, id=id)

    return render(request, 'delivery/update_job.html', {
        'job': job
    })


# Update Job Details
def update_job(request, id):

    job = get_object_or_404(JobNotification, id=id)

    if request.method == 'POST':

        job.job_title = request.POST.get('job_title')
        job.company_name = request.POST.get('company_name')
        job.job_role = request.POST.get('job_role')
        job.employment_type = request.POST.get('employment_type')
        job.experience_required = request.POST.get('experience_required')
        job.job_location = request.POST.get('job_location')
        job.salary_package = request.POST.get('salary_package')
        job.number_of_openings = request.POST.get('number_of_openings')
        job.application_deadline = request.POST.get('application_deadline') or None
        job.job_status = request.POST.get('job_status')
        job.required_skills = request.POST.get('required_skills')
        job.apply_link = request.POST.get('apply_link')
        job.company_logo = request.POST.get('company_logo')
        job.job_description = request.POST.get('job_description')

        job.save()

        return redirect('show_job')

    return render(request, 'delivery/update_job.html', {
        'job': job
    })

# Show All Posted Jobs
# Show All Posted Jobs (Admin)
def show_job(request):
    jobs = JobNotification.objects.all()

    return render(request, 'delivery/show_job.html', {
        'jobList': jobs,
    })
def delete_job(request, job_id):
    try:
        job = JobNotification.objects.get(id = job_id)
        job.delete()
        return redirect('show_job')
    except JobNotification.DoesNotExist:
        return HttpResponse("Job not found.")

def job_details(request, job_id, username):
    job = get_object_or_404(JobNotification, id=job_id)
    return render(request, 'delivery/job_details.html', {'job': job,'username': username})

def save_job(request, job_id, username):   
    job = get_object_or_404(JobNotification, id=job_id)
    customer = get_object_or_404(Customer, username=username)
    SavedJob.objects.get_or_create(customer=customer,job=job)
    return redirect('saved_jobs', username=username)

def saved_jobs(request, username):
    customer = get_object_or_404(Customer, username=username)
    saved_entries = customer.saved_jobs.all()
    return render(request, 'delivery/saved_jobs.html',{'saved_entries':saved_entries, 'username':username})


def remove_saved_job(request, saved_id, username):

    saved_job = get_object_or_404(SavedJob,id=saved_id,customer__username=username)
    saved_job.delete()
    return redirect('saved_jobs', username=username)


def apply_job(request, job_id, username):

    customer = get_object_or_404(Customer, username=username)
    job = get_object_or_404(JobNotification, id=job_id)

    # Check whether the customer has already applied
    if AppliedJob.objects.filter(customer=customer, job=job).exists():
        return HttpResponse("You have already applied for this Job.")

    # Save application in AppliedJob table
    AppliedJob.objects.create(
        customer=customer,
        job=job
    )

    return redirect('application_history', username=username)


def application_history(request, username):
    customer = get_object_or_404(Customer, username=username)

    applications = customer.applied_jobs.select_related('job').all()

    return render(request, 'delivery/applications.html', {
        'applications': applications,
        'username': username
    })
def jobseeker_home(request, username):
    get_object_or_404(Customer, username=username)
    jobs = JobNotification.objects.all().order_by('-posted_date')

    search = request.GET.get('search', '').strip()
    location = request.GET.get('location', '').strip()
    skills = request.GET.get('skills', '').strip()
    experience = request.GET.get('experience', '').strip()
    employment_type = request.GET.get('employment_type', '').strip()

    if search:
        jobs = jobs.filter(
            Q(job_title__icontains=search)
            | Q(company_name__icontains=search)
            | Q(job_role__icontains=search)
        )
    if location:
        jobs = jobs.filter(job_location__icontains=location)
    if skills:
        jobs = jobs.filter(required_skills__icontains=skills)
    if experience:
        jobs = jobs.filter(experience_required__icontains=experience)
    if employment_type:
        jobs = jobs.filter(employment_type=employment_type)

    return render(
        request,
        'delivery/jobseeker_home.html',
        {
            "jobList": jobs,
            "username": username,
        },
    )


def _find_arbeitnow_job_from_cache_or_api(request, slug, page=1):
    """Return normalized Arbeitnow job dict from session cache or API."""
    cache = request.session.get('arbeitnow_cache') or {}
    if slug in cache:
        return cache[slug]

    result = fetch_arbeitnow_jobs(page=page)
    for item in result["jobs"]:
        if item.get("slug") == slug:
            return item
    return None


def arbeitnow_jobs(request):
    """Browse live job postings from the Arbeitnow public Job Board API."""
    page = request.GET.get('page', '1')
    search = request.GET.get('search', '').strip()
    location = request.GET.get('location', '').strip()
    remote_only = request.GET.get('remote_only', '').lower() in ('1', 'true', 'on', 'yes')

    username = request.session.get('username', '')
    is_admin = username.lower() == 'athira'

    jobs = []
    current_page = 1
    has_next = False
    has_prev = False
    api_error = None

    try:
        result = fetch_arbeitnow_jobs(page=page)
        current_page = result["current_page"]
        has_next = result["has_next"]
        has_prev = result["has_prev"]

        # Cache current page's normalized jobs by slug so Save/Apply/Import work without extra API calls
        request.session['arbeitnow_cache'] = {
            item["slug"]: item for item in result["jobs"] if item.get("slug")
        }

        jobs = filter_arbeitnow_jobs(
            result["jobs"],
            search=search,
            location=location,
            remote_only=remote_only,
        )

        slugs = [j["slug"] for j in jobs if j.get("slug")]
        imported_map = dict(
            JobNotification.objects.filter(external_slug__in=slugs).values_list('external_slug', 'id')
        )
        for job in jobs:
            job["imported_job_id"] = imported_map.get(job["slug"])
    except ArbeitnowAPIError as exc:
        api_error = str(exc)

    return render(
        request,
        'delivery/arbeitnow_jobs.html',
        {
            "jobs": jobs,
            "current_page": current_page,
            "next_page": current_page + 1,
            "prev_page": max(1, current_page - 1),
            "has_next": has_next,
            "has_prev": has_prev,
            "search": search,
            "location": location,
            "remote_only": remote_only,
            "username": username,
            "is_admin": is_admin,
            "api_error": api_error,
        },
    )


def sync_arbeitnow_jobs(request):
    """Fetch and import a batch of Arbeitnow jobs into JobNotification."""
    if request.method != 'POST':
        return redirect('arbeitnow_jobs')

    page = request.POST.get('page', '1')
    limit = request.POST.get('limit', '25')
    search = request.POST.get('search', '').strip()
    location = request.POST.get('location', '').strip()
    remote_only = request.POST.get('remote_only', '').lower() in ('1', 'true', 'on', 'yes')
    next_target = request.POST.get('next', 'arbeitnow_jobs')

    try:
        summary = import_arbeitnow_jobs(
            page=page,
            limit=limit,
            search=search,
            location=location,
            remote_only=remote_only,
        )
        messages.success(
            request,
            f"Arbeitnow sync complete: {summary['created']} new job(s) imported, "
            f"{summary['skipped']} already existed.",
        )
    except ArbeitnowAPIError as exc:
        messages.error(request, f"Arbeitnow sync failed: {exc}")

    if next_target == 'show_job':
        return redirect('show_job')

    query = urlencode({
        k: v
        for k, v in {
            "page": page,
            "search": search,
            "location": location,
            "remote_only": "1" if remote_only else "",
        }.items()
        if v
    })
    url = reverse('arbeitnow_jobs')
    return redirect(f"{url}?{query}" if query else url)


def arbeitnow_job_action(request, slug, action):
    """Import an Arbeitnow job and optionally view, save, or apply to it."""
    if request.method != 'POST':
        return redirect('arbeitnow_jobs')

    page = request.POST.get('page', '1')
    username = request.session.get('username') or request.POST.get('username', '')

    try:
        item = _find_arbeitnow_job_from_cache_or_api(request, slug, page=page)
    except ArbeitnowAPIError as exc:
        messages.error(request, f"Could not fetch job from Arbeitnow: {exc}")
        return redirect('arbeitnow_jobs')

    if not item:
        messages.error(request, "That Arbeitnow job could not be found on the requested page.")
        return redirect('arbeitnow_jobs')

    job, created = get_or_create_job_from_arbeitnow(item)

    if action == 'import':
        if created:
            messages.success(request, f'Imported "{job.job_title}" from Arbeitnow.')
        else:
            messages.info(request, f'"{job.job_title}" is already imported.')
        return redirect('arbeitnow_jobs')

    if not username:
        messages.error(request, "Please sign in first to save or apply for jobs.")
        return redirect('open_signin')

    customer = get_object_or_404(Customer, username=username)

    if action == 'save':
        SavedJob.objects.get_or_create(customer=customer, job=job)
        return redirect('saved_jobs', username=username)

    if action == 'apply':
        if AppliedJob.objects.filter(customer=customer, job=job).exists():
            messages.info(request, f'You have already applied for "{job.job_title}".')
            return redirect('application_history', username=username)
        AppliedJob.objects.create(customer=customer, job=job)
        return redirect('application_history', username=username)

    return redirect('job_details', job_id=job.id, username=username)


def _get_authenticated_customer(request):
    """Return the signed-in Customer from session, or None if unauthenticated."""
    username = (request.session.get('username') or '').strip()
    if not username:
        return None
    return Customer.objects.filter(username=username).first()


def _get_session_chat_history(request, username):
    """Return active session chat history scoped to the current signed-in user."""
    if request.session.get('chatbot_owner') != username:
        request.session['chatbot_owner'] = username
        request.session['chatbot_history'] = []
    history = request.session.get('chatbot_history') or []
    return list(history)


def chatbot_history(request):
    """Return current session chatbot conversation history for authenticated users."""
    if request.method != 'GET':
        return JsonResponse({"error": "Method not allowed."}, status=405)

    customer = _get_authenticated_customer(request)
    if not customer:
        return JsonResponse({"error": "Please sign in to access Jobify AI Assistant."}, status=401)

    history = _get_session_chat_history(request, customer.username)
    role = "administrator" if is_admin_customer(customer) else "job_seeker"

    return JsonResponse(
        {
            "welcome_message": WELCOME_MESSAGE,
            "role": role,
            "username": customer.username,
            "history": history,
        }
    )


def _parse_chatbot_post(request):
    """Validate method, session auth, and message payload for chatbot POST views."""
    if request.method != 'POST':
        return None, None, JsonResponse({"error": "Method not allowed."}, status=405)

    customer = _get_authenticated_customer(request)
    if not customer:
        return None, None, JsonResponse(
            {"error": "Please sign in to use Jobify AI Assistant."}, status=401
        )

    content_type = (request.content_type or "").lower()
    if "application/json" in content_type:
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, None, JsonResponse({"error": "Invalid JSON request body."}, status=400)
        if not isinstance(payload, dict):
            return None, None, JsonResponse({"error": "Invalid JSON payload."}, status=400)
        raw_message = payload.get("message", "")
    else:
        raw_message = request.POST.get("message", "")

    return customer, raw_message, None


def _save_chat_turn(request, username, history, user_msg, assistant_msg):
    """Persist a user/assistant exchange to the current session history."""
    history.append({"role": "user", "content": user_msg})
    history.append({"role": "assistant", "content": assistant_msg})
    trimmed = history[-(MAX_HISTORY_TURNS * 2):]
    request.session['chatbot_owner'] = username
    request.session['chatbot_history'] = trimmed
    request.session.modified = True
    request.session.save()
    return trimmed


def chatbot_message(request):
    """Process a user chatbot prompt through the AI backend service."""
    customer, raw_message, error_response = _parse_chatbot_post(request)
    if error_response:
        return error_response

    history = _get_session_chat_history(request, customer.username)

    try:
        clean_message = sanitize_user_message(raw_message)
        result = generate_chatbot_reply(customer, clean_message, history=history)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except ChatbotServiceError as exc:
        return JsonResponse({"error": str(exc)}, status=503)

    history = _save_chat_turn(
        request, customer.username, history, clean_message, result["reply"]
    )

    return JsonResponse(
        {
            "reply": result["reply"],
            "role": result["role"],
            "history": history,
        }
    )


def _format_sse(event_name, data_dict):
    """Format a Server-Sent Event frame."""
    return f"event: {event_name}\ndata: {json.dumps(data_dict, ensure_ascii=False)}\n\n"


def chatbot_stream(request):
    """Stream live SLM tokens via Server-Sent Events (SSE) for authenticated users."""
    customer, raw_message, error_response = _parse_chatbot_post(request)
    if error_response:
        return error_response

    history = _get_session_chat_history(request, customer.username)

    try:
        prepared = stream_chatbot_reply(customer, raw_message, history=history)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except ChatbotServiceError as exc:
        return JsonResponse({"error": str(exc)}, status=503)

    clean_message = prepared["clean_message"]
    role = prepared["role"]
    token_stream = prepared["stream"]

    def event_stream():
        yield _format_sse("meta", {"role": role})
        chunks = []
        try:
            for token in token_stream:
                chunks.append(token)
                yield _format_sse("token", {"token": token})
        except ChatbotServiceError as exc:
            yield _format_sse("error", {"error": str(exc)})
            return

        full_reply = "".join(chunks).strip()
        if not full_reply:
            yield _format_sse("error", {"error": "The SLM returned an empty response."})
            return

        _save_chat_turn(request, customer.username, history, clean_message, full_reply)
        yield _format_sse("done", {"reply": full_reply, "role": role})

    response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


def chatbot_clear(request):
    """Clear the active user's chatbot conversation history."""
    if request.method != 'POST':
        return JsonResponse({"error": "Method not allowed."}, status=405)

    customer = _get_authenticated_customer(request)
    if not customer:
        return JsonResponse({"error": "Please sign in to clear chat history."}, status=401)

    request.session['chatbot_owner'] = customer.username
    request.session['chatbot_history'] = []
    request.session.modified = True

    return JsonResponse(
        {
            "status": "cleared",
            "welcome_message": WELCOME_MESSAGE,
        }
    )