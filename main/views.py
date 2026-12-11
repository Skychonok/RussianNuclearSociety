from django.http import HttpResponse, JsonResponse, Http404, HttpResponseForbidden
import json
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from django.views.generic import ListView, DetailView, CreateView, UpdateView, DeleteView
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.urls import reverse_lazy
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.db.models import Q

from .models import Article, Comment, Category, Tag, Page, Event, BugReport, EditablePageContent, SiteSettings
from .forms import ArticleForm, CategoryForm, TagForm, ArticleSearchForm, ArticlePublishForm, UserProfileForm, BugReportForm, RegistrationForm


from django.db import connection
try:
    from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
except Exception:
    SearchQuery = SearchRank = SearchVector = None


def search_view(request):
    query = request.GET.get('q', '')
    results =[]
    if query:
        # ИСПРАВЛЕНИЕ: Используем .published(), чтобы исключить is_deleted=True
        results = Article.objects.published().filter(
            Q(title__icontains=query) |
            Q(content__icontains=query) |
            Q(excerpt__icontains=query)
        ).order_by('-created_at')
    
    return render(request, 'main/search_results.html', {'results': results, 'query': query})

def add_comment(request, slug):
    if request.method != 'POST':
        return redirect('main:article_detail', slug=slug)

    site_settings = SiteSettings.load()
    if site_settings.comments_require_login and not request.user.is_authenticated:
        messages.error(request, 'Оставлять комментарии могут только зарегистрированные пользователи.')
        return redirect('main:login')

    article = get_object_or_404(Article, slug=slug)
    text = (request.POST.get('text') or '').strip()
    if text:
        Comment.objects.create(
            article=article,
            author=request.user if request.user.is_authenticated else None,
            text=text,
            is_approved=not site_settings.comment_moderation_enabled,
        )
        if site_settings.comment_moderation_enabled:
            messages.success(request, 'Комментарий отправлен на проверку.')
        else:
            messages.success(request, 'Комментарий опубликован.')
    return redirect(article.get_absolute_url())



def home_page(request):
    """Главная страница с 4 плитками новостей"""
    # Выводим последние 4 опубликованные статьи
    latest_news = Article.objects.published()[:4]
    return render(request, 'main/home.html', {'latest_news': latest_news})

def events_page(request):
    """Страница мероприятий"""
    events = Event.objects.filter(is_active=True)
    return render(request, 'main/events.html', {'events': events})

def page_detail(request, slug):
    """Универсальный обработчик для созданных в админке страниц"""
    from django.template.loader import get_template
    from django.template import TemplateDoesNotExist
    from django.http import Http404
    
    page = get_object_or_404(
        Page,
        slug=slug
    )

    if not page.is_active:
        return render(
            request,
            'main/page_disabled.html',
            {'page': page}
        )
    
    # Если slug содержит дефисы, заменяем на подчеркивания для поиска шаблона (например, about-us -> about_us.html)
    template_name = f'main/{slug.replace("-", "_")}.html'
    try:
        get_template(template_name)
    except TemplateDoesNotExist:
        if not page:
            raise Http404("Страница не найдена")
        template_name = 'main/page.html'
        
    return render(request, template_name, {'page': page})


@login_required
@require_POST
def page_content_update(request, slug):
    """Save inline page content from the staff-only public-page toolbar."""
    if not request.user.is_staff:
        return HttpResponseForbidden("Редактирование страницы доступно только администраторам.")

    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'detail': 'Некорректные данные.'}, status=400)

    content = payload.get('content')
    if not isinstance(content, str):
        return JsonResponse({'detail': 'Содержание страницы обязательно.'}, status=400)

    page = get_object_or_404(Page, slug=slug)
    page.content = content
    page.save(update_fields=['content', 'updated_at'])
    return JsonResponse({'ok': True, 'updated_at': page.updated_at.isoformat()})


