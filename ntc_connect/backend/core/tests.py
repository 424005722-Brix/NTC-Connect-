from io import BytesIO
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils.datastructures import MultiValueDict
from django.utils import timezone
from PIL import Image

from .forms import GroupPostForm, StudentSignupForm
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


def make_test_cover(filename="club-cover.png"):
    buffer = BytesIO()
    Image.new("RGB", (4, 4), color="teal").save(buffer, format="PNG")
    return SimpleUploadedFile(filename, buffer.getvalue(), content_type="image/png")


def make_test_mp4(filename="clip.mp4"):
    return SimpleUploadedFile(
        filename,
        b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2",
        content_type="video/mp4",
    )


class SignupTests(TestCase):
    email = "123456789@ntc.edu.ph"
    password = "StrongPass!9284"

    def test_signup_creates_inactive_pending_account_without_logging_in(self):
        response = self.client.post(
            "/accounts/signup/",
            {"email": self.email, "password1": self.password, "password2": self.password},
            follow=True,
        )

        user = get_user_model().objects.get(username=self.email)
        self.assertRedirects(response, "/accounts/login/")
        self.assertFalse(response.wsgi_request.user.is_authenticated)
        self.assertEqual(user.email, self.email)
        self.assertFalse(user.is_active)
        self.assertEqual(user.profile.enrollment_status, UserProfile.STATUS_PENDING)
        self.assertContains(response, "awaiting manual NTC enrollment review")

    def test_signup_rejects_mismatched_passwords(self):
        response = self.client.post(
            "/accounts/signup/",
            {
                "email": self.email,
                "password1": self.password,
                "password2": "DifferentPass!9284",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "We could not create your account")
        self.assertFalse(get_user_model().objects.filter(username=self.email).exists())

    def test_signup_requires_ntc_email(self):
        form = StudentSignupForm(
            data={
                "password1": self.password,
                "password2": self.password,
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_signup_form_has_no_username_or_registration_upload_fields(self):
        form = StudentSignupForm()

        self.assertEqual(set(form.fields), {"email", "password1", "password2"})

    def test_signup_rejects_non_ntc_email_addresses(self):
        for email in ("12345678@ntc.edu.ph", "123456789@example.com", "12345678a@ntc.edu.ph"):
            with self.subTest(email=email):
                form = StudentSignupForm(
                    data={
                        "email": email,
                        "password1": self.password,
                        "password2": self.password,
                    },
                )
                self.assertFalse(form.is_valid())
                self.assertIn("email", form.errors)

    def test_signup_rejects_duplicate_email_case_insensitively(self):
        get_user_model().objects.create_user(
            username=self.email,
            email=self.email,
            password=self.password,
        )
        form = StudentSignupForm(
            data={
                "email": self.email.upper(),
                "password1": self.password,
                "password2": self.password,
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_pending_student_cannot_log_in(self):
        student = get_user_model().objects.create_user(
            username=self.email,
            email=self.email,
            password=self.password,
            is_active=False,
        )
        student.profile.enrollment_status = UserProfile.STATUS_PENDING
        student.profile.save(update_fields=["enrollment_status"])

        response = self.client.post(
            "/accounts/login/",
            {"username": self.email, "password": self.password},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_authenticated)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_staff_can_verify_and_activate_student_account(self):
        user_model = get_user_model()
        staff = user_model.objects.create_superuser(
            username="moderator",
            email="moderator@example.com",
            password=self.password,
        )
        student = user_model.objects.create_user(
            username="pending-student",
            email=self.email,
            password=self.password,
            is_active=False,
        )
        student.profile.enrollment_status = UserProfile.STATUS_PENDING
        student.profile.save(update_fields=["enrollment_status"])
        self.client.force_login(staff)

        response = self.client.post(
            "/admin/core/userprofile/",
            {"action": "verify_enrollment", "_selected_action": [student.profile.pk]},
        )

        self.assertEqual(response.status_code, 302)
        student.refresh_from_db()
        student.profile.refresh_from_db()
        self.assertTrue(student.is_active)
        self.assertEqual(student.username, self.email)
        self.assertEqual(student.profile.enrollment_status, UserProfile.STATUS_VERIFIED)

        self.client.logout()
        login_response = self.client.post(
            "/accounts/login/",
            {"username": self.email, "password": self.password},
        )
        self.assertRedirects(login_response, "/")

    def test_admin_login_remains_username_based(self):
        get_user_model().objects.create_superuser(
            username="moderator",
            email="moderator@example.com",
            password=self.password,
        )

        response = self.client.post(
            "/admin/login/",
            {"username": "moderator", "password": self.password, "next": "/admin/"},
        )

        self.assertRedirects(response, "/admin/")

    def test_staff_cannot_verify_an_invalid_ntc_email(self):
        user_model = get_user_model()
        staff = user_model.objects.create_superuser(
            username="moderator",
            email="moderator@example.com",
            password=self.password,
        )
        student = user_model.objects.create_user(
            username="pending-student",
            email="student@example.com",
            password=self.password,
            is_active=False,
        )
        student.profile.enrollment_status = UserProfile.STATUS_PENDING
        student.profile.save(update_fields=["enrollment_status"])
        self.client.force_login(staff)

        response = self.client.post(
            "/admin/core/userprofile/",
            {"action": "verify_enrollment", "_selected_action": [student.profile.pk]},
            follow=True,
        )

        student.refresh_from_db()
        student.profile.refresh_from_db()
        self.assertFalse(student.is_active)
        self.assertEqual(student.profile.enrollment_status, UserProfile.STATUS_PENDING)
        self.assertContains(response, "Add a unique nine-digit @ntc.edu.ph email first")

    def test_staff_can_reject_and_deactivate_student_account(self):
        user_model = get_user_model()
        staff = user_model.objects.create_superuser(
            username="moderator",
            email="moderator@example.com",
            password=self.password,
        )
        student = user_model.objects.create_user(
            username=self.email,
            email=self.email,
            password=self.password,
            is_active=False,
        )
        student.profile.enrollment_status = UserProfile.STATUS_PENDING
        student.profile.save(update_fields=["enrollment_status"])
        self.client.force_login(staff)

        response = self.client.post(
            "/admin/core/userprofile/",
            {"action": "reject_enrollment", "_selected_action": [student.profile.pk]},
        )

        self.assertEqual(response.status_code, 302)
        student.refresh_from_db()
        student.profile.refresh_from_db()
        self.assertFalse(student.is_active)
        self.assertEqual(student.profile.enrollment_status, UserProfile.STATUS_REJECTED)


class GroupCreationTests(TestCase):
    DEFAULT_CATEGORIES = {
        "Music",
        "Arts",
        "Studying",
        "Sports & Fitness",
        "Tech & Coding",
        "Photography & Media",
        "Gaming & Esports",
        "Literature & Writing",
        "Languages & Culture",
        "Volunteering & Advocacy",
        "Board Exam & Licensure Prep",
        "Lifestyle & Wellness",
    }

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="student1", password="StrongPass!9284")
        self.client.force_login(self.user)

    def test_default_categories_appear_in_group_form(self):
        response = self.client.get("/groups/new/")
        choices = list(response.context["form"].fields["category"].choices)
        choices = {
            label
            for value, label in choices
            if value
        }

        self.assertTrue(self.DEFAULT_CATEGORIES.issubset(choices))
        self.assertEqual(list(response.context["form"].fields["category"].choices)[-1][1], "Create new category")

    def test_student_can_create_a_category_with_a_group(self):
        response = self.client.post(
            "/groups/new/",
            {
                "name": "Robotics Club",
                "category": "__new__",
                "new_category": "Technology",
                "description": "Build and program robots.",
                "visibility": "public",
                "cover_image": make_test_cover(),
            },
        )

        group = InterestGroup.objects.get(name="Robotics Club")
        self.addCleanup(group.cover_image.delete, save=False)
        self.assertRedirects(response, f"/groups/{group.pk}/")
        self.assertEqual(group.category.name, "Technology")
        self.assertEqual(group.category.status, Category.STATUS_PENDING)
        self.assertEqual(group.status, InterestGroup.STATUS_PENDING)
        self.assertEqual(group.visibility, InterestGroup.VISIBILITY_PUBLIC)
        self.assertTrue(group.cover_image.name.startswith("group_covers/"))
        self.assertTrue(Membership.objects.filter(user=self.user, group=group).exists())

    def test_new_category_must_be_approved_before_group_and_settings(self):
        response = self.client.post(
            "/groups/new/",
            {
                "name": "Robotics Club",
                "category": "__new__",
                "new_category": "Robotics",
                "description": "Build and program robots.",
                "visibility": "public",
            },
        )
        group = InterestGroup.objects.get(name="Robotics Club")
        category = group.category
        self.assertRedirects(response, reverse("group_detail", args=[group.pk]))
        self.assertEqual(group.status, InterestGroup.STATUS_PENDING)
        self.assertEqual(category.status, Category.STATUS_PENDING)
        self.assertEqual(self.client.get(reverse("group_settings", args=[group.pk])).status_code, 403)
        self.assertNotContains(self.client.get(reverse("group_list")), "Robotics Club")
        outsider = get_user_model().objects.create_user(
            username="outsider",
            password="StrongPass!9284",
        )
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(reverse("group_detail", args=[group.pk])).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("toggle_membership", args=[group.pk])).status_code,
            403,
        )

        admin_user = get_user_model().objects.create_superuser(
            username="reviewer",
            email="reviewer@example.com",
            password="StrongPass!9284",
        )
        self.client.force_login(admin_user)
        group_approval_url = reverse("admin:core_interestgroup_changelist")
        category_approval_url = reverse("admin:core_category_changelist")
        self.client.post(
            group_approval_url,
            {"action": "approve_groups", "_selected_action": [group.pk]},
        )
        group.refresh_from_db()
        self.assertEqual(group.status, InterestGroup.STATUS_PENDING)

        self.client.post(
            category_approval_url,
            {"action": "approve_categories", "_selected_action": [category.pk]},
        )
        category.refresh_from_db()
        group.refresh_from_db()
        self.assertEqual(category.status, Category.STATUS_APPROVED)
        self.assertEqual(group.status, InterestGroup.STATUS_PENDING)

        self.client.post(
            group_approval_url,
            {"action": "approve_groups", "_selected_action": [group.pk]},
        )
        group.refresh_from_db()
        self.assertEqual(group.status, InterestGroup.STATUS_APPROVED)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("group_settings", args=[group.pk])).status_code, 200)

    def test_rejecting_new_category_rejects_its_pending_group(self):
        self.client.post(
            "/groups/new/",
            {
                "name": "Robotics Club",
                "category": "__new__",
                "new_category": "Robotics",
                "description": "Build and program robots.",
                "visibility": "private",
            },
        )
        group = InterestGroup.objects.get(name="Robotics Club")
        admin_user = get_user_model().objects.create_superuser(
            username="reviewer",
            email="reviewer@example.com",
            password="StrongPass!9284",
        )
        self.client.force_login(admin_user)

        self.client.post(
            reverse("admin:core_category_changelist"),
            {"action": "reject_categories", "_selected_action": [group.category_id]},
        )

        group.refresh_from_db()
        group.category.refresh_from_db()
        self.assertEqual(group.category.status, Category.STATUS_REJECTED)
        self.assertEqual(group.status, InterestGroup.STATUS_REJECTED)

    def test_group_creation_requires_existing_or_new_category(self):
        response = self.client.post(
            "/groups/new/",
            {
                "name": "Robotics Club",
                "category": "",
                "new_category": "",
                "description": "Build and program robots.",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(InterestGroup.objects.filter(name="Robotics Club").exists())
        self.assertFalse(Category.objects.filter(name="Robotics").exists())

    def test_group_with_existing_category_also_waits_for_staff_approval(self):
        response = self.client.post(
            "/groups/new/",
            {
                "name": "Robotics Club",
                "category": str(Category.objects.get(name="Tech & Coding").pk),
                "description": "Build and program robots.",
                "visibility": "public",
            },
        )
        group = InterestGroup.objects.get(name="Robotics Club")

        self.assertRedirects(response, reverse("group_detail", args=[group.pk]))
        self.assertEqual(group.status, InterestGroup.STATUS_PENDING)
        self.assertEqual(group.category.status, Category.STATUS_APPROVED)
        self.assertContains(
            self.client.get(reverse("group_detail", args=[group.pk])),
            "Waiting for administrator approval",
        )


class CsrfFailureTests(TestCase):
    def test_invalid_csrf_token_shows_recovery_page(self):
        client = self.client_class(enforce_csrf_checks=True)
        client.get("/accounts/login/")

        response = client.post(
            "/accounts/login/",
            {
                "username": "123456789@ntc.edu.ph",
                "password": "StrongPass!9284",
                "csrfmiddlewaretoken": "stale-token",
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "This form needs refreshing", status_code=403)

    def test_current_csrf_token_is_accepted(self):
        client = self.client_class(enforce_csrf_checks=True)
        client.get("/accounts/login/")
        csrf_token = client.cookies["csrftoken"].value

        response = client.post(
            "/accounts/login/",
            {"username": "123456789@ntc.edu.ph", "password": "wrong-password"},
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "This form needs refreshing")


class GroupFeedTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.author = user_model.objects.create_user(username="author", password="StrongPass!9284")
        self.member = user_model.objects.create_user(username="member", password="StrongPass!9284")
        self.nonmember = user_model.objects.create_user(username="outsider", password="StrongPass!9284")
        category = Category.objects.get(name="Music")
        self.group = InterestGroup.objects.create(
            name="Campus Music",
            category=category,
            description="Music group updates.",
            creator=self.author,
        )
        Membership.objects.create(user=self.author, group=self.group)
        Membership.objects.create(user=self.member, group=self.group)

    def tearDown(self):
        for attachment in PostMedia.objects.all():
            attachment.file.delete(save=False)
        super().tearDown()

    def test_member_submits_pending_post_and_only_author_sees_it(self):
        self.client.force_login(self.member)
        response = self.client.post(
            f"/groups/{self.group.pk}/posts/",
            {"content": "Rehearsal is Friday."},
        )

        post = GroupPost.objects.get(group=self.group)
        self.assertRedirects(response, f"/groups/{self.group.pk}/")
        self.assertEqual(post.author, self.member)
        self.assertEqual(post.status, GroupPost.STATUS_PENDING)
        self.client.force_login(self.author)
        self.assertNotContains(self.client.get(f"/groups/{self.group.pk}/"), "Rehearsal is Friday.")

        self.client.force_login(self.member)
        self.assertContains(self.client.get(f"/groups/{self.group.pk}/"), "Rehearsal is Friday.")

    def test_post_composer_encodes_file_uploads(self):
        self.client.force_login(self.member)

        response = self.client.get(reverse("group_detail", args=[self.group.pk]))

        self.assertContains(response, 'enctype="multipart/form-data"')

    def test_member_can_submit_a_post_with_multiple_private_media_attachments(self):
        self.client.force_login(self.member)

        response = self.client.post(
            f"/groups/{self.group.pk}/posts/",
            {
                "content": "Photos from rehearsal",
                "media_files": [make_test_cover("rehearsal.png"), make_test_mp4()],
            },
        )

        post = GroupPost.objects.get(group=self.group)
        attachments = list(post.media.order_by("media_type"))
        self.assertRedirects(response, f"/groups/{self.group.pk}/")
        self.assertEqual(len(attachments), 2)
        self.assertEqual({attachment.media_type for attachment in attachments}, {"image", "video"})
        self.assertTrue(all("private_post_media" in attachment.file.path for attachment in attachments))
        self.assertEqual(post.status, GroupPost.STATUS_PENDING)

    def test_ajax_post_submission_saves_and_renders_media_attachments(self):
        self.client.force_login(self.member)

        response = self.client.post(
            reverse("create_group_post", args=[self.group.pk]),
            {
                "content": "Post with photos and video",
                "media_files": [make_test_cover("ajax-photo.png"), make_test_mp4()],
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            HTTP_ACCEPT="application/json",
        )

        post = GroupPost.objects.get(content="Post with photos and video")
        attachments = list(post.media.all())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(attachments), 2)
        self.assertEqual({attachment.media_type for attachment in attachments}, {"image", "video"})
        self.assertIn(f"/post-media/{attachments[0].pk}/", response.json()["html"])
        self.assertIn(f"/post-media/{attachments[1].pk}/", response.json()["html"])

    def test_media_form_rejects_unsupported_and_excess_attachments(self):
        unsupported = SimpleUploadedFile("script.html", b"<h1>not media</h1>", content_type="text/html")
        invalid_form = GroupPostForm(
            data={"content": "Post"},
            files=MultiValueDict({"media_files": [unsupported]}),
        )
        self.assertFalse(invalid_form.is_valid())
        self.assertIn("media_files", invalid_form.errors)

        too_many_form = GroupPostForm(
            data={"content": "Post"},
            files=MultiValueDict(
                {"media_files": [make_test_cover(f"photo-{index}.png") for index in range(5)]}
            ),
        )
        self.assertFalse(too_many_form.is_valid())
        self.assertIn("no more than 4 files", str(too_many_form.errors["media_files"]))

        oversized = SimpleUploadedFile(
            "large.png",
            b"\x00" * (20 * 1024 * 1024 + 1),
            content_type="image/png",
        )
        oversized_form = GroupPostForm(
            data={"content": "Post"},
            files=MultiValueDict({"media_files": [oversized]}),
        )
        self.assertFalse(oversized_form.is_valid())
        self.assertIn("no larger than 20 MB", str(oversized_form.errors["media_files"]))

    def test_private_post_media_requires_group_access(self):
        post = GroupPost.objects.create(
            group=self.group,
            author=self.author,
            content="Private photo",
            status=GroupPost.STATUS_APPROVED,
        )
        attachment = PostMedia.objects.create(
            post=post,
            file=make_test_cover("private.png"),
            media_type=PostMedia.TYPE_IMAGE,
            mime_type="image/png",
        )
        self.client.force_login(self.nonmember)

        response = self.client.get(reverse("post_media_file", args=[attachment.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get(f"/media/{attachment.file.name}").status_code, 404)

        self.group.visibility = InterestGroup.VISIBILITY_PUBLIC
        self.group.save(update_fields=["visibility"])
        public_response = self.client.get(reverse("post_media_file", args=[attachment.pk]))
        self.assertEqual(public_response.status_code, 200)
        self.assertEqual(public_response["Content-Type"], "image/png")
        public_response.close()

    def test_pending_private_post_media_is_hidden_if_author_loses_membership(self):
        post = GroupPost.objects.create(
            group=self.group,
            author=self.member,
            content="Pending photo",
        )
        attachment = PostMedia.objects.create(
            post=post,
            file=make_test_cover("pending-private.png"),
            media_type=PostMedia.TYPE_IMAGE,
            mime_type="image/png",
        )
        Membership.objects.filter(user=self.member, group=self.group).delete()
        self.client.force_login(self.member)

        response = self.client.get(reverse("post_media_file", args=[attachment.pk]))

        self.assertEqual(response.status_code, 403)

    def test_nonmember_cannot_submit_post(self):
        self.client.force_login(self.nonmember)
        response = self.client.post(
            f"/groups/{self.group.pk}/posts/",
            {"content": "I am not a member."},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(GroupPost.objects.filter(content="I am not a member.").exists())

    def test_member_can_comment_and_toggle_like_on_approved_post(self):
        post = GroupPost.objects.create(
            group=self.group,
            author=self.author,
            content="Approved update.",
            status=GroupPost.STATUS_APPROVED,
        )
        self.client.force_login(self.member)

        comment_response = self.client.post(
            f"/posts/{post.pk}/comments/",
            {"content": "Sounds great!"},
        )
        self.assertRedirects(comment_response, f"/groups/{self.group.pk}/")
        self.assertTrue(PostComment.objects.filter(post=post, author=self.member).exists())
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.author,
                message__contains="New comment",
            ).exists()
        )

        self.client.post(f"/posts/{post.pk}/like/")
        self.assertTrue(PostReaction.objects.filter(post=post, user=self.member).exists())
        self.assertEqual(Notification.objects.filter(recipient=self.author).count(), 2)
        self.client.post(f"/posts/{post.pk}/like/")
        self.assertFalse(PostReaction.objects.filter(post=post, user=self.member).exists())
        self.assertEqual(Notification.objects.filter(recipient=self.author).count(), 2)

    def test_reactions_work_on_posts_comments_and_replies_and_replies_cannot_nest(self):
        post = GroupPost.objects.create(
            group=self.group,
            author=self.author,
            content="Approved update.",
            status=GroupPost.STATUS_APPROVED,
        )
        comment = PostComment.objects.create(post=post, author=self.author, content="Root comment.")
        self.client.force_login(self.member)

        self.client.post(f"/posts/{post.pk}/like/", {"reaction": "love"})
        self.client.post(f"/posts/{post.pk}/like/", {"reaction": "haha"})
        post_reaction = PostReaction.objects.get(post=post, user=self.member)
        self.assertEqual(post_reaction.reaction, "haha")

        self.client.post(f"/comments/{comment.pk}/react/", {"reaction": "wow"})
        reply_response = self.client.post(
            f"/posts/{post.pk}/comments/",
            {"content": "A reply.", "parent_id": str(comment.pk)},
        )
        reply = PostComment.objects.get(post=post, parent=comment)
        self.client.post(f"/comments/{reply.pk}/react/", {"reaction": "love"})
        nested_reply_response = self.client.post(
            f"/posts/{post.pk}/comments/",
            {"content": "Too deep.", "parent_id": str(reply.pk)},
        )

        self.assertRedirects(reply_response, f"/groups/{self.group.pk}/")
        self.assertEqual(nested_reply_response.status_code, 404)
        self.assertEqual(PostReaction.objects.filter(user=self.member).count(), 3)
        self.assertEqual(
            PostReaction.objects.get(comment=comment, user=self.member).reaction,
            "wow",
        )
        self.assertEqual(
            PostReaction.objects.get(comment=reply, user=self.member).reaction,
            "love",
        )
        self.assertFalse(PostComment.objects.filter(content="Too deep.").exists())

    def test_ajax_reactions_return_updated_state_without_a_redirect(self):
        post = GroupPost.objects.create(
            group=self.group,
            author=self.author,
            content="Approved update.",
            status=GroupPost.STATUS_APPROVED,
        )
        comment = PostComment.objects.create(post=post, author=self.author, content="Root comment.")
        self.client.force_login(self.member)
        ajax_headers = {
            "HTTP_X_REQUESTED_WITH": "XMLHttpRequest",
            "HTTP_ACCEPT": "application/json",
        }

        post_response = self.client.post(
            reverse("toggle_post_reaction", args=[post.pk]),
            {"reaction": "love"},
            **ajax_headers,
        )
        comment_response = self.client.post(
            reverse("toggle_comment_reaction", args=[comment.pk]),
            {"reaction": "wow"},
            **ajax_headers,
        )
        invalid_response = self.client.post(
            reverse("toggle_post_reaction", args=[post.pk]),
            {"reaction": "invalid"},
            **ajax_headers,
        )

        self.assertEqual(post_response.status_code, 200)
        self.assertEqual(post_response.json(), {
            "reaction": "love",
            "reaction_label": "Love",
            "reaction_emoji": "❤️",
            "count": 1,
        })
        self.assertEqual(comment_response.status_code, 200)
        self.assertEqual(comment_response.json()["reaction"], "wow")
        self.assertEqual(comment_response.json()["count"], 1)
        self.assertEqual(invalid_response.status_code, 400)
        self.assertEqual(invalid_response.json()["error"], "Invalid reaction.")

    def test_ajax_post_comment_and_reply_return_rendered_fragments(self):
        self.client.force_login(self.member)
        ajax_headers = {
            "HTTP_X_REQUESTED_WITH": "XMLHttpRequest",
            "HTTP_ACCEPT": "application/json",
        }

        post_response = self.client.post(
            reverse("create_group_post", args=[self.group.pk]),
            {"content": "Posted without reloading."},
            **ajax_headers,
        )
        post = GroupPost.objects.get(content="Posted without reloading.")
        approved_post = GroupPost.objects.create(
            group=self.group,
            author=self.author,
            content="Approved update.",
            status=GroupPost.STATUS_APPROVED,
        )
        comment_response = self.client.post(
            reverse("create_post_comment", args=[approved_post.pk]),
            {"content": "Comment without reloading."},
            **ajax_headers,
        )
        comment = PostComment.objects.get(post=approved_post, author=self.member)
        reply_response = self.client.post(
            reverse("create_post_comment", args=[approved_post.pk]),
            {"content": "Reply without reloading.", "parent_id": str(comment.pk)},
            **ajax_headers,
        )

        self.assertEqual(post_response.status_code, 200)
        self.assertIn("Posted without reloading.", post_response.json()["html"])
        self.assertIn("pending-post", post_response.json()["html"])
        self.assertEqual(post.status, GroupPost.STATUS_PENDING)
        self.assertEqual(comment_response.status_code, 200)
        self.assertEqual(comment_response.json()["kind"], "comment")
        self.assertIn("data-replies-for", comment_response.json()["html"])
        self.assertEqual(reply_response.status_code, 200)
        self.assertEqual(reply_response.json()["kind"], "reply")
        self.assertIn("Reply without reloading.", reply_response.json()["html"])

    def test_nonmember_cannot_comment_or_like(self):
        post = GroupPost.objects.create(
            group=self.group,
            author=self.author,
            content="Approved update.",
            status=GroupPost.STATUS_APPROVED,
        )
        self.client.force_login(self.nonmember)

        comment_response = self.client.post(
            f"/posts/{post.pk}/comments/",
            {"content": "Not a member."},
        )
        reaction_response = self.client.post(f"/posts/{post.pk}/like/")

        self.assertEqual(comment_response.status_code, 403)
        self.assertEqual(reaction_response.status_code, 403)
        self.assertFalse(PostComment.objects.filter(post=post).exists())
        self.assertFalse(PostReaction.objects.filter(post=post).exists())

    def test_django_admin_can_approve_pending_posts(self):
        post = GroupPost.objects.create(
            group=self.group,
            author=self.author,
            content="Waiting for approval.",
        )
        admin_user = get_user_model().objects.create_superuser(
            username="moderator",
            email="moderator@example.com",
            password="StrongPass!9284",
        )
        self.client.force_login(admin_user)

        response = self.client.post(
            "/admin/core/grouppost/",
            {"action": "approve_posts", "_selected_action": [post.pk]},
        )

        post.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(post.status, GroupPost.STATUS_APPROVED)
        self.assertTrue(Notification.objects.filter(recipient=self.author, message__contains="approved").exists())

    def test_admin_cannot_add_posts_without_a_group_member_author(self):
        admin_user = get_user_model().objects.create_superuser(
            username="moderator",
            email="moderator@example.com",
            password="StrongPass!9284",
        )
        self.client.force_login(admin_user)

        add_response = self.client.get("/admin/core/grouppost/add/")
        list_response = self.client.get("/admin/core/grouppost/")

        self.assertEqual(add_response.status_code, 403)
        self.assertNotContains(list_response, "Add group post")


class CommunityFeatureTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(username="owner", password="StrongPass!9284")
        self.member = user_model.objects.create_user(username="member", password="StrongPass!9284")
        self.outsider = user_model.objects.create_user(username="outsider", password="StrongPass!9284")
        self.group = InterestGroup.objects.create(
            name="Campus Robotics",
            category=Category.objects.get(name="Tech & Coding"),
            description="Build campus robotics projects.",
            creator=self.owner,
        )
        Membership.objects.create(user=self.owner, group=self.group)
        Membership.objects.create(user=self.member, group=self.group)

    def test_public_group_content_is_visible_to_nonmembers(self):
        self.group.visibility = InterestGroup.VISIBILITY_PUBLIC
        self.group.save(update_fields=["visibility"])
        self.owner.profile.display_name = "Group Owner"
        self.owner.profile.save(update_fields=["display_name"])
        post = GroupPost.objects.create(
            group=self.group,
            author=self.owner,
            content="Public group announcement.",
            status=GroupPost.STATUS_APPROVED,
        )
        PostComment.objects.create(post=post, author=self.owner, content="Public group comment.")
        GroupEvent.objects.create(
            group=self.group,
            creator=self.owner,
            title="Public group meetup",
            starts_at=timezone.now() + timedelta(days=1),
            location="Campus hall",
        )
        self.client.force_login(self.outsider)

        response = self.client.get(reverse("group_detail", args=[self.group.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Public group announcement.")
        self.assertContains(response, "Public group comment.")
        self.assertContains(response, "Public group meetup")
        self.assertContains(response, "Build campus robotics projects.")
        self.assertContains(response, "Group Owner")
        self.assertFalse(response.context["is_member"])
        self.assertTrue(response.context["can_view_group_content"])
        self.assertNotContains(response, "Share something with the group")

        listing_response = self.client.get(reverse("group_list"))
        self.assertContains(listing_response, "Build campus robotics projects.")
        self.assertNotContains(listing_response, "Join this private group to see its community.")

        comment_response = self.client.post(
            reverse("create_post_comment", args=[post.pk]),
            {"content": "I am not a member."},
        )
        reaction_response = self.client.post(reverse("toggle_post_reaction", args=[post.pk]))
        self.assertEqual(comment_response.status_code, 403)
        self.assertEqual(reaction_response.status_code, 403)
        self.assertFalse(PostComment.objects.filter(post=post, content="I am not a member.").exists())
        self.assertFalse(PostReaction.objects.filter(post=post, user=self.outsider).exists())

    def test_private_group_nonmember_cannot_preview_content_or_members(self):
        post = GroupPost.objects.create(
            group=self.group,
            author=self.owner,
            content="Private group announcement.",
            status=GroupPost.STATUS_APPROVED,
        )
        PostComment.objects.create(post=post, author=self.owner, content="Private group comment.")
        GroupEvent.objects.create(
            group=self.group,
            creator=self.owner,
            title="Private group meetup",
            starts_at=timezone.now() + timedelta(days=1),
            location="Campus hall",
        )
        self.client.force_login(self.outsider)

        response = self.client.get(reverse("group_detail", args=[self.group.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This is a private group")
        self.assertNotContains(response, "Build campus robotics projects.")
        self.assertNotContains(response, "Private group announcement.")
        self.assertNotContains(response, "Private group comment.")
        self.assertNotContains(response, "Private group meetup")
        self.assertNotContains(response, "Members")
        self.assertFalse(response.context["can_view_group_content"])

        listing_response = self.client.get(reverse("group_list"))
        self.assertContains(listing_response, "Join this private group to see its community.")
        self.assertNotContains(listing_response, "Build campus robotics projects.")

    def test_group_search_filters_and_sorts_results(self):
        InterestGroup.objects.create(
            name="Campus Music",
            category=Category.objects.get(name="Music"),
            description="Campus rehearsals.",
            creator=self.owner,
        )
        self.client.force_login(self.member)

        response = self.client.get("/", {"q": "robotics", "sort": "name"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["groups"]), [self.group])
        popular_response = self.client.get("/", {"sort": "popular"})
        self.assertEqual(popular_response.context["groups"][0], self.group)

    def test_membership_requests_can_be_approved_by_group_owner(self):
        self.client.force_login(self.owner)
        settings_response = self.client.post(
            reverse("group_settings", args=[self.group.pk]),
            {
                "name": self.group.name,
                "category": self.group.category_id,
                "description": self.group.description,
                "visibility": self.group.visibility,
                "membership_approval_required": "on",
            },
        )
        self.group.refresh_from_db()
        self.assertRedirects(settings_response, reverse("group_settings", args=[self.group.pk]))
        self.assertTrue(self.group.membership_approval_required)

        self.client.force_login(self.outsider)

        join_response = self.client.post(reverse("toggle_membership", args=[self.group.pk]))
        membership = Membership.objects.get(user=self.outsider, group=self.group)

        self.assertRedirects(join_response, reverse("group_detail", args=[self.group.pk]))
        self.assertEqual(membership.status, Membership.STATUS_PENDING)
        self.assertTrue(Notification.objects.filter(recipient=self.owner, message__contains="requested to join").exists())

        self.client.force_login(self.owner)
        management_page = self.client.get(reverse("group_detail", args=[self.group.pk]))
        self.assertEqual(management_page.status_code, 200)
        self.assertContains(management_page, "Membership requests")
        self.assertIn(membership, management_page.context["pending_memberships"])
        approval_response = self.client.post(
            reverse(
                "review_membership",
                args=[self.group.pk, membership.pk, "approve"],
            )
        )

        membership.refresh_from_db()
        self.assertRedirects(approval_response, reverse("group_detail", args=[self.group.pk]))
        self.assertEqual(membership.status, Membership.STATUS_APPROVED)
        self.assertTrue(Notification.objects.filter(recipient=self.outsider, message__contains="approved").exists())

    def test_group_settings_and_cover_share_a_fourteen_day_cooldown(self):
        self.client.force_login(self.owner)
        settings_url = reverse("group_settings", args=[self.group.pk])
        first_response = self.client.post(
            settings_url,
            {
                "name": self.group.name,
                "category": self.group.category_id,
                "description": self.group.description,
                "visibility": self.group.visibility,
                "cover_image": make_test_cover(),
            },
        )
        self.group.refresh_from_db()
        self.addCleanup(self.group.cover_image.delete, save=False)
        first_change_at = self.group.settings_last_changed_at

        self.assertRedirects(first_response, settings_url)
        self.assertIsNotNone(first_change_at)
        self.assertTrue(self.group.cover_image.name.startswith("group_covers/"))

        blocked_response = self.client.post(
            settings_url,
            {
                "name": self.group.name,
                "category": self.group.category_id,
                "description": "A change during cooldown.",
                "visibility": self.group.visibility,
            },
        )
        self.group.refresh_from_db()
        self.assertEqual(blocked_response.status_code, 200)
        self.assertContains(blocked_response, "14-day cooldown")
        self.assertEqual(self.group.description, "Build campus robotics projects.")
        self.assertEqual(self.group.settings_last_changed_at, first_change_at)

        self.group.settings_last_changed_at = timezone.now() - timedelta(days=14)
        self.group.save(update_fields=["settings_last_changed_at"])
        available_response = self.client.post(
            settings_url,
            {
                "name": self.group.name,
                "category": self.group.category_id,
                "description": "Updated after cooldown.",
                "visibility": self.group.visibility,
            },
        )
        self.group.refresh_from_db()
        self.assertRedirects(available_response, settings_url)
        self.assertEqual(self.group.description, "Updated after cooldown.")
        self.assertGreater(self.group.settings_last_changed_at, first_change_at)

    def test_open_group_still_allows_immediate_membership(self):
        self.client.force_login(self.outsider)

        response = self.client.post(reverse("toggle_membership", args=[self.group.pk]))

        self.assertRedirects(response, reverse("group_detail", args=[self.group.pk]))
        self.assertEqual(
            Membership.objects.get(user=self.outsider, group=self.group).status,
            Membership.STATUS_APPROVED,
        )

    def test_owner_can_appoint_moderator_who_can_pin_posts(self):
        post = GroupPost.objects.create(
            group=self.group,
            author=self.owner,
            content="Robotics meeting this week.",
            status=GroupPost.STATUS_APPROVED,
        )
        self.client.force_login(self.owner)

        add_response = self.client.post(
            reverse("add_group_moderator", args=[self.group.pk]),
            {"user": self.member.pk},
        )

        self.assertRedirects(add_response, reverse("group_detail", args=[self.group.pk]))
        self.assertTrue(GroupModerator.objects.filter(group=self.group, user=self.member).exists())
        self.assertTrue(
            Notification.objects.filter(recipient=self.member, message__contains="moderator").exists()
        )

        self.client.force_login(self.outsider)
        forbidden_response = self.client.post(reverse("toggle_post_pin", args=[post.pk]))
        self.assertEqual(forbidden_response.status_code, 403)

        self.client.force_login(self.member)
        pin_response = self.client.post(reverse("toggle_post_pin", args=[post.pk]))

        post.refresh_from_db()
        self.assertRedirects(pin_response, reverse("group_detail", args=[self.group.pk]))
        self.assertTrue(post.is_pinned)
        self.assertContains(self.client.get(reverse("group_detail", args=[self.group.pk])), "Pinned")

    def test_group_owner_can_create_event_members_rsvp_and_receive_notifications(self):
        self.client.force_login(self.owner)
        event_time = timezone.localtime(timezone.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
        form_response = self.client.get(reverse("create_group_event", args=[self.group.pk]))
        self.assertEqual(form_response.status_code, 200)

        response = self.client.post(
            reverse("create_group_event", args=[self.group.pk]),
            {
                "title": "Robotics workshop",
                "description": "Bring your prototype.",
                "starts_at": event_time,
                "location": "Engineering lab",
            },
        )

        event = GroupEvent.objects.get(group=self.group)
        self.assertRedirects(response, reverse("group_detail", args=[self.group.pk]))
        self.assertTrue(
            Notification.objects.filter(recipient=self.member, message__contains="Robotics workshop").exists()
        )

        self.client.force_login(self.outsider)
        forbidden_response = self.client.post(reverse("toggle_event_rsvp", args=[event.pk]))
        self.assertEqual(forbidden_response.status_code, 403)

        self.client.force_login(self.member)
        notification_list_response = self.client.get(reverse("notification_list"))
        self.assertEqual(notification_list_response.status_code, 200)
        rsvp_response = self.client.post(reverse("toggle_event_rsvp", args=[event.pk]))

        self.assertRedirects(rsvp_response, reverse("group_detail", args=[self.group.pk]))
        self.assertTrue(EventRSVP.objects.filter(event=event, user=self.member).exists())
        self.assertTrue(
            Notification.objects.filter(recipient=self.owner, message__contains="attending").exists()
        )
        self.assertContains(self.client.get(reverse("group_detail", args=[self.group.pk])), "Robotics workshop")

    def test_members_can_report_content_and_staff_can_hide_it(self):
        post = GroupPost.objects.create(
            group=self.group,
            author=self.owner,
            content="Reported announcement.",
            status=GroupPost.STATUS_APPROVED,
            is_pinned=True,
        )
        comment = PostComment.objects.create(
            post=post,
            author=self.owner,
            content="Reported comment.",
        )
        self.client.force_login(self.member)
        post_report_form = self.client.get(reverse("report_post", args=[post.pk]))
        comment_report_form = self.client.get(reverse("report_comment", args=[comment.pk]))
        self.assertEqual(post_report_form.status_code, 200)
        self.assertEqual(comment_report_form.status_code, 200)

        post_report_response = self.client.post(
            reverse("report_post", args=[post.pk]),
            {"reason": ContentReport.REASON_SPAM, "details": "Unwanted promotional content."},
        )
        comment_report_response = self.client.post(
            reverse("report_comment", args=[comment.pk]),
            {"reason": ContentReport.REASON_HARASSMENT, "details": "Please review this comment."},
        )
        reports = list(ContentReport.objects.filter(reporter=self.member))

        self.assertRedirects(post_report_response, reverse("group_detail", args=[self.group.pk]))
        self.assertRedirects(comment_report_response, reverse("group_detail", args=[self.group.pk]))
        self.assertEqual(len(reports), 2)

        staff = get_user_model().objects.create_superuser(
            username="moderator",
            email="moderator@example.com",
            password="StrongPass!9284",
        )
        self.client.force_login(staff)
        hide_response = self.client.post(
            "/admin/core/contentreport/",
            {"action": "hide_reported_content", "_selected_action": [report.pk for report in reports]},
        )

        post.refresh_from_db()
        comment.refresh_from_db()
        self.assertEqual(hide_response.status_code, 302)
        self.assertEqual(post.status, GroupPost.STATUS_REJECTED)
        self.assertFalse(post.is_pinned)
        self.assertTrue(comment.is_hidden)
        self.assertFalse(ContentReport.objects.filter(status=ContentReport.STATUS_PENDING).exists())

    def test_opening_notification_marks_it_read_and_redirects_safely(self):
        notification = Notification.objects.create(
            recipient=self.member,
            message="A group update is available.",
            target_url=reverse("group_detail", args=[self.group.pk]),
        )
        self.client.force_login(self.member)

        response = self.client.get(reverse("open_notification", args=[notification.pk]))

        notification.refresh_from_db()
        self.assertRedirects(response, reverse("group_detail", args=[self.group.pk]))
        self.assertIsNotNone(notification.read_at)
