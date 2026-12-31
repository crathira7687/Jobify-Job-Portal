
from django.contrib import admin
from .models import Customer, JobNotification,  SavedJob, AppliedJob
   # plus your other models


admin.site.register(Customer)
admin.site.register(JobNotification)
admin.site.register(SavedJob)
admin.site.register(AppliedJob)