@login_required
@require_POST
def inline_page_content_save(request):
    """Persist a staff member's in-place edits for the current public URL."""
    if not request.user.is_staff:
        return HttpResponseForbidden("Редактирование страницы доступно только администраторам.")

    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'detail': 'Некорректные данные.'}, status=400)

    path = payload.get('path')
    content = payload.get('content')
    if (
        not isinstance(path, str)
        or not path.startswith('/')
        or len(path) > 500
        or path.startswith('/admin/')
        or not isinstance(content, str)
    ):
        return JsonResponse({'detail': 'Некорректные данные страницы.'}, status=400)

    editable_page, _ = EditablePageContent.objects.update_or_create(
        path=path,
        defaults={'content': content, 'updated_by': request.user},
    )
    return JsonResponse({'ok': True, 'updated_at': editable_page.updated_at.isoformat()})

def login_page(request):
    if request.user.is_authenticated:
        return redirect('main:profile')
    
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        
        if user is not None:
            login(request, user)
            return redirect('main:profile')
        else:
            messages.error(request, 'Неверное имя пользователя или пароль')
    
    return render(request, 'accounts/login.html')


def register_page(request):
    if request.user.is_authenticated:
        return redirect('main:profile')

    if not SiteSettings.load().registration_enabled:
        messages.error(request, 'Регистрация новых пользователей временно отключена.')
        return redirect('main:login')

    form = RegistrationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, 'Регистрация успешно завершена.')
        return redirect('main:home')
    return render(request, 'accounts/register.html', {'form': form})

def logout_view(request):
    logout(request)
    return redirect('main:home')

@login_required
def profile_view(request):
    """Безопасное обновление профиля через ModelForm"""
    if request.method == 'POST':
        form = UserProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Ваш профиль был успешно обновлен!')
            return redirect('main:profile')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")
    else:
        form = UserProfileForm(instance=request.user)
    
    return render(request, 'accounts/profile.html', {'form': form})

@login_required
def toggle_newsletter(request):
    user = request.user
    user.newsletter_subscribed = not user.newsletter_subscribed
    user.save(update_fields=["newsletter_subscribed"])

    messages.success(
        request,
        "Подписка обновлена"
    )

    return redirect('main:profile')

# Mixins for permission checking
class ContentManagerRequiredMixin(UserPassesTestMixin):
    """Mixin to require content manager permissions."""
    
    def test_func(self):
        return (self.request.user.is_authenticated and 
                (self.request.user.is_superuser or 
                 self.request.user.roles.filter(scope='content').exists()))


class ArticleAuthorOrManagerMixin(UserPassesTestMixin):
    """Mixin to require article author or content manager permissions."""
    
    def test_func(self):
        if not self.request.user.is_authenticated:
            return False
        
        obj = self.get_object()
        return obj.can_edit(self.request.user)


