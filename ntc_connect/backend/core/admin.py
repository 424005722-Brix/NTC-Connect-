from datetime import timedelta

from django.contrib import admin
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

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
    is_valid_ntc_email,
)
from .notifications import notify_user

admin.site.site_header = "NTC: Connect"
admin.site.site_title = "NTC: Connect Admin"
admin.site.index_title = "Community management"


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "enrollment_status", "course_and_year")
    list_filter = ("enrollment_status", "course_and_year")
    search_fields = ("user__email", "user__username", "display_name")
    fields = ("user", "enrollment_status", "display_name", "course_and_year", "interests")
    readonly_fields = ("user", "enrollment_status")
    actions = ("verify_enrollment", "reject_enrollment")

    @admin.action(description="Verify NTC enrollment and activate selected accounts")
    def verify_enrollment(self, request, queryset):
        user_model = get_user_model()
        verified_count = 0
        skipped_count = 0

        for profile in queryset.select_related("user").filter(
            user__is_staff=False,
            user__is_superuser=False,
        ):
            email = (profile.user.email or "").strip().lower()
            if not is_valid_ntc_email(email):
                skipped_count += 1
                continue
            if user_model.objects.filter(username__iexact=email).exclude(pk=profile.user_id).exists():
                skipped_count += 1
                continue

            with transaction.atomic():
                user_model.objects.filter(pk=profile.user_id).update(username=email, is_active=True)
                profile.enrollment_status = UserProfile.STATUS_VERIFIED
                profile.save(update_fields=["enrollment_status"])
            verified_count += 1

        if verified_count:
            self.message_user(
                request,
                f"{verified_count} student account(s) verified and activated.",
                level=messages.SUCCESS,
            )
        if skipped_count:
            self.message_user(
                request,
                f"{skipped_count} account(s) were not activated. Add a unique nine-digit @ntc.edu.ph email first.",
                level=messages.ERROR,
            )

    @admin.action(description="Reject enrollment and deactivate selected accounts")
    def reject_enrollment(self, request, queryset):
        rejected_count = 0
        for profile in queryset.select_related("user").filter(
            user__is_staff=False,
            user__is_superuser=False,
        ):
            with transaction.atomic():
                profile.user.is_active = False
                profile.user.save(update_fields=["is_active"])
                profile.enrollment_status = UserProfile.STATUS_REJECTED
                profile.save(update_fields=["enrollment_status"])
            rejected_count += 1

        if rejected_count:
            self.message_user(
                request,
                f"{rejected_count} student account(s) rejected and deactivated.",
                level=messages.SUCCESS,
            )


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "status", "group_count")
    list_filter = ("status",)
    search_fields = ("name", "description")
    actions = ("approve_categories", "reject_categories")

    @admin.display(description="Groups")
    def group_count(self, category):
        return category.groups.count()

    @admin.action(description="Approve selected pending categories")
    def approve_categories(self, request, queryset):
        approved_count = 0
        for category in queryset.filter(status=Category.STATUS_PENDING):
            category.status = Category.STATUS_APPROVED
            category.save(update_fields=["status"])
            for group in InterestGroup.objects.filter(
                category=category,
                status=InterestGroup.STATUS_PENDING,
            ).select_related("creator"):
                notify_user(
                    group.creator,
                    f"The category for {group.name} was approved. Your group is still awaiting administrator review.",
                    reverse("group_detail", args=[group.pk]),
                    actor=request.user,
                )
            approved_count += 1
        self.message_user(request, f"{approved_count} category(s) approved.")

    @admin.action(description="Reject selected pending categories and their pending groups")
    def reject_categories(self, request, queryset):
        rejected_count = 0
        group_count = 0
        for category in queryset.filter(status=Category.STATUS_PENDING):
            pending_groups = InterestGroup.objects.filter(
                category=category,
                status=InterestGroup.STATUS_PENDING,
            ).select_related("creator")
            for group in pending_groups:
                group.status = InterestGroup.STATUS_REJECTED
                group.save(update_fields=["status"])
                notify_user(
                    group.creator,
                    f"Your group {group.name} was not approved because its category was rejected.",
                    reverse("group_detail", args=[group.pk]),
                    actor=request.user,
                )
                group_count += 1
            category.status = Category.STATUS_REJECTED
            category.save(update_fields=["status"])
            rejected_count += 1
        self.message_user(
            request,
            f"{rejected_count} category(s) rejected; {group_count} pending group(s) rejected.",
        )


