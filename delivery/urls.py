# pyrefly: ignore[missing-import]

from django.urls import path
from . import views

urlpatterns = [
    path('', views.index, name='index'),
    path(
        'googledc87081f309c16cf.html',
        views.google_site_verification,
        name='google_site_verification',
    ),
    path('admin_home/', views.admin_home, name='admin_home'),
    path('jobseeker_home/<str:username>/', views.jobseeker_home, name='jobseeker_home'),
    # Signup
    path('open_signup/', views.open_signup, name='open_signup'),
    path('signup/', views.signup, name='signup'),

    # Signin
    path('open_signin/', views.open_signin, name='open_signin'),
    path('signin/', views.signin, name='signin'),

    # Signout
    path('signout/', views.signout, name='signout'),

    # Add / Show Job
    path('open_add_job/', views.open_add_job, name='open_add_job'),
    path('show_job/', views.show_job, name='show_job'),

    # Update / Delete Job
    path('open_update_job/<int:id>/', views.open_update_job, name='open_update_job'),
    path('update_job/<int:id>/', views.update_job, name='update_job'),
    path('delete_job/<int:job_id>/', views.delete_job, name='delete_job'),

    # Jobseeker Actions
    path('job_details/<int:job_id>/<str:username>/', views.job_details, name='job_details'),
    path('save_job/<int:job_id>/<str:username>/', views.save_job, name='save_job'),
    path('saved_jobs/<str:username>/', views.saved_jobs, name='saved_jobs'),
    path('remove_saved_job/<int:saved_id>/<str:username>/', views.remove_saved_job, name='remove_saved_job'),
    path('apply_job/<int:job_id>/<str:username>/', views.apply_job, name='apply_job'),
    path('application_history/<str:username>/', views.application_history, name='application_history'),

    # Arbeitnow API Integration
    path('arbeitnow/', views.arbeitnow_jobs, name='arbeitnow_jobs'),
    path('arbeitnow/sync/', views.sync_arbeitnow_jobs, name='sync_arbeitnow_jobs'),
    path('arbeitnow/action/<str:slug>/<str:action>/', views.arbeitnow_job_action, name='arbeitnow_job_action'),

    # AI Chatbot Endpoints
    path('chatbot/history/', views.chatbot_history, name='chatbot_history'),
    path('chatbot/message/', views.chatbot_message, name='chatbot_message'),
    path('chatbot/stream/', views.chatbot_stream, name='chatbot_stream'),
    path('chatbot/clear/', views.chatbot_clear, name='chatbot_clear'),
]