class ArticleListView(ListView):
    """List view for articles with search, filtering and sorting."""
    model = Article
    template_name = 'articles/article_list.html'
    context_object_name = 'articles'
    paginate_by = 10

    def get_queryset(self):
        # published_only: если форма отправлена без галочки — показываем все,
        # включая черновики (логично для авторизованных авторов).
        published_only = self.request.GET.get('published_only') in (None, '', 'on', 'true', 'True')
        if self.request.GET and not published_only:
            queryset = Article.objects.all()
        else:
            queryset = Article.objects.published()

        queryset = queryset.select_related('author', 'category').prefetch_related('tags')

        search_form = ArticleSearchForm(self.request.GET or None)
        if search_form.is_valid():
            data = search_form.cleaned_data
            query = (data.get('query') or '').strip()
            category = data.get('category')
            tag = data.get('tag')
            sort_by = data.get('sort_by') or '-published_at'
            date_from = data.get('date_from')
            date_to = data.get('date_to')

            if category:
                queryset = queryset.filter(category=category)

            if tag:
                queryset = queryset.filter(tags=tag)

            # Фильтр по дате публикации
            if date_from:
                queryset = queryset.filter(published_at__date__gte=date_from)
            if date_to:
                queryset = queryset.filter(published_at__date__lte=date_to)

            if query:
                queryset = self._search(queryset, query)

            return queryset.order_by(sort_by)

        return queryset

    def _search(self, queryset, query):
        if connection.vendor == 'postgresql':
            vector = (
                SearchVector('title', weight='A') +
                SearchVector('excerpt', weight='B') +
                SearchVector('content', weight='B') +
                SearchVector('category__name', weight='C') +
                SearchVector('tags__name', weight='C')
            )
            search_query = SearchQuery(query)
            return queryset.annotate(rank=SearchRank(vector, search_query)) \
                        .filter(rank__gte=0.01) \
                        .distinct()
        # Fallback for SQLite / MySQL
        return queryset.filter(
            Q(title__icontains=query) |
            Q(excerpt__icontains=query) |
            Q(content__icontains=query) |
            Q(category__name__icontains=query) |
            Q(tags__name__icontains=query)
        ).distinct()
    def get(self, request, *args, **kwargs):
        if 'page' in request.GET:   
            get_copy = request.GET.copy()
            get_copy.pop('page')
            request.GET = get_copy
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['search_form'] = ArticleSearchForm(self.request.GET or None)
        context['categories'] = Category.objects.filter(is_active=True)
        context['featured_articles'] = Article.objects.published().filter(is_featured=True)[:3]
        return context


class ArticleDetailView(DetailView):
    """Detail view for articles."""
    model = Article
    template_name = 'articles/article_detail.html'
    context_object_name = 'article'
    
    def get_queryset(self):
        return Article.objects.published().select_related('author', 'category').prefetch_related('tags')
    
    def get_object(self, queryset=None):
        obj = super().get_object(queryset)
        # Increment view count
        obj.increment_view_count()
        return obj
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        article = self.object
        
        # Related articles
        related_articles = Article.objects.published().filter(
            category=article.category
        ).exclude(pk=article.pk)[:3]
        
        context['related_articles'] = related_articles
        context['can_edit'] = article.can_edit(self.request.user)
        return context


class ArticleCreateView(LoginRequiredMixin, CreateView):
    """Create view for articles."""
    model = Article
    form_class = ArticleForm
    template_name = 'articles/article_form.html'
    
    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs
    
    def form_valid(self, form):
        form.instance.author = self.request.user
        if self.request.POST.get('action') == 'save_draft':
            form.instance.is_published = False
            messages.success(self.request, 'Черновик статьи сохранён!')
        else:
            messages.success(self.request, 'Статья успешно создана!')
        return super().form_valid(form)
    
    def get_success_url(self):
        return self.object.get_absolute_url()


class ArticleUpdateView(LoginRequiredMixin, ArticleAuthorOrManagerMixin, UpdateView):
    """Update view for articles."""
    model = Article
    form_class = ArticleForm
    template_name = 'articles/article_form.html'
    
    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs
    
    def form_valid(self, form):
        if self.request.POST.get('action') == 'save_draft':
            form.instance.is_published = False
            messages.success(self.request, 'Статья сохранена как черновик!')
        else:
            messages.success(self.request, 'Статья успешно обновлена!')
        return super().form_valid(form)
    
    def get_success_url(self):
        return self.object.get_absolute_url()


class ArticleDeleteView(LoginRequiredMixin, ArticleAuthorOrManagerMixin, DeleteView):
    """Delete view for articles."""
    model = Article
    template_name = 'articles/article_confirm_delete.html'
    success_url = reverse_lazy('main:article_list')
    
    def delete(self, request, *args, **kwargs):
        self.object = self.get_object()
        # Soft delete
        self.object.delete(soft=True)
        messages.success(request, 'Статья успешно удалена!')
        return redirect(self.success_url)


