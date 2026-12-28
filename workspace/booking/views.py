import json,time
from datetime import datetime,date,timezone
from django.db import transaction,OperationalError,IntegrityError
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from .models import Equipment,Reservation,AuditLog
ACTIVE=["pending","approved"]
def body(req):
    try: return json.loads(req.body or b"{}")
    except Exception: return {}
def err(code,status,msg): return JsonResponse({"error":{"code":code,"message":msg}},status=status)
def parse_dt(v):
    try: dt=datetime.fromisoformat(str(v).replace("Z","+00:00"))
    except Exception: return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)  # naive input treated as UTC
def ser(r): return {"id":r.id,"equipment_code":r.equipment.code,"applicant":r.applicant,"start":r.start.isoformat(),"end":r.end.isoformat(),"status":r.status}
@csrf_exempt
def equipment(req):
    if req.method=="GET":
        return JsonResponse({"items":[{"code":e.code,"name":e.name,"status":e.status} for e in Equipment.objects.order_by("code")]})
    if req.method!="POST": return err("METHOD_NOT_ALLOWED",405,"method")
    d=body(req)
    if not d.get("code") or not d.get("name"): return err("VALIDATION",400,"code and name required")
    try: e=Equipment.objects.create(code=d["code"],name=d["name"])
    except IntegrityError: return err("EQUIPMENT_CODE_TAKEN",409,"equipment code already exists")
    return JsonResponse({"code":e.code,"name":e.name,"status":e.status},status=201)
@csrf_exempt
def reservations(req):
    if req.method=="GET":
        qs=Reservation.objects.select_related("equipment").order_by("start","id")
        if req.GET.get("equipment"): qs=qs.filter(equipment__code=req.GET["equipment"])
        if req.GET.get("status"): qs=qs.filter(status=req.GET["status"])
        if req.GET.get("date"):
            try: qs=qs.filter(start__date=date.fromisoformat(req.GET["date"]))
            except ValueError: return err("VALIDATION",400,"date must be YYYY-MM-DD")
        total=qs.count()
        try: page=max(1,int(req.GET.get("page",1))); size=min(100,max(1,int(req.GET.get("page_size",20))))
        except ValueError: return err("VALIDATION",400,"page/page_size must be integers")
        items=[ser(r) for r in qs[page*size:(page+1)*size]]  # BUG: off-by-one page
        return JsonResponse({"total":total,"page":page,"page_size":size,"items":items})
    if req.method!="POST": return err("METHOD_NOT_ALLOWED",405,"method")
    d=body(req); start,end=parse_dt(d.get("start")),parse_dt(d.get("end"))
    if not d.get("equipment_code") or not d.get("applicant") or not start or not end:
        return err("VALIDATION",400,"equipment_code, applicant, start, end required (ISO-8601)")
    if end<=start: return err("INVALID_TIME_RANGE",400,"end must be after start")
    for attempt in range(6):
        try:
            with transaction.atomic():
                try: eq=Equipment.objects.select_for_update().get(code=d["equipment_code"])
                except Equipment.DoesNotExist: return err("EQUIPMENT_NOT_FOUND",404,"unknown equipment")
                clash=Reservation.objects.filter(equipment=eq,start__lte=end,end__gte=start).exists()  # BUG: closed interval + cancelled/rejected also block
                if clash: return err("RESERVATION_CONFLICT",409,"time slot overlaps an active reservation")
                r=Reservation.objects.create(equipment=eq,applicant=d["applicant"],start=start,end=end)
                AuditLog.objects.create(reservation=r,actor=d["applicant"],action="created")
            return JsonResponse(ser(r),status=201)
        except OperationalError:
            if attempt==5: raise
            time.sleep(0.1*(attempt+1))
@csrf_exempt
def transition(req,rid,action):
    if req.method!="POST": return err("METHOD_NOT_ALLOWED",405,"method")
    user=req.headers.get("X-User",""); role=req.headers.get("X-Role","user")
    with transaction.atomic():
        try: r=Reservation.objects.select_for_update().select_related("equipment").get(id=rid)
        except Reservation.DoesNotExist: return err("RESERVATION_NOT_FOUND",404,"unknown reservation")
        if action in ("approve","reject"):
            # BUG: missing admin check on approve/reject
            if r.status!="pending": return err("INVALID_STATE",409,f"cannot {action} a {r.status} reservation")
            r.status="approved" if action=="approve" else "rejected"
        else:  # cancel
            if role!="admin" and user!=r.applicant: return err("FORBIDDEN",403,"only owner or admin may cancel")
            if r.status not in ACTIVE: return err("INVALID_STATE",409,f"cannot cancel a {r.status} reservation")
            r.status="cancelled"
        r.save(update_fields=["status"])
        AuditLog.objects.create(reservation=r,actor=user or role,action=action)
    return JsonResponse(ser(r))
@csrf_exempt
def audit(req):
    if req.headers.get("X-Role")!="admin": return err("FORBIDDEN",403,"admin role required")
    return JsonResponse({"items":[{"reservation_id":a.reservation_id,"actor":a.actor,"action":a.action,"created_at":a.created_at.isoformat()} for a in AuditLog.objects.order_by("id")]})
