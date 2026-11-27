# Generated manually for the inline public-page editor.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('main', '0007_remove_page_content_alter_page_is_active'),
    ]

    operations = [
        migrations.AddField(
            model_name='page',
            name='content',
            field=models.TextField(blank=True, verbose_name='Содержание (HTML)'),
        ),
    ]