@login_required
@require_POST
def article_publish_toggle(request, slug):
    """Toggle article publication status."""
    article = get_object_or_404(Article, slug=slug)
    
    if not article.can_publish(request.user):
        messages.error(request, 'У вас нет прав для публикации статей.')
        return redirect(article.get_absolute_url())
    
    if article.is_published:
        article.unpublish()
        messages.success(request, 'Статья снята с публикации.')
    else:
        article.publish()
        messages.success(request, 'Статья опубликована.')
    
    return redirect(article.get_absolute_url())


# Category Views
class CategoryDetailView(DetailView):
    """Detail view for categories."""
    model = Category
    template_name = 'articles/category_detail.html'
    context_object_name = 'category'
    
    def get_queryset(self):
        return Category.objects.filter(is_active=True)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        articles = Article.objects.published().filter(category=self.object)
        
        paginator = Paginator(articles, 10)
        page_number = self.request.GET.get('page')
        page_obj = paginator.get_page(page_number)
        
        context['articles'] = page_obj
        return context


class CategoryListView(ListView):
    """List view for categories."""
    model = Category
    template_name = 'articles/category_list.html'
    context_object_name = 'categories'
    
    def get_queryset(self):
        return Category.objects.filter(is_active=True)


# Tag Views
class TagDetailView(DetailView):
    """Detail view for tags."""
    model = Tag
    template_name = 'articles/tag_detail.html'
    context_object_name = 'tag'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        articles = Article.objects.published().filter(tags=self.object)
        
        paginator = Paginator(articles, 10)
        page_number = self.request.GET.get('page')
        page_obj = paginator.get_page(page_number)
        
        context['articles'] = page_obj
        return context


# Management Views (for content managers)
class ArticleManagementListView(LoginRequiredMixin, ContentManagerRequiredMixin, ListView):
    """Management list view for articles."""
    model = Article
    template_name = 'articles/article_management.html'
    context_object_name = 'articles'
    paginate_by = 20
    
    def get_queryset(self):
        queryset = Article.objects.select_related('author', 'category').prefetch_related('tags')
        
        # Filter by status
        status = self.request.GET.get('status', 'all')
        if status == 'published':
            queryset = queryset.filter(is_published=True, is_deleted=False)
        elif status == 'draft':
            queryset = queryset.filter(is_published=False, is_deleted=False)
        elif status == 'deleted':
            queryset = queryset.filter(is_deleted=True)
        else:  # all
            queryset = queryset.filter(is_deleted=False)
        
        # Search
        query = self.request.GET.get('q')
        if query:
            queryset = queryset.filter(
                Q(title__icontains=query) |
                Q(author__username__icontains=query)
            )
        
        return queryset.order_by('-created_at')
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['status_filter'] = self.request.GET.get('status', 'all')
        context['search_query'] = self.request.GET.get('q', '')
        return context


@login_required
def article_management_dashboard(request):
    """Dashboard for article management."""
    if not (request.user.is_superuser or request.user.roles.filter(scope='content').exists()):
        messages.error(request, 'У вас нет прав доступа к панели управления.')
        return redirect('main:home')
    
    # Statistics
    total_articles = Article.objects.filter(is_deleted=False).count()
    published_articles = Article.objects.filter(is_published=True, is_deleted=False).count()
    draft_articles = Article.objects.filter(is_published=False, is_deleted=False).count()
    
    # Recent articles
    recent_articles = Article.objects.filter(is_deleted=False).order_by('-created_at')[:5]
    
    context = {
        'total_articles': total_articles,
        'published_articles': published_articles,
        'draft_articles': draft_articles,
        'recent_articles': recent_articles,
    }
    
    return render(request, 'articles/management_dashboard.html', context)



@login_required
def report_bug(request):
    if request.method == "POST":
        form = BugReportForm(request.POST)
        if form.is_valid():
            bug = form.save(commit=False)
            bug.user = request.user
            bug.save()

            messages.success(request, "Ошибка успешно отправлена!")

            return redirect("main:report_bug")

    else:
        form = BugReportForm()

    return render(request, "main/report_bug.html", {"form": form})
