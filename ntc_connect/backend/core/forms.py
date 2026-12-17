from pathlib import Path

from PIL import Image, UnidentifiedImageError
from django import forms
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.db.models import Q
from django.utils import timezone

from .models import (
    Category,
    ContentReport,
    GroupEvent,
    GroupModerator,
    GroupPost,
    InterestGroup,
    Membership,
    PostComment,
    UserProfile,
    is_valid_ntc_email,
)


class StudentSignupForm(UserCreationForm):
    email = forms.EmailField(
        label="NTC student email",
        help_text="Use your nine-digit NTC email address, such as 123456789@ntc.edu.ph.",
    )
    field_order = ["email", "password1", "password2"]

    class Meta(UserCreationForm.Meta):
        fields = ("email",)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if not is_valid_ntc_email(email):
            raise forms.ValidationError("Enter your nine-digit NTC email address ending in @ntc.edu.ph.")

        self.instance.username = email
        self.instance.email = email
        user_model = get_user_model()
        if user_model.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).exists():
            raise forms.ValidationError("An account with this NTC email already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data["email"]
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
        return user


class StudentAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(label="NTC student email", max_length=254)

    def clean_username(self):
        return self.cleaned_data["username"].strip().lower()


NEW_CATEGORY_VALUE = "__new__"
MAX_GROUP_COVER_SIZE = 5 * 1024 * 1024


class CategoryChoiceField(forms.ModelChoiceField):
    def to_python(self, value):
        if value == NEW_CATEGORY_VALUE:
            return None
        return super().to_python(value)


class InterestGroupForm(forms.ModelForm):
    category = CategoryChoiceField(
        queryset=Category.objects.filter(status=Category.STATUS_APPROVED),
        required=False,
        label="Category",
    )
    new_category = forms.CharField(
        max_length=80,
        required=False,
        label="New category name",
    )

    class Meta:
        model = InterestGroup
        fields = [
            "name",
            "category",
            "description",
            "visibility",
            "membership_approval_required",
            "cover_image",
        ]
        widgets = {
            "visibility": forms.RadioSelect,
            "cover_image": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        categories = Category.objects.filter(status=Category.STATUS_APPROVED)
        self.fields["category"].queryset = categories
        self.fields["category"].choices = [
            ("", "Select a category"),
            *((str(category.pk), category.name) for category in categories),
            (NEW_CATEGORY_VALUE, "Create new category"),
        ]
        self.order_fields(
            [
                "name",
                "category",
                "new_category",
                "description",
                "visibility",
                "membership_approval_required",
                "cover_image",
            ]
        )

    def clean_cover_image(self):
        cover_image = self.cleaned_data.get("cover_image")
        if cover_image and cover_image.size > MAX_GROUP_COVER_SIZE:
            raise forms.ValidationError("Choose a cover image smaller than 5 MB.")
        return cover_image

    def clean(self):
        cleaned_data = super().clean()
        category = cleaned_data.get("category")
        new_category = cleaned_data.get("new_category", "").strip()
        selected_category = self.data.get(self.add_prefix("category"), "")

        if selected_category == NEW_CATEGORY_VALUE:
            cleaned_data["category"] = None
            if not new_category:
                self.add_error("new_category", "Enter a name for the new category.")
            elif Category.objects.filter(name__iexact=new_category).exists():
                self.add_error(
                    "new_category",
                    "That category already exists or is awaiting review. Select it from the list if available.",
                )
        elif category and new_category:
            self.add_error("new_category", "Choose an existing category or create a new one, not both.")
        elif not category and not new_category:
            self.add_error("category", "Choose an existing category or enter a new category.")
        elif not category and new_category:
            self.add_error("category", "Select “Create new category” before entering a category name.")
        return cleaned_data


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        return [forms.FileField.clean(self, upload, initial) for upload in files]


class GroupPostForm(forms.ModelForm):
    MAX_MEDIA_FILES = 4
    MAX_FILE_SIZE = 20 * 1024 * 1024
    IMAGE_FORMATS = {
        ".jpg": ("JPEG", "image/jpeg"),
        ".jpeg": ("JPEG", "image/jpeg"),
        ".png": ("PNG", "image/png"),
        ".webp": ("WEBP", "image/webp"),
    }
    VIDEO_FORMATS = {
        ".mp4": "video/mp4",
        ".webm": "video/webm",
    }

    media_files = MultipleFileField(
        required=False,
        widget=MultipleFileInput(
            attrs={"accept": "image/jpeg,image/png,image/webp,video/mp4,video/webm"}
        ),
        label="Photos or videos",
    )

    class Meta:
        model = GroupPost
        fields = ["content"]
        widgets = {
            "content": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "Share an update with your group...",
                    "maxlength": 3000,
                    "data-emoji-target": True,
                }
            ),
        }

    def clean_media_files(self):
        files = self.cleaned_data.get("media_files", [])
        if len(files) > self.MAX_MEDIA_FILES:
            raise ValidationError(f"Attach no more than {self.MAX_MEDIA_FILES} files to a post.")

        validated_files = []
        for upload in files:
            if upload.size > self.MAX_FILE_SIZE:
                raise ValidationError(f"Each photo or video must be no larger than 20 MB.")
            if upload.size == 0:
                raise ValidationError("Empty files cannot be attached.")

            extension = Path(upload.name).suffix.lower()
            if extension in self.IMAGE_FORMATS:
                expected_format, mime_type = self.IMAGE_FORMATS[extension]
                try:
                    with Image.open(upload) as image:
                        actual_format = image.format
                        image.verify()
                except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
                    raise ValidationError(f"{upload.name} is not a valid image.") from error
                if actual_format != expected_format:
                    raise ValidationError(f"{upload.name} does not match its image file extension.")
                media_type = "image"
            elif extension in self.VIDEO_FORMATS:
                mime_type = self.VIDEO_FORMATS[extension]
                upload.seek(0)
                signature = upload.read(12)
                upload.seek(0)
                if extension == ".mp4" and (len(signature) < 8 or signature[4:8] != b"ftyp"):
                    raise ValidationError(f"{upload.name} is not a valid MP4 file.")
                if extension == ".webm" and not signature.startswith(b"\x1a\x45\xdf\xa3"):
                    raise ValidationError(f"{upload.name} is not a valid WebM file.")
                media_type = "video"
            else:
                raise ValidationError("Use JPEG, PNG, or WebP photos, or MP4 or WebM videos.")

            upload.seek(0)
            validated_files.append(
                {"file": upload, "media_type": media_type, "mime_type": mime_type}
            )
        return validated_files

    def clean(self):
        cleaned_data = super().clean()
        content = (cleaned_data.get("content") or "").strip()
        media_files = cleaned_data.get("media_files") or []
        if not content and not media_files and "media_files" not in self.errors:
            self.add_error("content", "Write a post or attach at least one photo or video.")
        return cleaned_data


