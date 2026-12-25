from django.contrib.auth.models import User
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from .models import Post, Profile


@receiver(post_save, sender=User)
def create_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.create(user=instance)


@receiver(pre_save, sender=Post)
def remove_replaced_post_image(sender, instance, **kwargs):
    if not instance.pk:
        return
    try:
        previous_image = sender.objects.get(pk=instance.pk).image
    except sender.DoesNotExist:
        return
    if previous_image and previous_image.name != instance.image.name:
        previous_image.delete(save=False)


@receiver(post_delete, sender=Post)
def remove_deleted_post_image(sender, instance, **kwargs):
    if instance.image:
        instance.image.delete(save=False)
