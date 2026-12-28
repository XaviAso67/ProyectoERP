
from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounts.company_services import initialize_company_groups
from apps.accounts.models import (
    Company,
    CompanyMembership,
    CompanyMembershipGroup,
)


class Command(BaseCommand):
    help = (
        "Inicializa los grupos y permisos predeterminados "
        "de las empresas existentes."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--company-id",
            type=int,
            dest="company_id",
            help="Inicializa únicamente la empresa indicada.",
        )

    def handle(self, *args, **options):
        company_id = options.get("company_id")

        companies = Company.objects.filter(
            active=True,
        ).order_by("id")

        if company_id is not None:
            companies = companies.filter(pk=company_id)

            if not companies.exists():
                raise CommandError(
                    f"No existe una empresa activa con ID {company_id}."
                )

        total_companies = 0
        total_groups = 0
        total_permissions = 0
        total_admin_assignments = 0
        errors = []

        for company in companies:
            try:
                with transaction.atomic():
                    result = initialize_company_groups(company)

                    admin_group = result["groups"].get("admin")

                    if admin_group is None:
                        raise ValidationError(
                            "No se ha encontrado el grupo Administrador."
                        )

                    memberships = CompanyMembership.objects.filter(
                        company=company,
                        active=True,
                        role="admin",
                    ).select_related("user")

                    assigned = 0

                    for membership in memberships:
                        # No modificamos las asignaciones existentes.
                        # Solo asignamos Administrador si la membresía
                        # todavía no tiene ningún grupo.
                        if membership.groups.exists():
                            continue

                        CompanyMembershipGroup.objects.get_or_create(
                            membership=membership,
                            group=admin_group,
                        )
                        assigned += 1

                    total_companies += 1
                    total_groups += result["created_groups"]
                    total_permissions += result["created_permissions"]
                    total_admin_assignments += assigned

                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Empresa: {company.name} (ID {company.pk})"
                        )
                    )
                    self.stdout.write(
                        f"  Grupos nuevos: {result['created_groups']}"
                    )
                    self.stdout.write(
                        f"  Permisos nuevos: {result['created_permissions']}"
                    )
                    self.stdout.write(
                        f"  Administradores asignados: {assigned}"
                    )

            except (ValidationError, Exception) as exc:
                errors.append(
                    f"{company.name} (ID {company.pk}): {exc}"
                )

        self.stdout.write("")
        self.stdout.write("RESUMEN")
        self.stdout.write(f"Empresas procesadas: {total_companies}")
        self.stdout.write(f"Grupos creados: {total_groups}")
        self.stdout.write(f"Permisos creados: {total_permissions}")
        self.stdout.write(
            f"Asignaciones de administrador: {total_admin_assignments}"
        )

        if errors:
            self.stdout.write("")
            for error in errors:
                self.stderr.write(self.style.ERROR(error))

            raise CommandError(
                f"Se han producido errores en {len(errors)} empresa(s)."
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Inicialización de grupos finalizada correctamente."
            )
        )
