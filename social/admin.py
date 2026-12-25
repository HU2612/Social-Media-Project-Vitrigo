from django.contrib import admin

from .models import Comment, Conversation, DirectMessage, Follow, FollowNotification, Like, Post, Profile


admin.site.register(Profile)
admin.site.register(Follow)
admin.site.register(FollowNotification)
admin.site.register(Conversation)
admin.site.register(DirectMessage)
admin.site.register(Like)
admin.site.register(Comment)


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("author", "created_at", "body")
    search_fields = ("author__username", "body")
