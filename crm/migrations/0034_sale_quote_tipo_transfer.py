from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('crm', '0033_cashregistersession_post_cutoff_cash'),
    ]

    operations = [
        migrations.AlterField(
            model_name='sale',
            name='tipo',
            field=models.CharField(
                choices=[('menudeo', 'menudeo'), ('mayoreo', 'mayoreo'), ('transfer', 'transfer')],
                default='menudeo',
                max_length=100,
            ),
        ),
        migrations.AlterField(
            model_name='quote',
            name='tipo',
            field=models.CharField(
                choices=[('menudeo', 'menudeo'), ('mayoreo', 'mayoreo'), ('transfer', 'transfer')],
                default='menudeo',
                max_length=100,
            ),
        ),
    ]
