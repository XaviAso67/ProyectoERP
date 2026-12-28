
from django.db import migrations
from django.utils import timezone


def initialize_installation_config(apps, schema_editor):
    db = schema_editor.connection.alias

    InstallationConfig = apps.get_model(
        "core",
        "InstallationConfig",
    )
    User = apps.get_model(
        "accounts",
        "User",
    )
    Company = apps.get_model(
        "accounts",
        "Company",
    )

    users_exist = User.objects.using(db).exists()
    companies_exist = Company.objects.using(db).exists()

    admin = (
        User.objects.using(db)
        .filter(is_general_admin=True)
        .order_by("id")
        .first()
    )

    completed = users_exist and companies_exist

    InstallationConfig.objects.using(db).get_or_create(
        pk=1,
        defaults={
            "installation_name": "MiProyecto ERP",
            "country": "ES",
            "currency": "EUR",
            "language": "es",
            "timezone": "Europe/Madrid",
            "setup_completed": completed,
            "setup_completed_at": timezone.now() if completed else None,
            "created_by_id": admin.pk if admin else None,
        },
    )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0001_initial"),
        ("accounts", "0003_company_chart_of_accounts"),
    ]

    operations = [
        migrations.RunPython(
            initialize_installation_config,
            migrations.RunPython.noop,
        ),
    ]