@admin.register(InterestGroup)
class InterestGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "creator", "status", "visibility", "created_at")
    list_filter = ("status", "visibility", "category")
    search_fields = ("name", "description", "creator__email", "category__name")
    settings_fields = (
        "name",
        "category",
        "description",
        "visibility",
        "membership_approval_required",
        "cover_image",
    )
    readonly_fields = ("status", "created_at", "settings_last_changed_at")
    actions = ("approve_groups", "reject_groups")

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))
        if obj is None:
            return readonly_fields
        readonly_fields.append("creator")
        if obj.settings_last_changed_at and timezone.now() < (
            obj.settings_last_changed_at + timedelta(days=14)
        ):
            readonly_fields.extend(self.settings_fields)
        return readonly_fields

    def save_model(self, request, obj, form, change):
        if change and any(field in form.changed_data for field in self.settings_fields):
            obj.settings_last_changed_at = timezone.now()
        super().save_model(request, obj, form, change)

    @admin.action(description="Approve selected groups whose categories are approved")
    def approve_groups(self, request, queryset):
        approved_count = 0
        waiting_count = 0
        for group in queryset.filter(status=InterestGroup.STATUS_PENDING).select_related("category", "creator"):
            if group.category.status != Category.STATUS_APPROVED:
                waiting_count += 1
                continue
            group.status = InterestGroup.STATUS_APPROVED
            group.save(update_fields=["status"])
            notify_user(
                group.creator,
                f"Your group {group.name} was approved and is now available.",
                reverse("group_detail", args=[group.pk]),
                actor=request.user,
            )
            approved_count += 1
        self.message_user(request, f"{approved_count} group(s) approved.")
        if waiting_count:
            self.message_user(
                request,
                f"{waiting_count} group(s) are waiting for category approval.",
                level=messages.WARNING,
            )

    @admin.action(description="Reject selected pending groups")
    def reject_groups(self, request, queryset):
        rejected_count = 0
        for group in queryset.filter(status=InterestGroup.STATUS_PENDING).select_related("creator"):
            group.status = InterestGroup.STATUS_REJECTED
            group.save(update_fields=["status"])
            notify_user(
                group.creator,
                f"Your group {group.name} was not approved.",
                reverse("group_detail", args=[group.pk]),
                actor=request.user,
            )
            rejected_count += 1
        self.message_user(request, f"{rejected_count} group(s) rejected.")


admin.site.register(Membership)


