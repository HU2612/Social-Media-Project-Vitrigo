from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, Exists, Max, OuterRef, Q, Subquery
from django.db.models.functions import TruncDate
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django.core.paginator import Paginator
from django.views.decorators.cache import never_cache
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from .context_processors import social_counts
from .forms import CommentForm, DirectMessageForm, PostForm, ProfileForm, SignUpForm
from .middleware import REFRESH_COOKIE_NAME, clear_jwt_cookies, set_jwt_cookies
from .models import (
    Comment,
    Conversation,
    DirectMessage,
    Follow,
    FollowNotification,
    Like,
    Post,
    PostLikeEvent,
    PostView,
    Profile,
)


def home(request):
    if request.user.is_authenticated:
        return redirect("feed")
    return render(request, "social/home.html")


def signup(request):
    if request.user.is_authenticated:
        return redirect("feed")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        messages.success(request, "Welcome to Vitrigo. Your account is ready.")
        return _jwt_login_response(user)
    return render(request, "registration/signup.html", {"form": form})


@require_http_methods(["GET", "POST"])
def login_view(request):
    if request.user.is_authenticated:
        return redirect("feed")
    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        next_url = request.POST.get("next") or request.GET.get("next", "")
        if not url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            next_url = ""
        response = redirect(next_url or "feed")
        messages.success(request, "Welcome back.")
        return _set_user_jwt_cookies(response, form.get_user())
    return render(request, "registration/login.html", {"form": form})


@require_POST
def logout_view(request):
    refresh_token = request.COOKIES.get(REFRESH_COOKIE_NAME)
    if refresh_token:
        try:
            RefreshToken(refresh_token).blacklist()
        except TokenError:
            pass
    response = redirect("home")
    clear_jwt_cookies(response)
    messages.success(request, "You have been logged out.")
    return response


@login_required
def feed(request):
    following = Follow.objects.filter(follower=request.user).values("followed_id")
    posts = (
        Post.objects.filter(Q(author=request.user) | Q(author_id__in=following))
        .select_related("author")
        .order_by("-created_at", "-pk")
    )
    suggestions = (
        User.objects.exclude(pk=request.user.pk)
        .exclude(followers__follower=request.user)
        .annotate(post_count=Count("posts"))
        .order_by("-post_count", "username")[:5]
    )
    page_obj = Paginator(posts, 10).get_page(request.GET.get("page"))
    visible_posts = list(page_obj.object_list)
    _record_post_views(request.user, visible_posts)
    page_obj.object_list = _annotate_post_metrics(request.user, visible_posts)
    return render(request, "social/feed.html", {"posts": page_obj, "page_obj": page_obj, "suggestions": suggestions})


@login_required
def explore(request):
    query = request.GET.get("q", "").strip()
    users = User.objects.exclude(pk=request.user.pk).select_related("profile").annotate(
        post_count=Count("posts", distinct=True),
        follower_count=Count("followers", distinct=True),
        is_following=Exists(Follow.objects.filter(follower=request.user, followed=OuterRef("pk"))),
    )
    if query:
        users = users.filter(Q(username__icontains=query) | Q(profile__bio__icontains=query))
    page_obj = Paginator(users.order_by("username"), 12).get_page(request.GET.get("page"))
    return render(
        request,
        "social/explore.html",
        {"users": page_obj, "page_obj": page_obj, "query": query},
    )


@login_required
def profile(request, username):
    person = get_object_or_404(User.objects.select_related("profile"), username=username)
    posts = (
        Post.objects.filter(author=person)
        .select_related("author")
        .order_by("-created_at", "-pk")
    )
    is_following = person != request.user and Follow.objects.filter(
        follower=request.user, followed=person
    ).exists()
    is_mutual = is_following and Follow.objects.filter(follower=person, followed=request.user).exists()
    page_obj = Paginator(posts, 10).get_page(request.GET.get("page"))
    visible_posts = list(page_obj.object_list)
    _record_post_views(request.user, visible_posts)
    page_obj.object_list = _annotate_post_metrics(request.user, visible_posts)
    stats = {
        "posts": person.posts.count(),
        "followers": person.followers.count(),
        "following": person.following.count(),
    }
    return render(
        request,
        "social/profile.html",
        {
            "person": person,
            "posts": page_obj,
            "page_obj": page_obj,
            "is_following": is_following,
            "is_mutual": is_mutual,
            "stats": stats,
        },
    )


