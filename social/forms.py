from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Comment, DirectMessage, Post, Profile


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")


class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ("body", "image")
        widgets = {
            "body": forms.Textarea(
                attrs={"rows": 4, "placeholder": "What would you like to share?", "maxlength": 1000}
            ),
            "image": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        }

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if image and image.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Images must be 5 MB or smaller.")
        return image

    def clean(self):
        cleaned_data = super().clean()
        if not cleaned_data.get("body") and not cleaned_data.get("image"):
            raise forms.ValidationError("Add some text or choose an image for your post.")
        return cleaned_data


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ("body",)
        widgets = {"body": forms.TextInput(attrs={"placeholder": "Write a comment...", "maxlength": 500})}


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("bio",)
        widgets = {"bio": forms.TextInput(attrs={"placeholder": "A little about you", "maxlength": 180})}


class DirectMessageForm(forms.ModelForm):
    class Meta:
        model = DirectMessage
        fields = ("body",)
        widgets = {
            "body": forms.Textarea(
                attrs={"rows": 2, "placeholder": "Write a message...", "maxlength": 2000}
            )
        }