@admin.register(GroupPost)
class GroupPostAdmin(admin.ModelAdmin):
    list_display = ("id", "group", "author", "status", "is_pinned", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("content", "group__name", "author__username")
    readonly_fields = ("group", "author", "content", "attached_media", "is_pinned", "created_at")

    def has_add_permission(self, request):
        return False

    @admin.display(description="Photos and videos")
    def attached_media(self, post):
        attachments = []
        for attachment in post.media.all():
            url = reverse("post_media_file", args=[attachment.pk])
            if attachment.media_type == PostMedia.TYPE_IMAGE:
                attachments.append(
                    format_html(
                        '<a href="{}" target="_blank" rel="noopener">'
                        '<img src="{}" alt="Post attachment" '
                        'style="max-width: 280px; max-height: 200px; object-fit: contain;">'
                        "</a>",
                        url,
                        url,
                    )
                )
            else:
                attachments.append(
                    format_html(
                        '<video controls preload="metadata" style="max-width: 320px;">'
                        '<source src="{}" type="{}"></video>',
                        url,
                        attachment.mime_type,
                    )
                )
        return format_html_join("", "{}<br>", ((item,) for item in attachments)) or "No attachments"

    @admin.action(description="Approve selected posts")
    def approve_posts(self, request, queryset):
        approved_count = 0
        for post in queryset.select_related("group", "author"):
            if post.status != GroupPost.STATUS_APPROVED:
                post.status = GroupPost.STATUS_APPROVED
                post.save(update_fields=["status"])
                notify_user(
                    post.author,
                    f"Your post in {post.group.name} was approved.",
                    reverse("group_detail", args=[post.group_id]),
                    actor=request.user,
                )
                approved_count += 1
        if approved_count:
            self.message_user(request, f"{approved_count} post(s) approved.")

    @admin.action(description="Reject selected posts")
    def reject_posts(self, request, queryset):
        rejected_count = 0
        for post in queryset.select_related("group", "author"):
            if post.status != GroupPost.STATUS_REJECTED:
                post.status = GroupPost.STATUS_REJECTED
                post.is_pinned = False
                post.save(update_fields=["status", "is_pinned"])
                notify_user(
                    post.author,
                    f"Your post in {post.group.name} was not approved.",
                    reverse("group_detail", args=[post.group_id]),
                    actor=request.user,
                )
                rejected_count += 1
        if rejected_count:
            self.message_user(request, f"{rejected_count} post(s) rejected.")

    @admin.action(description="Pin selected approved posts")
    def pin_posts(self, request, queryset):
        updated_count = queryset.filter(status=GroupPost.STATUS_APPROVED).update(is_pinned=True)
        self.message_user(request, f"{updated_count} approved post(s) pinned.")

    @admin.action(description="Unpin selected posts")
    def unpin_posts(self, request, queryset):
        updated_count = queryset.update(is_pinned=False)
        self.message_user(request, f"{updated_count} post(s) unpinned.")

    actions = ("approve_posts", "reject_posts", "pin_posts", "unpin_posts")


@admin.register(PostComment)
class PostCommentAdmin(admin.ModelAdmin):
    list_display = ("id", "post", "author", "is_hidden", "created_at")
    search_fields = ("content", "post__group__name", "author__username")
    list_filter = ("is_hidden", "created_at")
    readonly_fields = ("post", "author", "content", "created_at")

    def has_add_permission(self, request):
        return False


@admin.register(ContentReport)
class ContentReportAdmin(admin.ModelAdmin):
    list_display = ("id", "reported_content", "reporter", "reason", "status", "created_at")
    list_filter = ("status", "reason", "created_at")
    search_fields = ("details", "reporter__email", "post__content", "comment__content")
    readonly_fields = ("reporter", "post", "comment", "reason", "details", "created_at")
    actions = ("resolve_reports", "dismiss_reports", "hide_reported_content")

    def has_add_permission(self, request):
        return False

    @admin.display(description="Reported content")
    def reported_content(self, report):
        return report.post or report.comment

    def _review(self, request, queryset, status):
        count = queryset.filter(status=ContentReport.STATUS_PENDING).update(
            status=status,
            reviewed_by=request.user,
            reviewed_at=timezone.now(),
        )
        self.message_user(request, f"{count} report(s) updated.")

    @admin.action(description="Resolve selected reports")
    def resolve_reports(self, request, queryset):
        self._review(request, queryset, ContentReport.STATUS_RESOLVED)

    @admin.action(description="Dismiss selected reports")
    def dismiss_reports(self, request, queryset):
        self._review(request, queryset, ContentReport.STATUS_DISMISSED)

    @admin.action(description="Hide reported content and resolve reports")
    def hide_reported_content(self, request, queryset):
        hidden_count = 0
        for report in queryset.filter(status=ContentReport.STATUS_PENDING).select_related("post", "comment"):
            if report.post_id:
                GroupPost.objects.filter(pk=report.post_id).update(
                    status=GroupPost.STATUS_REJECTED,
                    is_pinned=False,
                )
            elif report.comment_id:
                PostComment.objects.filter(pk=report.comment_id).update(is_hidden=True)
            report.status = ContentReport.STATUS_RESOLVED
            report.reviewed_by = request.user
            report.reviewed_at = timezone.now()
            report.save(update_fields=["status", "reviewed_by", "reviewed_at"])
            hidden_count += 1
        self.message_user(request, f"Content hidden for {hidden_count} report(s).")


admin.site.register(PostReaction)
admin.site.register(GroupModerator)


@admin.register(GroupEvent)
class GroupEventAdmin(admin.ModelAdmin):
    list_display = ("title", "group", "creator", "starts_at", "location")
    list_filter = ("starts_at", "group__category")
    search_fields = ("title", "description", "group__name")
    readonly_fields = ("created_at",)


@admin.register(EventRSVP)
class EventRSVPAdmin(admin.ModelAdmin):
    list_display = ("event", "user", "created_at")
    list_filter = ("event__starts_at",)
    search_fields = ("event__title", "user__email")
    readonly_fields = ("event", "user", "created_at")

    def has_add_permission(self, request):
        return False


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("recipient", "message", "created_at", "read_at")
    list_filter = ("created_at", "read_at")
    search_fields = ("recipient__email", "message")
    readonly_fields = ("recipient", "actor", "message", "target_url", "created_at", "read_at")

    def has_add_permission(self, request):
        return False