@login_required
def analytics(request, post_id=None):
    days_value = request.GET.get("days", "30")
    days = int(days_value) if days_value in {"30", "60", "90"} else 30
    end_date = timezone.localdate()
    start_date = end_date - timedelta(days=days - 1)
    date_filter = {"created_at__date__gte": start_date, "created_at__date__lte": end_date}

    post = None
    post_filter = {"post__author": request.user}
    if post_id is not None:
        post = get_object_or_404(Post, pk=post_id, author=request.user)
        post_filter = {"post": post}

    views = PostView.objects.filter(**post_filter, **date_filter)
    view_total = views.count()
    view_by_day = dict(
        views.annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(total=Count("pk"))
        .values_list("day", "total")
    )
    non_follower_views = views.filter(is_non_follower=True)
    reach_total = non_follower_views.values("viewer_id").distinct().count()
    reach_by_day = dict(
        non_follower_views.annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(total=Count("viewer_id", distinct=True))
        .values_list("day", "total")
    )

    likes = PostLikeEvent.objects.filter(**post_filter, **date_filter)
    like_total = likes.count()
    likes_by_day = dict(
        likes.annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(total=Count("pk"))
        .values_list("day", "total")
    )
    comments = Comment.objects.filter(**post_filter, **date_filter)
    comment_total = comments.count()
    comments_by_day = dict(
        comments.annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(total=Count("pk"))
        .values_list("day", "total")
    )

    dates = [start_date + timedelta(days=offset) for offset in range(days)]
    metrics = []
    for label, total, daily_values, color in (
        ("Views", view_total, view_by_day, "views"),
        ("Likes", like_total, likes_by_day, "likes"),
        ("Comments", comment_total, comments_by_day, "comments"),
        ("Non-follower reach", reach_total, reach_by_day, "reach"),
    ):
        maximum = max(daily_values.values(), default=0)
        points = [
            {
                "date": date,
                "value": daily_values.get(date, 0),
                "height": min(100, max(4, round(daily_values.get(date, 0) * 100 / maximum)))
                if maximum
                else 0,
                "show_label": offset % max(1, days // 6) == 0 or offset == days - 1,
            }
            for offset, date in enumerate(dates)
        ]
        metrics.append({"label": label, "total": total, "points": points, "color": color})

    return render(
        request,
        "social/analytics.html",
        {
            "days": days,
            "metrics": metrics,
            "post": post,
            "start_date": start_date,
            "end_date": end_date,
        },
    )


@login_required
@require_GET
@never_cache
def notification_counts(request):
    return JsonResponse(social_counts(request))


@login_required
def notifications(request):
    unread = FollowNotification.objects.filter(recipient=request.user, read_at__isnull=True)
    unread.update(read_at=timezone.now())
    items = (
        FollowNotification.objects.filter(recipient=request.user)
        .select_related("actor")
        .annotate(is_following=Exists(Follow.objects.filter(follower=request.user, followed=OuterRef("actor_id"))))
    )
    return render(request, "social/notifications.html", {"notifications": items})


@login_required
def inbox(request):
    follows_first = Follow.objects.filter(follower=OuterRef("participant_1"), followed=OuterRef("participant_2"))
    follows_second = Follow.objects.filter(follower=OuterRef("participant_2"), followed=OuterRef("participant_1"))
    latest_messages = DirectMessage.objects.filter(conversation=OuterRef("pk")).order_by("-sent_at")
    conversations = (
        Conversation.objects.filter(Q(participant_1=request.user) | Q(participant_2=request.user))
        .annotate(
            first_follows_second=Exists(follows_first),
            second_follows_first=Exists(follows_second),
            latest_body=Subquery(latest_messages.values("body")[:1]),
            latest_sender_id=Subquery(latest_messages.values("sender_id")[:1]),
            latest_sent_at=Max("direct_messages__sent_at"),
            unread_count=Count(
                "direct_messages",
                filter=Q(direct_messages__read_at__isnull=True) & ~Q(direct_messages__sender=request.user),
            ),
        )
        .filter(first_follows_second=True, second_follows_first=True)
        .order_by("-latest_sent_at")
    )
    for conversation in conversations:
        conversation.peer = (
            conversation.participant_2
            if conversation.participant_1_id == request.user.id
            else conversation.participant_1
        )
    return render(request, "social/inbox.html", {"conversations": conversations})


@login_required
@require_http_methods(["GET", "POST"])
def direct_message(request, username):
    peer = get_object_or_404(User, username=username)
    if not _are_mutual_followers(request.user, peer):
        messages.error(request, "You can message someone only while you follow each other.")
        return redirect("profile", username=peer.username)

    first_id, second_id = sorted((request.user.id, peer.id))
    conversation = Conversation.objects.filter(participant_1_id=first_id, participant_2_id=second_id).first()
    form = DirectMessageForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if conversation is None:
            conversation = Conversation.objects.create(participant_1_id=first_id, participant_2_id=second_id)
        message = form.save(commit=False)
        message.conversation = conversation
        message.sender = request.user
        message.save()
        conversation.updated_at = timezone.now()
        conversation.save(update_fields=["updated_at"])
        return redirect("direct_message", username=peer.username)

    message_list = DirectMessage.objects.none()
    if conversation:
        message_list = conversation.direct_messages.select_related("sender")
        conversation.direct_messages.filter(sender=peer, read_at__isnull=True).update(read_at=timezone.now())
    return render(
        request,
        "social/conversation.html",
        {"peer": peer, "conversation": conversation, "messages_list": message_list, "form": form},
    )


@login_required
def edit_profile(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    form = ProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your profile has been updated.")
        return redirect("profile", username=request.user.username)
    return render(request, "social/edit_profile.html", {"form": form})


@login_required
def create_post(request):
    form = PostForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        post = form.save(commit=False)
        post.author = request.user
        post.save()
        messages.success(request, "Your post has been shared.")
        return redirect("feed")
    return render(request, "social/post_form.html", {"form": form, "heading": "Create a post"})


@login_required
def edit_post(request, post_id):
    post = get_object_or_404(Post, pk=post_id, author=request.user)
    form = PostForm(request.POST or None, request.FILES or None, instance=post)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your post has been updated.")
        return redirect("feed")
    return render(request, "social/post_form.html", {"form": form, "heading": "Edit your post"})


@login_required
@require_POST
def delete_post(request, post_id):
    post = get_object_or_404(Post, pk=post_id, author=request.user)
    post.delete()
    messages.success(request, "Your post has been deleted.")
    return redirect("feed")


@login_required
@require_POST
def toggle_like(request, post_id):
    post = get_object_or_404(Post, pk=post_id)
    with transaction.atomic():
        like, created = Like.objects.get_or_create(user=request.user, post=post)
        if created:
            PostLikeEvent.objects.create(user=request.user, post=post)
        else:
            like.delete()
    return redirect(_safe_next_url(request) or "feed")


@login_required
@require_POST
def add_comment(request, post_id):
    post = get_object_or_404(Post, pk=post_id)
    form = CommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.post = post
        comment.author = request.user
        comment.save()
    else:
        messages.error(request, "Comments must contain 1–500 characters.")
    return redirect(_safe_next_url(request) or "feed")


@login_required
@require_POST
def toggle_follow(request, username):
    person = get_object_or_404(User, username=username)
    if person == request.user:
        messages.error(request, "You cannot follow yourself.")
    else:
        relationship, created = Follow.objects.get_or_create(follower=request.user, followed=person)
        if created:
            FollowNotification.objects.create(recipient=person, actor=request.user)
        else:
            relationship.delete()
    next_url = _safe_next_url(request)
    if next_url:
        return redirect(next_url)
    return redirect("profile", username=person.username)


def _safe_next_url(request):
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return None


def _jwt_login_response(user):
    response = redirect("feed")
    return _set_user_jwt_cookies(response, user)


def _set_user_jwt_cookies(response, user):
    refresh_token = RefreshToken.for_user(user)
    set_jwt_cookies(response, str(refresh_token.access_token), str(refresh_token))
    return response


def _record_post_views(viewer, posts):
    authored_posts = [post for post in posts if post.author_id != viewer.pk]
    if not authored_posts:
        return

    author_ids = {post.author_id for post in authored_posts}
    followed_author_ids = set(
        Follow.objects.filter(follower=viewer, followed_id__in=author_ids).values_list("followed_id", flat=True)
    )
    PostView.objects.bulk_create(
        [
            PostView(
                post_id=post.pk,
                viewer=viewer,
                is_non_follower=post.author_id not in followed_author_ids,
            )
            for post in authored_posts
        ]
    )


def _annotate_post_metrics(viewer, posts):
    post_ids = [post.pk for post in posts]
    annotated_posts = (
        Post.objects.filter(pk__in=post_ids)
        .select_related("author")
        .annotate(
            like_count=Count("likes", distinct=True),
            comment_count=Count("comments", distinct=True),
            view_count=Count("views", distinct=True),
            non_follower_reach=Count(
                "views",
                filter=Q(views__is_non_follower=True),
                distinct=True,
            ),
            liked_by_user=Exists(Like.objects.filter(post=OuterRef("pk"), user=viewer)),
        )
    )
    posts_by_id = {post.pk: post for post in annotated_posts}
    return [posts_by_id[post.pk] for post in posts]


def _are_mutual_followers(first, second):
    if first == second:
        return False
    return Follow.objects.filter(follower=first, followed=second).exists() and Follow.objects.filter(
        follower=second, followed=first
    ).exists()
