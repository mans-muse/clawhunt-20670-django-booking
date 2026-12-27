from django.db import models
class Equipment(models.Model):
    code=models.CharField(max_length=64,unique=True)
    name=models.CharField(max_length=200)
    status=models.CharField(max_length=32,default="available")
    class Meta: app_label="booking"
class Reservation(models.Model):
    equipment=models.ForeignKey(Equipment,on_delete=models.CASCADE,related_name="reservations")
    applicant=models.CharField(max_length=100)
    start=models.DateTimeField(); end=models.DateTimeField()
    status=models.CharField(max_length=32,default="pending",db_index=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        app_label="booking"
        indexes=[models.Index(fields=["equipment","status","start","end"])]
class AuditLog(models.Model):
    reservation=models.ForeignKey(Reservation,on_delete=models.CASCADE,related_name="audit_logs")
    actor=models.CharField(max_length=100); action=models.CharField(max_length=32)
    detail=models.CharField(max_length=300,blank=True,default="")
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: app_label="booking"
