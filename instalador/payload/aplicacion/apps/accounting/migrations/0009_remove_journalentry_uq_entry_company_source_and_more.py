
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        (
            "accounting",
            "0008_journalentry_uq_entry_company_source",
        ),
        (
            "accounts",
            "0004_alter_documentsequence_options_and_more",
        ),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            # En MariaDB la restricción condicional de 0008
            # nunca llegó a crearse. Por tanto, no intentamos
            # eliminarla físicamente.
            database_operations=[
                migrations.AddConstraint(
                    model_name="journalentry",
                    constraint=models.UniqueConstraint(
                        fields=(
                            "company",
                            "source_type",
                            "source_id",
                        ),
                        name="uq_entry_company_source",
                    ),
                ),
            ],

            # Actualizamos el estado de migraciones de Django:
            # quitamos la definición condicional y añadimos
            # la restricción única normal.
            state_operations=[
                migrations.RemoveConstraint(
                    model_name="journalentry",
                    name="uq_entry_company_source",
                ),
                migrations.AddConstraint(
                    model_name="journalentry",
                    constraint=models.UniqueConstraint(
                        fields=(
                            "company",
                            "source_type",
                            "source_id",
                        ),
                        name="uq_entry_company_source",
                    ),
                ),
            ],
        ),
    ]
