from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.http import FileResponse, HttpResponseBadRequest, JsonResponse
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, OuterRef, Prefetch, Q, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from .forms import (
    ContentReportForm,
    GroupEventForm,
    GroupModeratorForm,
    GroupPostForm,
    GroupSettingsForm,
    InterestGroupForm,
    PostCommentForm,
    StudentSignupForm,
    UserProfileForm,
)
from .models import (
    Category,
    ContentReport,
    EventRSVP,
    GroupEvent,
    GroupModerator,
    GroupPost,
    InterestGroup,
    Membership,
    Notification,
    PostComment,
    PostMedia,
    PostReaction,
    UserProfile,
)
from .notifications import notify_group_managers, notify_group_members, notify_user


REACTION_EMOJIS = {
    PostReaction.REACTION_LIKE: "👍",
    "love": "❤️",
    "haha": "😂",
    "wow": "😮",
    "sad": "😢",
    "angry": "😡",
}
REACTION_OPTIONS = [
    {"value": value, "label": label, "emoji": REACTION_EMOJIS[value]}
    for value, label in PostReaction.REACTION_CHOICES
]
COMPOSER_EMOJIS = ["😀", "😂", "😍", "👍", "❤️", "🎉", "🙏", "🔥", "😢", "😮"]


def csrf_failure(request, reason=""):
    return render(request, "registration/csrf_failure.html", status=403)


def _require_group_membership(user, group):
    _require_group_is_approved(group)
    if not Membership.objects.filter(
        user=user,
        group=group,
        status=Membership.STATUS_APPROVED,
    ).exists():
        raise PermissionDenied("You must be a member of this group to use its feed.")


def _is_group_manager(user, group):
    return (
        user.is_staff
        or user.is_superuser
        or group.creator_id == user.pk
        or GroupModerator.objects.filter(
            group=group,
            user=user,
            user__memberships__group=group,
            user__memberships__status=Membership.STATUS_APPROVED,
        ).exists()
    )


def _require_group_is_approved(group):
    if group.status != InterestGroup.STATUS_APPROVED:
        raise PermissionDenied("This group is not available until staff approves it.")


def _require_group_manager(user, group):
    _require_group_is_approved(group)
    if not _is_group_manager(user, group):
        raise PermissionDenied("Only this group's owner or moderators can manage it.")


def _submit_content_report(request, *, post=None, comment=None):
    target = post or comment
    group = post.group if post else comment.post.group
    if request.method == "POST":
        form = ContentReportForm(request.POST)
        if form.is_valid():
            pending_reports = ContentReport.objects.filter(
                reporter=request.user,
                status=ContentReport.STATUS_PENDING,
            )
            if post:
                pending_reports = pending_reports.filter(post=post)
            else:
                pending_reports = pending_reports.filter(comment=comment)
            if pending_reports.exists():
                messages.info(request, "You have already reported this content; it is awaiting moderator review.")
                return redirect("group_detail", pk=group.pk)

            report = form.save(commit=False)
            report.reporter = request.user
            report.post = post
            report.comment = comment
            report.save()
            messages.success(request, "Your report was sent to the moderation team.")
            return redirect("group_detail", pk=group.pk)
    else:
        form = ContentReportForm()

    return render(
        request,
        "core/report_form.html",
        {
            "form": form,
            "target": target,
            "group": group,
        },
    )


