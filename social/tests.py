import os
from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from django.urls import reverse
from PIL import Image
from rest_framework_simplejwt.tokens import RefreshToken

from .middleware import ACCESS_COOKIE_NAME, REFRESH_COOKIE_NAME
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


class VitrigoTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user(username="alice", password="StrongPass123!")
        self.bob = User.objects.create_user(username="bob", password="StrongPass123!")
        self.post = Post.objects.create(author=self.bob, body="A post from Bob")

    def authenticate(self, user):
        refresh = RefreshToken.for_user(user)
        self.client.cookies[ACCESS_COOKIE_NAME] = str(refresh.access_token)
        self.client.cookies[REFRESH_COOKIE_NAME] = str(refresh)

    def test_signup_creates_profile_and_starts_jwt_authentication(self):
        response = self.client.post(
            reverse("signup"),
            {
                "username": "charlie",
                "email": "charlie@example.com",
                "password1": "StrongPass123!x",
                "password2": "StrongPass123!x",
            },
        )
        self.assertRedirects(response, reverse("feed"))
        self.assertTrue(User.objects.get(username="charlie").check_password("StrongPass123!x"))
        self.assertTrue(Profile.objects.filter(user__username="charlie").exists())
        self.assertTrue(response.cookies[ACCESS_COOKIE_NAME]["httponly"])
        self.assertEqual(self.client.get(reverse("feed")).status_code, 200)

    def test_login_logout_and_djoser_jwt_api(self):
        self.client.cookies[ACCESS_COOKIE_NAME] = "invalid"
        self.client.cookies[REFRESH_COOKIE_NAME] = "invalid"
        login_response = self.client.post(
            reverse("login"),
            {"username": "alice", "password": "StrongPass123!"},
        )
        self.assertRedirects(login_response, reverse("feed"))
        self.assertTrue(login_response.cookies[ACCESS_COOKIE_NAME]["httponly"])
        self.assertEqual(self.client.get(reverse("feed")).status_code, 200)

        self.client.cookies.clear()
        token_response = self.client.post(
            "/auth/jwt/create/",
            {"username": "alice", "password": "StrongPass123!"},
        )
        self.assertEqual(token_response.status_code, 200)
        access_token = token_response.json()["access"]
        user_response = self.client.get(
            "/auth/users/me/",
            HTTP_AUTHORIZATION=f"Bearer {access_token}",
        )
        self.assertEqual(user_response.status_code, 200)
        self.assertEqual(user_response.json()["username"], "alice")

        self.authenticate(self.alice)
        refresh = RefreshToken(self.client.cookies[REFRESH_COOKIE_NAME].value)
        expired_access = refresh.access_token
        expired_access.set_exp(from_time=timezone.now() - timedelta(minutes=20))
        self.client.cookies[ACCESS_COOKIE_NAME] = str(expired_access)
        refresh_token = str(refresh)
        logout_response = self.client.post(reverse("logout"))
        self.assertEqual(str(logout_response.cookies[ACCESS_COOKIE_NAME]["max-age"]), "0")
        refresh_response = self.client.post("/auth/jwt/refresh/", {"refresh": refresh_token})
        self.assertEqual(refresh_response.status_code, 401)
        self.assertRedirects(self.client.get(reverse("feed")), f"{reverse('login')}?next={reverse('feed')}")

    def test_expired_access_cookie_refreshes_and_rotates_tokens(self):
        refresh = RefreshToken.for_user(self.alice)
        access = refresh.access_token
        access.set_exp(from_time=timezone.now() - timedelta(minutes=20))
        self.client.cookies[ACCESS_COOKIE_NAME] = str(access)
        self.client.cookies[REFRESH_COOKIE_NAME] = str(refresh)

        response = self.client.get(reverse("feed"))

        self.assertEqual(response.status_code, 200)
        self.assertIn(ACCESS_COOKIE_NAME, response.cookies)
        self.assertIn(REFRESH_COOKIE_NAME, response.cookies)
        self.assertNotEqual(response.cookies[REFRESH_COOKIE_NAME].value, str(refresh))

    def test_session_authentication_does_not_authenticate_the_site(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("feed"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_primary_pages_render_for_logged_in_users(self):
        self.authenticate(self.alice)
        for url in (
            reverse("feed"),
            reverse("analytics"),
            reverse("explore"),
            reverse("profile", args=["alice"]),
            reverse("edit_profile"),
            reverse("create_post"),
            reverse("notifications"),
            reverse("inbox"),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_feed_only_shows_own_and_followed_posts(self):
        Post.objects.create(author=self.alice, body="Alice's post")
        self.authenticate(self.alice)
        response = self.client.get(reverse("feed"))
        self.assertNotContains(response, "A post from Bob")
        Follow.objects.create(follower=self.alice, followed=self.bob)
        response = self.client.get(reverse("feed"))
        self.assertContains(response, "A post from Bob")

    def test_feed_paginates_posts(self):
        Post.objects.bulk_create(
            [Post(author=self.alice, body=f"Feed post {index}") for index in range(11)]
        )
        self.authenticate(self.alice)
        first_page = self.client.get(reverse("feed"))
        self.assertEqual(first_page.context["page_obj"].paginator.num_pages, 2)
        self.assertEqual(len(first_page.context["page_obj"].object_list), 10)
        self.assertContains(first_page, "Next →")
        second_page = self.client.get(reverse("feed"), {"page": 2})
        self.assertEqual(len(second_page.context["page_obj"].object_list), 1)

    def test_post_analytics_record_views_and_non_follower_reach(self):
        self.authenticate(self.alice)
        profile_url = reverse("profile", args=["bob"])
        response = self.client.get(profile_url)
        self.assertNotContains(response, "Post analytics")
        self.client.get(profile_url)
        view = PostView.objects.filter(post=self.post, viewer=self.alice).first()
        self.assertTrue(view.is_non_follower)
        self.assertEqual(PostView.objects.filter(post=self.post).count(), 2)
        self.client.post(reverse("toggle_like", args=[self.post.pk]))
        Comment.objects.create(post=self.post, author=self.alice, body="Great post")

        Follow.objects.create(follower=self.alice, followed=self.bob)
        self.client.get(profile_url)
        self.assertEqual(PostView.objects.filter(post=self.post).count(), 3)

        self.authenticate(self.bob)
        profile_response = self.client.get(reverse("profile", args=["bob"]))
        self.assertContains(profile_response, reverse("post_analytics", args=[self.post.pk]))
        response = self.client.get(reverse("post_analytics", args=[self.post.pk]))
        self.assertContains(response, "Post analytics")
        self.assertContains(response, "3 views")
        self.assertContains(response, "1 likes")
        self.assertContains(response, "1 comments")
        self.assertContains(response, "1 non-follower reach")

    def test_analytics_period_filters_data_and_non_owners_cannot_open_post_analytics(self):
        old_view = PostView.objects.create(post=self.post, viewer=self.alice, is_non_follower=True)
        PostView.objects.filter(pk=old_view.pk).update(created_at=timezone.now() - timedelta(days=40))
        self.authenticate(self.bob)
        response = self.client.get(reverse("analytics"), {"days": 30})
        self.assertEqual(response.context["days"], 30)
        self.assertEqual(len(response.context["metrics"][0]["points"]), 30)
        self.assertContains(response, "No activity in this period yet")
        response = self.client.get(reverse("analytics"), {"days": 60})
        self.assertEqual(len(response.context["metrics"][0]["points"]), 60)
        self.assertContains(response, "1 views")
        response = self.client.get(reverse("analytics"), {"days": 90})
        self.assertEqual(response.context["days"], 90)
        self.assertEqual(len(response.context["metrics"][0]["points"]), 90)

        self.authenticate(self.alice)
        response = self.client.get(reverse("post_analytics", args=[self.post.pk]))
        self.assertEqual(response.status_code, 404)

    def test_feed_has_one_post_composer_prompt_without_header_button(self):
        self.authenticate(self.alice)
        response = self.client.get(reverse("feed"))
        self.assertContains(response, "What’s on your mind, alice?")
        self.assertNotContains(response, "Write a post")

    def test_explore_paginates_discovered_users(self):
        for index in range(13):
            User.objects.create_user(username=f"discover{index:02d}", password="StrongPass123!")
        self.authenticate(self.alice)
        first_page = self.client.get(reverse("explore"))
        self.assertEqual(first_page.context["page_obj"].paginator.num_pages, 2)
        self.assertEqual(len(first_page.context["page_obj"].object_list), 12)
        second_page = self.client.get(reverse("explore"), {"page": 2})
        self.assertEqual(len(second_page.context["page_obj"].object_list), 2)

    def test_create_image_post_and_remove_its_uploaded_file_on_delete(self):
        self.authenticate(self.alice)
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            image_data = BytesIO()
            Image.new("RGB", (1, 1), color="green").save(image_data, format="PNG")
            image = SimpleUploadedFile("small.png", image_data.getvalue(), content_type="image/png")
            response = self.client.post(reverse("create_post"), {"body": "", "image": image})
            self.assertRedirects(response, reverse("feed"))
            post = Post.objects.get(author=self.alice)
            self.assertTrue(post.image)
            saved_path = post.image.path
            self.assertContains(self.client.get(reverse("feed")), "media/posts/")
            self.client.post(reverse("delete_post", args=[post.pk]))
            self.assertFalse(Post.objects.filter(pk=post.pk).exists())
            self.assertFalse(os.path.exists(saved_path))

    def test_users_can_only_edit_their_own_posts(self):
        self.authenticate(self.alice)
        response = self.client.get(reverse("edit_post", args=[self.post.pk]))
        self.assertEqual(response.status_code, 404)

    def test_post_create_edit_and_delete(self):
        self.authenticate(self.alice)
        response = self.client.get(reverse("create_post"))
        self.assertContains(response, 'aria-label="Choose an emoji"')
        response = self.client.post(reverse("create_post"), {"body": "My first post"})
        post = Post.objects.get(author=self.alice)
        self.assertRedirects(response, reverse("feed"))
        response = self.client.post(reverse("edit_post", args=[post.pk]), {"body": "An updated post"})
        self.assertRedirects(response, reverse("feed"))
        post.refresh_from_db()
        self.assertEqual(post.body, "An updated post")
        response = self.client.post(reverse("delete_post", args=[post.pk]))
        self.assertRedirects(response, reverse("feed"))
        self.assertFalse(Post.objects.filter(pk=post.pk).exists())

    def test_like_and_comment_are_jwt_protected_and_unique(self):
        self.authenticate(self.alice)
        like_url = reverse("toggle_like", args=[self.post.pk])
        self.client.post(like_url)
        self.client.post(like_url)
        self.assertFalse(Like.objects.filter(user=self.alice, post=self.post).exists())
        self.assertEqual(PostLikeEvent.objects.filter(user=self.alice, post=self.post).count(), 1)
        self.client.post(reverse("add_comment", args=[self.post.pk]), {"body": "Nice post"})
        self.assertEqual(Comment.objects.filter(post=self.post, author=self.alice).count(), 1)

    def test_like_does_not_redirect_to_an_external_site(self):
        self.authenticate(self.alice)
        response = self.client.post(
            reverse("toggle_like", args=[self.post.pk]),
            {"next": "https://example.com"},
        )
        self.assertRedirects(response, reverse("feed"))

    def test_follow_toggle_does_not_allow_self_follow(self):
        self.authenticate(self.alice)
        self.client.post(reverse("toggle_follow", args=["alice"]))
        self.assertFalse(Follow.objects.filter(follower=self.alice, followed=self.alice).exists())
        self.client.post(reverse("toggle_follow", args=["bob"]))
        self.assertTrue(Follow.objects.filter(follower=self.alice, followed=self.bob).exists())

    def test_new_follow_creates_readable_notification_and_follow_back(self):
        self.authenticate(self.alice)
        self.client.post(reverse("toggle_follow", args=["bob"]))
        notification = FollowNotification.objects.get(recipient=self.bob, actor=self.alice)
        self.assertIsNone(notification.read_at)

        self.authenticate(self.bob)
        response = self.client.get(reverse("notifications"))
        self.assertContains(response, "alice")
        self.assertContains(response, "Follow back")
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)

        response = self.client.post(
            reverse("toggle_follow", args=["alice"]),
            {"next": reverse("notifications")},
        )
        self.assertRedirects(response, reverse("notifications"))
        self.assertTrue(Follow.objects.filter(follower=self.bob, followed=self.alice).exists())

    def test_direct_messages_require_mutual_follows_and_update_read_status(self):
        self.authenticate(self.alice)
        url = reverse("direct_message", args=["bob"])
        response = self.client.post(url, {"body": "Hello Bob"})
        self.assertRedirects(response, reverse("profile", args=["bob"]))
        self.assertFalse(DirectMessage.objects.exists())

        Follow.objects.create(follower=self.alice, followed=self.bob)
        Follow.objects.create(follower=self.bob, followed=self.alice)
        self.assertContains(self.client.get(url), 'aria-label="Choose an emoji"')
        response = self.client.post(url, {"body": "Hello Bob"})
        self.assertRedirects(response, url)
        message = DirectMessage.objects.get()
        self.assertEqual(message.sender, self.alice)
        self.assertContains(self.client.get(reverse("inbox")), "bob")
        self.assertContains(self.client.get(url), "Hello Bob")

        self.authenticate(self.bob)
        response = self.client.get(reverse("feed"))
        self.assertEqual(response.context["unread_direct_messages"], 1)
        self.assertContains(response, 'aria-label="1 unread messages"')
        self.client.get(reverse("direct_message", args=["alice"]))
        message.refresh_from_db()
        self.assertIsNotNone(message.read_at)
        response = self.client.get(reverse("feed"))
        self.assertEqual(response.context["unread_direct_messages"], 0)
        self.assertNotContains(response, 'class="notification-badge">1</span>')

    def test_notification_counts_endpoint_returns_unread_counts(self):
        Follow.objects.create(follower=self.alice, followed=self.bob)
        Follow.objects.create(follower=self.bob, followed=self.alice)
        conversation = Conversation.objects.create(
            participant_1_id=min(self.alice.pk, self.bob.pk),
            participant_2_id=max(self.alice.pk, self.bob.pk),
        )
        DirectMessage.objects.create(conversation=conversation, sender=self.bob, body="Unread")
        FollowNotification.objects.create(recipient=self.alice, actor=self.bob)
        self.authenticate(self.alice)
        response = self.client.get(reverse("notification_counts"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"unread_follow_notifications": 1, "unread_direct_messages": 1})

    def test_direct_messages_are_inaccessible_after_mutual_follow_ends(self):
        Follow.objects.create(follower=self.alice, followed=self.bob)
        Follow.objects.create(follower=self.bob, followed=self.alice)
        conversation = Conversation.objects.create(
            participant_1_id=min(self.alice.pk, self.bob.pk),
            participant_2_id=max(self.alice.pk, self.bob.pk),
        )
        DirectMessage.objects.create(conversation=conversation, sender=self.alice, body="only-alice-bob-secret")
        Follow.objects.filter(follower=self.bob, followed=self.alice).delete()

        self.authenticate(self.alice)
        response = self.client.get(reverse("direct_message", args=["bob"]))
        self.assertRedirects(response, reverse("profile", args=["bob"]))
        response = self.client.get(reverse("inbox"))
        self.assertNotContains(response, "only-alice-bob-secret")
        self.assertEqual(response.context["unread_direct_messages"], 0)
