from django.db import migrations


CATEGORY_NAMES = [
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
]


def seed_categories(apps, schema_editor):
    Category = apps.get_model("core", "Category")
    database = schema_editor.connection.alias
    for name in CATEGORY_NAMES:
        if not Category.objects.using(database).filter(name__iexact=name).exists():
            Category.objects.using(database).create(name=name)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0003_remove_userprofile_account_upload_and_more"),
    ]

    operations = [
        migrations.RunPython(seed_categories, migrations.RunPython.noop),
    ]