def signup(request):
    if request.user.is_authenticated:
        return redirect("group_list")

    if request.method == "POST":
        form = StudentSignupForm(request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                user = form.save(commit=False)
                user.is_active = False
                user.save()
                profile = user.profile
                profile.enrollment_status = UserProfile.STATUS_PENDING
                profile.save(update_fields=["enrollment_status"])
            messages.success(
                request,
                "Your account is awaiting manual NTC enrollment review. You can log in after staff verifies your account.",
            )
            return redirect("login")
    else:
        form = StudentSignupForm()
    return render(request, "registration/signup.html", {"form": form})


@login_required
def group_list(request):
    category_value = request.GET.get("category", "")
    search_query = request.GET.get("q", "").strip()[:100]
    sort_by = request.GET.get("sort", "recent")
    categories = Category.objects.filter(status=Category.STATUS_APPROVED)
    groups = (
        InterestGroup.objects.select_related("category", "creator__profile")
        .annotate(
            member_count=Count(
                "memberships",
                filter=Q(memberships__status=Membership.STATUS_APPROVED),
            )
        )
        .filter(status=InterestGroup.STATUS_APPROVED)
    )
    selected_category = None
    if category_value.isdigit():
        selected_category = int(category_value)
        groups = groups.filter(category_id=selected_category)
    if search_query:
        groups = groups.filter(
            Q(name__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(category__name__icontains=search_query)
        )

    ordering = {
        "recent": ("-created_at",),
        "popular": ("-member_count", "name"),
        "name": ("name",),
    }
    if sort_by not in ordering:
        sort_by = "recent"
    groups = groups.order_by(*ordering[sort_by])
    membership_status_by_group = dict(
        Membership.objects.filter(user=request.user).values_list("group_id", "status")
    )
    context = {
        "categories": categories,
        "groups": groups,
        "selected_category": selected_category,
        "search_query": search_query,
        "sort_by": sort_by,
        "joined_group_ids": {
            group_id
            for group_id, status in membership_status_by_group.items()
            if status == Membership.STATUS_APPROVED
        },
        "pending_group_ids": {
            group_id
            for group_id, status in membership_status_by_group.items()
            if status == Membership.STATUS_PENDING
        },
    }
    return render(request, "core/group_list.html", context)


@login_required
def group_detail(request, pk):
    group = get_object_or_404(
        InterestGroup.objects.select_related("category", "creator__profile")
        .annotate(
            member_count=Count(
                "memberships",
                filter=Q(memberships__status=Membership.STATUS_APPROVED),
            )
        )
        .prefetch_related("memberships__user__profile", "moderators__user__profile"),
        pk=pk,
    )
    if group.status != InterestGroup.STATUS_APPROVED and not (
        request.user.is_staff
        or request.user.is_superuser
        or group.creator_id == request.user.pk
    ):
        raise PermissionDenied("This group is not available until staff approves it.")
    membership = Membership.objects.filter(user=request.user, group=group).first()
    is_member = bool(membership and membership.status == Membership.STATUS_APPROVED)
    is_admin = request.user.is_staff or request.user.is_superuser
    is_group_manager = _is_group_manager(request.user, group)
    is_group_owner = request.user.is_staff or request.user.is_superuser or group.creator_id == request.user.pk
    is_group_approved = group.status == InterestGroup.STATUS_APPROVED
    can_view_group_content = is_group_approved and (
        group.visibility == InterestGroup.VISIBILITY_PUBLIC or is_member or is_group_manager
    )

    posts = GroupPost.objects.filter(group=group)
    if not is_admin:
        visible_posts = Q(status=GroupPost.STATUS_APPROVED)
        if is_member or is_group_manager:
            visible_posts |= Q(status=GroupPost.STATUS_PENDING, author=request.user)
        posts = posts.filter(visible_posts)
    if not can_view_group_content:
        posts = posts.none()

    comment_reactions = PostReaction.objects.filter(
        comment=OuterRef("pk"),
        user=request.user,
    ).values("reaction")[:1]
    reply_queryset = (
        PostComment.objects.filter(is_hidden=False)
        .select_related("author__profile")
        .annotate(
            reaction_count=Count("reactions", distinct=True),
            user_reaction=Subquery(comment_reactions),
        )
    )
    comment_queryset = (
        PostComment.objects.filter(parent__isnull=True)
        .select_related("author__profile")
        .annotate(
            reaction_count=Count("reactions", distinct=True),
            user_reaction=Subquery(comment_reactions),
        )
        .prefetch_related(Prefetch("replies", queryset=reply_queryset))
    )
    post_reactions = PostReaction.objects.filter(
        post=OuterRef("pk"),
        user=request.user,
    ).values("reaction")[:1]
    posts = list(
        posts.select_related("author__profile")
        .annotate(
            reaction_count=Count("reactions", distinct=True),
            user_reaction=Subquery(post_reactions),
            comment_count=Count(
                "comments",
                filter=Q(comments__is_hidden=False),
                distinct=True,
            ),
        )
        .order_by("-is_pinned", "-created_at")
        .prefetch_related(
            Prefetch("comments", queryset=comment_queryset),
            Prefetch("media", queryset=PostMedia.objects.all()),
        )
    )
    events = []
    rsvped_event_ids = set()
    if can_view_group_content:
        events = list(
            GroupEvent.objects.filter(group=group, starts_at__gte=timezone.now())
            .select_related("creator__profile")
            .annotate(rsvp_count=Count("rsvps"))
        )
        rsvped_event_ids = set(
            EventRSVP.objects.filter(user=request.user, event__in=events).values_list("event_id", flat=True)
        )
    moderator_form = GroupModeratorForm(group=group) if is_group_owner else None

    return render(
        request,
        "core/group_detail.html",
        {
            "group": group,
            "membership": membership,
            "is_member": is_member,
            "can_view_group_content": can_view_group_content,
            "is_group_approved": is_group_approved,
            "is_group_manager": is_group_manager,
            "is_group_owner": is_group_owner,
            "approved_memberships": (
                Membership.objects.filter(
                    group=group,
                    status=Membership.STATUS_APPROVED,
                ).select_related("user__profile")
                if can_view_group_content
                else Membership.objects.none()
            ),
            "pending_memberships": (
                Membership.objects.filter(group=group, status=Membership.STATUS_PENDING)
                .select_related("user__profile")
                if is_group_manager
                else Membership.objects.none()
            ),
            "moderators": group.moderators.select_related("user__profile").all(),
            "moderator_form": moderator_form,
            "can_add_moderator": bool(
                moderator_form and moderator_form.fields["user"].queryset.exists()
            ),
            "posts": posts,
            "post_form": GroupPostForm(),
            "reaction_options": REACTION_OPTIONS,
            "composer_emojis": COMPOSER_EMOJIS,
            "events": events,
            "rsvped_event_ids": rsvped_event_ids,
        },
    )


@login_required
@require_POST
def create_group_post(request, pk):
    group = get_object_or_404(InterestGroup, pk=pk)
    _require_group_membership(request.user, group)

    form = GroupPostForm(request.POST, request.FILES)
    if form.is_valid():
        with transaction.atomic():
            post = form.save(commit=False)
            post.group = group
            post.author = request.user
            post.save()
            for attachment in form.cleaned_data["media_files"]:
                PostMedia.objects.create(
                    post=post,
                    file=attachment["file"],
                    media_type=attachment["media_type"],
                    mime_type=attachment["mime_type"],
                )
        if _wants_json_response(request):
            return JsonResponse(
                {
                    "html": render_to_string(
                        "core/partials/pending_group_post.html",
                        {"post": post},
                        request=request,
                    ),
                    "message": "Your post was sent to an admin for review.",
                }
            )
        messages.success(request, "Your post was sent to an admin for review.")
    else:
        errors = _form_error_message(form)
        if _wants_json_response(request):
            return JsonResponse({"error": errors}, status=400)
        messages.error(request, errors)
    return redirect("group_detail", pk=group.pk)


@login_required
@require_POST
def create_post_comment(request, pk):
    post = get_object_or_404(GroupPost, pk=pk, status=GroupPost.STATUS_APPROVED)
    _require_group_membership(request.user, post.group)

    parent = None
    parent_id = request.POST.get("parent_id", "").strip()
    if parent_id:
        try:
            parent_id = int(parent_id)
        except ValueError:
            return HttpResponseBadRequest("Invalid reply target.")
        parent = get_object_or_404(
            PostComment,
            pk=parent_id,
            post=post,
            parent__isnull=True,
            is_hidden=False,
        )

    form = PostCommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.post = post
        comment.author = request.user
        comment.parent = parent
        comment.save()
        recipient = parent.author if parent else post.author
        notification_message = (
            f"New reply to your comment in {post.group.name}."
            if parent
            else f"New comment on your post in {post.group.name}."
        )
        notify_user(
            recipient,
            notification_message,
            reverse("group_detail", args=[post.group_id]),
            actor=request.user,
        )
        if _wants_json_response(request):
            template = (
                "core/partials/group_reply.html"
                if parent
                else "core/partials/group_comment.html"
            )
            return JsonResponse(
                {
                    "html": render_to_string(
                        template,
                        {
                            "comment": comment,
                            "post": post,
                            "is_member": True,
                            "reaction_options": REACTION_OPTIONS,
                            "composer_emojis": COMPOSER_EMOJIS,
                        },
                        request=request,
                    ),
                    "kind": "reply" if parent else "comment",
                    "parent_id": parent.pk if parent else None,
                    "message": "Your reply was added." if parent else "Your comment was added.",
                }
            )
        messages.success(request, "Your comment was added.")
    else:
        errors = _form_error_message(form)
        if _wants_json_response(request):
            return JsonResponse({"error": errors}, status=400)
        messages.error(request, errors)
    return redirect("group_detail", pk=post.group_id)


def _form_error_message(form):
    return " ".join(
        f"{field}: {', '.join(error_list)}"
        for field, error_list in form.errors.items()
    )


@login_required
@require_POST
def toggle_post_reaction(request, pk):
    post = get_object_or_404(
        GroupPost.objects.select_related("group", "author"),
        pk=pk,
        status=GroupPost.STATUS_APPROVED,
    )
    _require_group_membership(request.user, post.group)

    state = _toggle_reaction(request, post=post)
    return _reaction_response(request, state, post.group_id)


@login_required
@require_POST
def toggle_comment_reaction(request, pk):
    comment = get_object_or_404(
        PostComment.objects.select_related("post__group", "author"),
        pk=pk,
        post__status=GroupPost.STATUS_APPROVED,
        is_hidden=False,
    )
    _require_group_membership(request.user, comment.post.group)
    state = _toggle_reaction(request, comment=comment)
    return _reaction_response(request, state, comment.post.group_id)


def _toggle_reaction(request, *, post=None, comment=None):
    reaction_value = request.POST.get("reaction", PostReaction.REACTION_LIKE)
    if reaction_value not in dict(PostReaction.REACTION_CHOICES):
        return None

    lookup = {"user": request.user, "post": post, "comment": comment}
    existing_reaction = PostReaction.objects.filter(**lookup).first()
    if existing_reaction and existing_reaction.reaction == reaction_value:
        existing_reaction.delete()
        selected_reaction = None
    elif existing_reaction:
        existing_reaction.reaction = reaction_value
        existing_reaction.save(update_fields=["reaction"])
        selected_reaction = reaction_value
    else:
        PostReaction.objects.create(**lookup, reaction=reaction_value)
        selected_reaction = reaction_value

    target_author = post.author if post else comment.author
    group = post.group if post else comment.post.group
    if selected_reaction and target_author != request.user:
        content_label = "post" if post else "comment"
        notify_user(
            target_author,
            f"Someone reacted {REACTION_EMOJIS[selected_reaction]} to your {content_label} in {group.name}.",
            reverse("group_detail", args=[group.pk]),
            actor=request.user,
        )
    target_reactions = PostReaction.objects.filter(post=post) if post else PostReaction.objects.filter(comment=comment)
    return {
        "reaction": selected_reaction,
        "reaction_label": dict(PostReaction.REACTION_CHOICES).get(selected_reaction, "Like"),
        "reaction_emoji": REACTION_EMOJIS.get(selected_reaction, REACTION_EMOJIS[PostReaction.REACTION_LIKE]),
        "count": target_reactions.count(),
    }


def _reaction_response(request, state, group_id):
    if state is None:
        if _wants_json_response(request):
            return JsonResponse({"error": "Invalid reaction."}, status=400)
        return HttpResponseBadRequest("Invalid reaction.")
    if _wants_json_response(request):
        return JsonResponse(state)
    return redirect("group_detail", pk=group_id)


def _wants_json_response(request):
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )


@login_required
def post_media_file(request, pk):
    attachment = get_object_or_404(
        PostMedia.objects.select_related("post__group"),
        pk=pk,
    )
    post = attachment.post
    group = post.group
    is_admin = request.user.is_staff or request.user.is_superuser
    can_view_group = group.status == InterestGroup.STATUS_APPROVED and (
        group.visibility == InterestGroup.VISIBILITY_PUBLIC
        or _is_group_manager(request.user, group)
        or Membership.objects.filter(
            user=request.user,
            group=group,
            status=Membership.STATUS_APPROVED,
        ).exists()
    )

    if group.status != InterestGroup.STATUS_APPROVED and not is_admin:
        raise PermissionDenied("This group is not available until staff approves it.")

    if post.status == GroupPost.STATUS_APPROVED:
        can_view = is_admin or can_view_group
    elif post.status == GroupPost.STATUS_PENDING:
        can_view = is_admin or (post.author_id == request.user.pk and can_view_group)
    else:
        can_view = is_admin

    if not can_view:
        raise PermissionDenied("You do not have permission to view this post attachment.")

    response = FileResponse(
        attachment.file.open("rb"),
        content_type=attachment.mime_type,
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_POST
def toggle_post_pin(request, pk):
    post = get_object_or_404(GroupPost.objects.select_related("group"), pk=pk)
    _require_group_manager(request.user, post.group)
    if post.status != GroupPost.STATUS_APPROVED:
        messages.error(request, "Only approved posts can be pinned.")
    else:
        post.is_pinned = not post.is_pinned
        post.save(update_fields=["is_pinned"])
        messages.success(request, "Post pinned." if post.is_pinned else "Post unpinned.")
    return redirect("group_detail", pk=post.group_id)


@login_required
def group_create(request):
    if request.method == "POST":
        form = InterestGroupForm(request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                group = form.save(commit=False)
                new_category = form.cleaned_data.get("new_category", "").strip()
                if new_category:
                    category = Category.objects.create(
                        name=new_category,
                        status=Category.STATUS_PENDING,
                    )
                    group.category = category
                group.creator = request.user
                group.status = InterestGroup.STATUS_PENDING
                group.save()
                Membership.objects.get_or_create(user=request.user, group=group)
            messages.success(
                request,
                "Your group was submitted for staff review. A new category must be approved before the group.",
            )
            return redirect("group_detail", pk=group.pk)
    else:
        form = InterestGroupForm()
    return render(request, "core/group_form.html", {"form": form})


@login_required
@require_POST
def toggle_membership(request, pk):
    group = get_object_or_404(InterestGroup, pk=pk)
    _require_group_is_approved(group)
    existing = Membership.objects.filter(user=request.user, group=group).first()
    if existing and existing.status == Membership.STATUS_APPROVED:
        if group.creator_id == request.user.pk:
            messages.error(request, "The group owner cannot leave their group.")
        else:
            existing.delete()
            GroupModerator.objects.filter(group=group, user=request.user).delete()
            messages.info(request, "You left the group.")
    elif existing and existing.status == Membership.STATUS_PENDING:
        existing.delete()
        messages.info(request, "Your membership request was canceled.")
    elif group.membership_approval_required:
        Membership.objects.update_or_create(
            user=request.user,
            group=group,
            defaults={"status": Membership.STATUS_PENDING},
        )
        notify_group_managers(
            group,
            f"{request.user.profile.display_name or 'A student'} requested to join {group.name}.",
            reverse("group_detail", args=[group.pk]),
            actor=request.user,
        )
        messages.success(request, "Your request to join was sent to the group moderators.")
    else:
        Membership.objects.update_or_create(
            user=request.user,
            group=group,
            defaults={"status": Membership.STATUS_APPROVED},
        )
        messages.success(request, "You joined the group.")
    return redirect("group_detail", pk=pk)


@login_required
@require_POST
def review_membership(request, group_pk, membership_pk, decision):
    group = get_object_or_404(InterestGroup, pk=group_pk)
    _require_group_manager(request.user, group)
    if decision not in {"approve", "reject"}:
        raise PermissionDenied("Invalid membership decision.")
    membership = get_object_or_404(
        Membership.objects.select_related("user"),
        pk=membership_pk,
        group=group,
        status=Membership.STATUS_PENDING,
    )
    membership.status = (
        Membership.STATUS_APPROVED if decision == "approve" else Membership.STATUS_REJECTED
    )
    membership.save(update_fields=["status"])
    decision_text = "approved" if decision == "approve" else "declined"
    notify_user(
        membership.user,
        f"Your request to join {group.name} was {decision_text}.",
        reverse("group_detail", args=[group.pk]),
        actor=request.user,
    )
    messages.success(request, f"Membership request {decision_text}.")
    return redirect("group_detail", pk=group.pk)


@login_required
@require_http_methods(["GET", "POST"])
def group_settings(request, pk):
    group = get_object_or_404(InterestGroup.objects.select_related("category"), pk=pk)
    _require_group_manager(request.user, group)
    cooldown_until = (
        group.settings_last_changed_at + timedelta(days=14)
        if group.settings_last_changed_at
        else None
    )
    now = timezone.now()
    cooldown_active = bool(cooldown_until and now < cooldown_until)

    if request.method == "POST":
        form = GroupSettingsForm(request.POST, request.FILES, instance=group)
        if form.is_valid():
            if not form.has_changed():
                messages.info(request, "No group settings changes to save.")
            elif cooldown_active:
                available_at = timezone.localtime(cooldown_until).strftime("%b %d, %Y at %I:%M %p")
                messages.error(
                    request,
                    f"Group settings and cover are locked until {available_at} by the 14-day cooldown.",
                )
            else:
                previous_cover_name = group.cover_image.name if group.cover_image else None
                updated_group = form.save(commit=False)
                updated_group.settings_last_changed_at = now
                updated_group.save()
                form.save_m2m()
                if previous_cover_name and (
                    not updated_group.cover_image
                    or updated_group.cover_image.name != previous_cover_name
                ):
                    group.cover_image.storage.delete(previous_cover_name)
                messages.success(request, "Group settings updated. They are locked for 14 days.")
                return redirect("group_settings", pk=group.pk)
    else:
        form = GroupSettingsForm(instance=group)

    return render(
        request,
        "core/group_settings.html",
        {
            "group": group,
            "form": form,
            "cooldown_until": cooldown_until,
            "cooldown_active": cooldown_active,
        },
    )


@login_required
@require_POST
def add_group_moderator(request, pk):
    group = get_object_or_404(InterestGroup, pk=pk)
    _require_group_is_approved(group)
    if not (request.user.is_staff or request.user.is_superuser or group.creator_id == request.user.pk):
        raise PermissionDenied("Only the group owner can appoint moderators.")
    form = GroupModeratorForm(request.POST, group=group)
    if form.is_valid():
        moderator = form.cleaned_data["user"]
        GroupModerator.objects.get_or_create(
            group=group,
            user=moderator,
            defaults={"appointed_by": request.user},
        )
        notify_user(
            moderator,
            f"You are now a moderator of {group.name}.",
            reverse("group_detail", args=[group.pk]),
            actor=request.user,
        )
        messages.success(request, "Group moderator added.")
    else:
        messages.error(request, "Choose an eligible approved group member.")
    return redirect("group_detail", pk=group.pk)


@login_required
@require_POST
def remove_group_moderator(request, group_pk, user_pk):
    group = get_object_or_404(InterestGroup, pk=group_pk)
    _require_group_is_approved(group)
    if not (request.user.is_staff or request.user.is_superuser or group.creator_id == request.user.pk):
        raise PermissionDenied("Only the group owner can remove moderators.")
    moderator = get_object_or_404(GroupModerator, group=group, user_id=user_pk)
    GroupModerator.objects.filter(pk=moderator.pk).delete()
    notify_user(
        moderator.user,
        f"Your moderator role in {group.name} was removed.",
        reverse("group_detail", args=[group.pk]),
        actor=request.user,
    )
    messages.success(request, "Group moderator removed.")
    return redirect("group_detail", pk=group.pk)


@login_required
def create_group_event(request, pk):
    group = get_object_or_404(InterestGroup, pk=pk)
    _require_group_manager(request.user, group)
    if request.method == "POST":
        form = GroupEventForm(request.POST)
        if form.is_valid():
            event = form.save(commit=False)
            event.group = group
            event.creator = request.user
            event.save()
            notify_group_members(
                group,
                f"New group event: {event.title}.",
                reverse("group_detail", args=[group.pk]),
                actor=request.user,
            )
            messages.success(request, "Event published.")
            return redirect("group_detail", pk=group.pk)
    else:
        form = GroupEventForm()
    return render(request, "core/event_form.html", {"form": form, "group": group})


@login_required
@require_POST
def toggle_event_rsvp(request, pk):
    event = get_object_or_404(GroupEvent.objects.select_related("group", "creator"), pk=pk)
    _require_group_membership(request.user, event.group)
    rsvp, created = EventRSVP.objects.get_or_create(event=event, user=request.user)
    if created:
        notify_user(
            event.creator,
            f"Someone is attending {event.title}.",
            reverse("group_detail", args=[event.group_id]),
            actor=request.user,
        )
        messages.success(request, "You are attending this event.")
    else:
        rsvp.delete()
        messages.info(request, "Your RSVP was canceled.")
    return redirect("group_detail", pk=event.group_id)


@login_required
def report_post(request, pk):
    post = get_object_or_404(
        GroupPost.objects.select_related("group"),
        pk=pk,
        status=GroupPost.STATUS_APPROVED,
    )
    _require_group_membership(request.user, post.group)
    return _submit_content_report(request, post=post)


@login_required
def report_comment(request, pk):
    comment = get_object_or_404(
        PostComment.objects.select_related("post__group"),
        pk=pk,
        post__status=GroupPost.STATUS_APPROVED,
        is_hidden=False,
    )
    _require_group_membership(request.user, comment.post.group)
    return _submit_content_report(request, comment=comment)


@login_required
def notification_list(request):
    notifications = Notification.objects.filter(recipient=request.user)[:100]
    return render(request, "core/notifications.html", {"notifications": notifications})


@login_required
def open_notification(request, pk):
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=["read_at"])
    if url_has_allowed_host_and_scheme(
        notification.target_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(notification.target_url)
    return redirect("notification_list")


@login_required
@require_POST
def mark_notifications_read(request):
    Notification.objects.filter(recipient=request.user, read_at__isnull=True).update(read_at=timezone.now())
    messages.success(request, "Notifications marked as read.")
    return redirect("notification_list")


@login_required
def profile_view(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if request.method == "POST":
        form = UserProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Profile updated.")
            return redirect("profile")
    else:
        form = UserProfileForm(instance=profile)
    my_memberships = Membership.objects.select_related("group__category").filter(user=request.user)
    return render(
        request,
        "core/profile.html",
        {
            "form": form,
            "profile": profile,
            "my_memberships": my_memberships,
        },
    )