# Written by hand, because Django asks for a value for the rows that are there, and there is none.

from typing import Any

import django.db.models.deletion
from django.core.management.base import CommandError
from django.db import migrations, models

KEEP = """
CREATE FUNCTION thinking_refuse() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% on % is refused: a change of a seat is another version',
        TG_OP, TG_TABLE_NAME USING ERRCODE = 'integrity_constraint_violation';
END
$$;
CREATE TRIGGER thinking_keep BEFORE UPDATE OR DELETE OR TRUNCATE ON thinking_version
    FOR EACH STATEMENT EXECUTE FUNCTION thinking_refuse();
"""


def look_for_rows(apps: Any, schema_editor: Any) -> None:
    """Nobody can say which seat the updates and turns of a trial were."""
    found = [
        model._meta.db_table
        for model in map(apps.get_model, ["thinking"] * 4, ["Message", "Turn", "Conversation", "Update"])
        if model.objects.using(schema_editor.connection.alias).exists()
    ]
    if found:
        raise CommandError(
            "nothing was changed: updates and turns from before there were seats belong to none. "
            f"Empty these tables first: {', '.join(found)}"
        )


class Migration(migrations.Migration):

    dependencies = [
        ('thinking', '0001_initial'),
        ('trading', '0001_plans'),
    ]

    operations = [
        migrations.RunPython(look_for_rows, migrations.RunPython.noop),
        migrations.CreateModel(
            name='Version',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('seat', models.TextField()),
                ('number', models.PositiveIntegerField()),
                ('model', models.TextField()),
                ('effort', models.TextField()),
                ('resume', models.BooleanField()),
                ('prompt', models.TextField()),
                ('recorded_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'db_table': 'thinking_version',
                'constraints': [models.UniqueConstraint(fields=('seat', 'number'), name='thinking_version_number')],
            },
        ),
        migrations.AddField(
            model_name='update',
            name='seat',
            field=models.TextField(),
        ),
        migrations.AddField(
            model_name='turn',
            name='version',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='turns', to='thinking.version'),
        ),
        migrations.AddField(
            model_name='turn',
            name='pass_hash',
            field=models.TextField(unique=True),
        ),
        migrations.CreateModel(
            name='Submission',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('plan', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='trading.plan')),
                ('turn', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='submissions', to='thinking.turn')),
            ],
            options={
                'db_table': 'thinking_submission',
            },
        ),
        # Without a reverse on purpose: undoing this migration would drop the versions.
        migrations.RunSQL(KEEP),
    ]