class PostCommentForm(forms.ModelForm):
    class Meta:
        model = PostComment
        fields = ["content"]
        widgets = {
            "content": forms.Textarea(
                attrs={
                    "rows": 2,
                    "placeholder": "Write a comment...",
                    "maxlength": 1000,
                }
            ),
        }


class GroupEventForm(forms.ModelForm):
    starts_at = forms.DateTimeField(
        label="Date and time",
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local"},
            format="%Y-%m-%dT%H:%M",
        ),
    )

    class Meta:
        model = GroupEvent
        fields = ["title", "description", "starts_at", "location"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
        }

    def clean_starts_at(self):
        starts_at = self.cleaned_data["starts_at"]
        if starts_at <= timezone.now():
            raise forms.ValidationError("Choose a future date and time.")
        return starts_at


class GroupSettingsForm(forms.ModelForm):
    class Meta:
        model = InterestGroup
        fields = [
            "name",
            "category",
            "description",
            "visibility",
            "membership_approval_required",
            "cover_image",
        ]
        widgets = {
            "visibility": forms.RadioSelect,
            "description": forms.Textarea(attrs={"rows": 4}),
            "cover_image": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(status=Category.STATUS_APPROVED)

    def clean_cover_image(self):
        cover_image = self.cleaned_data.get("cover_image")
        if cover_image and cover_image.size > MAX_GROUP_COVER_SIZE:
            raise forms.ValidationError("Choose a cover image smaller than 5 MB.")
        return cover_image


class GroupModeratorForm(forms.Form):
    user = forms.ModelChoiceField(queryset=get_user_model().objects.none(), label="Group member")

    def __init__(self, *args, group, **kwargs):
        super().__init__(*args, **kwargs)
        current_moderators = GroupModerator.objects.filter(group=group).values_list("user_id", flat=True)
        self.fields["user"].queryset = (
            get_user_model()
            .objects.filter(memberships__group=group, memberships__status=Membership.STATUS_APPROVED)
            .exclude(pk=group.creator_id)
            .exclude(pk__in=current_moderators)
            .distinct()
            .order_by("email")
        )


class ContentReportForm(forms.ModelForm):
    class Meta:
        model = ContentReport
        fields = ["reason", "details"]
        widgets = {
            "details": forms.Textarea(
                attrs={
                    "rows": 4,
                    "maxlength": 1000,
                    "placeholder": "Add context to help moderators review this report (optional).",
                }
            ),
        }


class UserProfileForm(forms.ModelForm):
    class Meta:
        model = UserProfile
        fields = ["display_name", "course_and_year", "interests"]