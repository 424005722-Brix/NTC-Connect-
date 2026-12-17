import json
from functools import wraps
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db.models import Prefetch
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods
from .models import Category, InterestGroup, Membership


def staff_required_basic(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        username = request.headers.get("X-Admin-User", "")
        password = request.headers.get("X-Admin-Password", "")
        user = authenticate(request, username=username, password=password)
        if not user or not (user.is_staff or user.is_superuser):
            return JsonResponse({"error": "Unauthorized admin access"}, status=401)
        request.admin_user = user
        return view_func(request, *args, **kwargs)

    return wrapper


@csrf_exempt
@require_http_methods(["POST"])
def api_login(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    username = payload.get("username", "").strip()
    password = payload.get("password", "")
    user = authenticate(request, username=username, password=password)
    if not user or not (user.is_staff or user.is_superuser):
        return JsonResponse({"error": "Invalid staff credentials"}, status=401)
    return JsonResponse({"authenticated": True, "username": user.username})


@require_GET
@staff_required_basic
def api_stats(request):
    return JsonResponse(
        {
            "total_students": User.objects.count(),
            "total_categories": Category.objects.count(),
            "total_groups": InterestGroup.objects.count(),
            "total_memberships": Membership.objects.filter(status=Membership.STATUS_APPROVED).count(),
        }
    )


@require_GET
@staff_required_basic
def api_groups(request):
    status_filter = request.GET.get("status", "").strip()
    category_id = request.GET.get("category_id", "").strip()
    qs = InterestGroup.objects.select_related("category", "creator").prefetch_related(
        Prefetch(
            "memberships",
            queryset=Membership.objects.filter(status=Membership.STATUS_APPROVED).select_related("user"),
        )
    )
    if status_filter:
        qs = qs.filter(status=status_filter)
    if category_id:
        qs = qs.filter(category_id=category_id)

    data = []
    for g in qs:
        members = [m.user.username for m in g.memberships.all()]
        data.append(
            {
                "id": g.id,
                "name": g.name,
                "category_id": g.category_id,
                "category_name": g.category.name,
                "description": g.description,
                "creator": g.creator.username,
                "status": g.status,
                "member_count": len(members),
                "members": members,
            }
        )
    return JsonResponse({"groups": data})


@csrf_exempt
@require_http_methods(["POST"])
@staff_required_basic
def api_moderate_group(request, pk):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    new_status = payload.get("status", "").strip()
    valid_statuses = {choice[0] for choice in InterestGroup.STATUS_CHOICES}
    if new_status not in valid_statuses:
        return JsonResponse({"error": "Invalid status"}, status=400)

    try:
        group = InterestGroup.objects.get(pk=pk)
    except InterestGroup.DoesNotExist:
        return JsonResponse({"error": "Group not found"}, status=404)

    if new_status == InterestGroup.STATUS_APPROVED and group.category.status != Category.STATUS_APPROVED:
        return JsonResponse(
            {"error": "The group's category must be approved before the group."},
            status=400,
        )

    group.status = new_status
    group.save(update_fields=["status"])
    return JsonResponse({"id": group.id, "status": group.status})


@csrf_exempt
@require_http_methods(["GET", "POST"])
@staff_required_basic
def api_categories(request):
    if request.method == "GET":
        items = [
            {
                "id": c.id,
                "name": c.name,
                "description": c.description,
                "status": c.status,
                "group_count": c.groups.count(),
            }
            for c in Category.objects.all()
        ]
        return JsonResponse({"categories": items})

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    name = payload.get("name", "").strip()
    description = payload.get("description", "").strip()
    if not name:
        return JsonResponse({"error": "Category name is required"}, status=400)

    category, created = Category.objects.get_or_create(name=name, defaults={"description": description})
    if not created and description:
        category.description = description
        category.save(update_fields=["description"])
    return JsonResponse(
        {
            "id": category.id,
            "name": category.name,
            "description": category.description,
            "status": category.status,
        },
        status=201 if created else 200,
    )