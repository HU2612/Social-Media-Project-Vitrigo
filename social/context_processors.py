from django.db.models import Count, Exists, OuterRef, Q

from .models import Conversation, Follow, FollowNotification


def social_counts(request):
    if not request.user.is_authenticated:
        return {"unread_follow_notifications": 0, "unread_direct_messages": 0}
    user = request.user
    mutual_conversations = (
        Conversation.objects.filter(Q(participant_1=user) | Q(participant_2=user))
        .annotate(
            first_follows_second=Exists(
                Follow.objects.filter(follower=OuterRef("participant_1"), followed=OuterRef("participant_2"))
            ),
            second_follows_first=Exists(
                Follow.objects.filter(follower=OuterRef("participant_2"), followed=OuterRef("participant_1"))
            ),
        )
        .filter(first_follows_second=True, second_follows_first=True)
    )
    unread_direct_messages = mutual_conversations.aggregate(
        count=Count(
            "direct_messages",
            filter=Q(direct_messages__read_at__isnull=True) & ~Q(direct_messages__sender=user),
        )
    )["count"]
    return {
        "unread_follow_notifications": FollowNotification.objects.filter(recipient=user, read_at__isnull=True).count(),
        "unread_direct_messages": unread_direct_messages or 0,
    }
