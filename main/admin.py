from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.utils import timezone

from .tasks import send_article_newsletter, send_email_task

from .models import (
    User,
    SiteSettings,
    MenuItem,
    Category,
    Tag,
    Banner,
    Article,
    Comment,
    Page,
    Event,
    EmailCampaign,
    EditablePageContent,
)


@admin.action(description="Активировать выбранных пользователей")
def activate_users(modeladmin, request, queryset):
    queryset.update(is_active=True)


@admin.action(description="Деактивировать выбранных пользователей")
def deactivate_users(modeladmin, request, queryset):
    # Не даём администратору случайно отключить собственную учётную запись.
    queryset.exclude(pk=request.user.pk).update(is_active=False)


@admin.action(description="Опубликовать выбранные материалы")
def publish_articles(modeladmin, request, queryset):
    queryset.filter(is_deleted=False).update(
        is_published=True,
        published_at=timezone.now(),
    )


@admin.action(description="Снять выбранные материалы с публикации")
def unpublish_articles(modeladmin, request, queryset):
    queryset.update(is_published=False, published_at=None)


@admin.action(description="Одобрить выбранные комментарии")
def approve_comments(modeladmin, request, queryset):
    queryset.update(is_approved=True)


@admin.action(description="Снять одобрение с выбранных комментариев")
def unapprove_comments(modeladmin, request, queryset):
    queryset.update(is_approved=False)


# -----------------------------
# TinyMCE mixin
# -----------------------------
class TinyMCEAdminMixin:
    class Media:
        js = (
            'https://cdnjs.cloudflare.com/ajax/libs/tinymce/6.8.3/tinymce.min.js',
            'js/admin_tinymce.js',
        )


# -----------------------------
# EMAIL ACTIONS
# -----------------------------
@admin.action(description="Отправить email выбранным пользователям")
def send_email_action(modeladmin, request, queryset):

    emails = list(
        queryset.exclude(email="").values_list("email", flat=True)
    )

    if not emails:
        return

    send_email_task.delay(
        subject="Сообщение от сайта",
        template_name="emails/custom.html",
        context={"text": "Привет! Это тестовое сообщение."},
        recipient_list=emails
    )

@admin.register(EmailCampaign)
class EmailCampaignAdmin(admin.ModelAdmin):

    list_display = (
        "subject",
        "recipient",
        "sent",
        "created_at",
    )

    readonly_fields = (
        "sent",
        "created_at",
    )

    def save_model(self, request, obj, form, change):

        is_new = obj.pk is None

        super().save_model(request, obj, form, change)

        if is_new and not obj.sent:

            send_email_task.delay(
                subject=obj.subject,
                template_name="emails/custom.html",
                context={
                    "text": obj.message
                },
                recipient_list=[
                    obj.recipient.email
                ]
            )

            obj.sent = True
            obj.save(update_fields=["sent"])

# -----------------------------
# USER ADMIN
# -----------------------------
@admin.register(User)
class CustomUserAdmin(DjangoUserAdmin):

    actions = [send_email_action, activate_users, deactivate_users]

    fieldsets = DjangoUserAdmin.fieldsets + (
        ('Дополнительная информация', {
            'fields': ('nickname', 'avatar', 'newsletter_subscribed')
        }),
    )

    list_display = (
        'username',
        'email',
        'nickname',
        'newsletter_subscribed',
        'is_staff',
        'is_active'
    )

    list_filter = (
        'is_staff',
        'is_active',
        'newsletter_subscribed'
    )

    search_fields = ('username', 'email', 'nickname')
    ordering = ('username',)


# -----------------------------
# PAGE ADMIN
# -----------------------------
@admin.register(Page)
class PageAdmin(TinyMCEAdminMixin, admin.ModelAdmin):
    list_display = ('title', 'slug', 'is_active', 'updated_at')
    prepopulated_fields = {'slug': ('title',)}
    # У Page нет обязательного поля content: поиск должен работать для
    # любой версии модели и не падать при поисковом запросе.
    search_fields = ('title', 'slug', 'meta_description')
    list_filter = ('is_active',)
    list_editable = ('is_active',)


# -----------------------------
# EVENT ADMIN
# -----------------------------
@admin.register(Event)
class EventAdmin(TinyMCEAdminMixin, admin.ModelAdmin):
    list_display = ('title', 'event_date', 'is_active')
    list_filter = ('is_active', 'event_date')


# -----------------------------
# SITE SETTINGS
# -----------------------------
@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):

    fieldsets = (
        ('Основные настройки', {
            'fields': ('title', 'footer_text'),
        }),
        ('Обслуживание и доступ', {
            'fields': ('maintenance_mode', 'maintenance_message', 'allowed_admin_ips'),
        }),
        ('Регистрация и комментарии', {
            'fields': (
                'registration_enabled',
                'comments_require_login',
                'comment_moderation_enabled',
            ),
        }),
    )

    def has_add_permission(self, request):
        return False if self.model.objects.count() > 0 else super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EditablePageContent)
class EditablePageContentAdmin(admin.ModelAdmin):
    list_display = ('path', 'updated_by', 'updated_at')
    search_fields = ('path',)
    readonly_fields = ('updated_at',)


# -----------------------------
# MENU
# -----------------------------
@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = ('title', 'url', 'parent', 'order')
    list_editable = ('order',)


# -----------------------------
# CATEGORY
# -----------------------------
@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'parent', 'columns_count', 'is_active')
    list_filter = ('is_active', 'parent')
    list_editable = ('is_active',)
    prepopulated_fields = {'slug': ('name',)}


# -----------------------------
# TAGS
# -----------------------------
@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'created_at')
    search_fields = ('name', 'slug')
    prepopulated_fields = {'slug': ('name',)}
    ordering = ('name',)

# -----------------------------
# BANNER
# -----------------------------
@admin.register(Banner)
class BannerAdmin(admin.ModelAdmin):
    list_display = ('title', 'is_active', 'order')
    list_editable = ('is_active', 'order')


# -----------------------------
# COMMENT
# -----------------------------
@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ('article', 'author', 'created_at', 'is_approved')
    list_editable = ('is_approved',)
    list_filter = ('is_approved', 'created_at')
    search_fields = ('article__title', 'author__username', 'text')
    actions = [approve_comments, unapprove_comments]


# -----------------------------
# ARTICLE
# -----------------------------
@admin.register(Article)
class ArticleAdmin(TinyMCEAdminMixin, admin.ModelAdmin):

    list_display = (
        'title',
        'category',
        'is_published',
        'newsletter_sent',
        'created_at'
    )

    list_filter = (
        'is_published',
        'category'
    )

    prepopulated_fields = {
        'slug': ('title',)
    }

    search_fields = (
        'title',
        'content',
        'excerpt',
        'author__username',
    )

    list_select_related = ('author', 'category')
    filter_horizontal = ('tags',)
    actions = [publish_articles, unpublish_articles]

    def save_model(self, request, obj, form, change):
        was_published = False
        if change:
            was_published = Article.objects.filter(pk=obj.pk, is_published=True).exists()

        super().save_model(request, obj, form, change)

        # Рассылка нужна только при первой публикации. Повторное сохранение
        # статьи не должно поставить такую же задачу во второй раз.
        if obj.is_published and not was_published and not obj.newsletter_sent:
            send_article_newsletter.delay(obj.pk)

