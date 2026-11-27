# Generated manually for site registration and comment controls.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('main', '0009_editablepagecontent'),
    ]

    operations = [
        migrations.AddField(
            model_name='sitesettings',
            name='registration_enabled',
            field=models.BooleanField(default=True, verbose_name='Разрешить регистрацию'),
        ),
        migrations.AddField(
            model_name='sitesettings',
            name='comments_require_login',
            field=models.BooleanField(default=True, verbose_name='Разрешать комментарии только зарегистрированным пользователям'),
        ),
        migrations.AddField(
            model_name='sitesettings',
            name='comment_moderation_enabled',
            field=models.BooleanField(default=True, verbose_name='Включить премодерацию комментариев'),
        ),
    ]
