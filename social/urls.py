from django.urls import include, path

from . import views


urlpatterns = [
    path("", views.home, name="home"),
    path("feed/", views.feed, name="feed"),
    path("analytics/", views.analytics, name="analytics"),
    path("analytics/posts/<int:post_id>/", views.analytics, name="post_analytics"),
    path("signup/", views.signup, name="signup"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("auth/", include("djoser.urls")),
    path("auth/", include("djoser.urls.jwt")),
    path("explore/", views.explore, name="explore"),
    path("notifications/counts/", views.notification_counts, name="notification_counts"),
    path("notifications/", views.notifications, name="notifications"),
    path("messages/", views.inbox, name="inbox"),
    path("messages/<str:username>/", views.direct_message, name="direct_message"),
    path("u/<str:username>/", views.profile, name="profile"),
    path("profile/edit/", views.edit_profile, name="edit_profile"),
    path("posts/new/", views.create_post, name="create_post"),
    path("posts/<int:post_id>/edit/", views.edit_post, name="edit_post"),
    path("posts/<int:post_id>/delete/", views.delete_post, name="delete_post"),
    path("posts/<int:post_id>/like/", views.toggle_like, name="toggle_like"),
    path("posts/<int:post_id>/comment/", views.add_comment, name="add_comment"),
    path("u/<str:username>/follow/", views.toggle_follow, name="toggle_follow"),
]
