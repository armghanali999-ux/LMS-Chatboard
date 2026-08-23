from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .forms import ChatMessageForm
from .models import ChatMessage, Conversation
from .services import (
    ChatbotError,
    MissingConfigurationError,
    ProviderAccessDeniedError,
    ProviderAuthenticationError,
    ProviderUnavailableError,
    answer_question,
    local_academic_answer,
)
from .templatetags.chat_markdown import safe_markdown


def _conversation_for_user(user, pk):
    return get_object_or_404(Conversation.objects.prefetch_related("messages"), pk=pk, owner=user)


def _is_throttled(user):
    since = timezone.now() - timedelta(seconds=settings.CHATBOT_RATE_LIMIT_WINDOW_SECONDS)
    return ChatMessage.objects.filter(
        conversation__owner=user,
        role=ChatMessage.Role.USER,
        created_at__gte=since,
    ).count() >= settings.CHATBOT_RATE_LIMIT_REQUESTS


def _widget_conversation(request):
    conversation_id = request.session.get("chat_widget_conversation_id")
    conversation = Conversation.objects.filter(pk=conversation_id, owner=request.user).first()
    if conversation is None:
        conversation = Conversation.objects.create(owner=request.user, title="Quick assistant chat")
        request.session["chat_widget_conversation_id"] = conversation.pk
    return conversation


@login_required
def chat_home(request):
    conversations = Conversation.objects.filter(owner=request.user)[:20]
    return render(
        request,
        "chatbot/chat.html",
        {"conversations": conversations, "conversation": None, "form": ChatMessageForm()},
    )


@login_required
def new_conversation(request):
    if request.method == "POST":
        conversation = Conversation.objects.create(owner=request.user)
        return redirect("chatbot:conversation", pk=conversation.pk)
    return redirect("chatbot:home")


@login_required
def conversation_detail(request, pk):
    conversation = _conversation_for_user(request.user, pk)
    conversations = Conversation.objects.filter(owner=request.user)[:20]
    return render(
        request,
        "chatbot/chat.html",
        {"conversations": conversations, "conversation": conversation, "form": ChatMessageForm()},
    )


@login_required
def send_message(request, pk):
    conversation = _conversation_for_user(request.user, pk)
    if request.method != "POST":
        return redirect("chatbot:conversation", pk=pk)
    form = ChatMessageForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter a message of 1,000 characters or fewer.")
        return redirect("chatbot:conversation", pk=pk)

    if _is_throttled(request.user):
        messages.error(request, "Too many chat requests. Please wait a moment and try again.")
        return redirect("chatbot:conversation", pk=pk)

    question = form.cleaned_data["message"]
    history = list(conversation.messages.values("role", "content"))[-settings.CHATBOT_HISTORY_LIMIT :]
    ChatMessage.objects.create(conversation=conversation, role=ChatMessage.Role.USER, content=question)
    if conversation.title == "New conversation":
        conversation.title = question[:77] + ("…" if len(question) > 77 else "")
        conversation.save(update_fields=["title", "updated_at"])
    else:
        conversation.save(update_fields=["updated_at"])
    try:
        answer = answer_question(request.user, question, history)
    except (MissingConfigurationError, ProviderAuthenticationError, ProviderAccessDeniedError, ProviderUnavailableError):
        answer = local_academic_answer(request.user, question)
        messages.warning(request, "The AI provider is unavailable, so a local authorized-data answer was used.")
    except ChatbotError as exc:
        messages.error(request, exc.user_message)
        return redirect("chatbot:conversation", pk=pk)
    ChatMessage.objects.create(
        conversation=conversation,
        role=ChatMessage.Role.ASSISTANT,
        content=answer,
    )
    conversation.save(update_fields=["updated_at"])
    return redirect("chatbot:conversation", pk=pk)


@login_required
@require_GET
def widget_history(request):
    conversation = _widget_conversation(request)
    recent = list(conversation.messages.values("role", "content").order_by("-created_at", "-pk")[:8])
    recent.reverse()
    return JsonResponse(
        {
            "messages": [
                {"role": item["role"], "html": str(safe_markdown(item["content"]))}
                for item in recent
            ],
            "conversation_url": reverse("chatbot:conversation", args=[conversation.pk]),
        }
    )


@login_required
@require_POST
def widget_new(request):
    conversation = Conversation.objects.create(owner=request.user, title="Quick assistant chat")
    request.session["chat_widget_conversation_id"] = conversation.pk
    return JsonResponse({"ok": True, "conversation_url": reverse("chatbot:conversation", args=[conversation.pk])})


@login_required
@require_POST
def widget_send(request):
    form = ChatMessageForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"error": "Enter a message of 1,000 characters or fewer."}, status=400)
    if _is_throttled(request.user):
        return JsonResponse({"error": "Too many chat requests. Please wait and try again."}, status=429)
    conversation = _widget_conversation(request)
    question = form.cleaned_data["message"]
    history = list(conversation.messages.values("role", "content"))[-settings.CHATBOT_HISTORY_LIMIT :]
    ChatMessage.objects.create(conversation=conversation, role=ChatMessage.Role.USER, content=question)
    if conversation.title == "Quick assistant chat":
        conversation.title = question[:77] + ("..." if len(question) > 77 else "")
    try:
        answer = answer_question(request.user, question, history)
    except (MissingConfigurationError, ProviderAuthenticationError, ProviderAccessDeniedError, ProviderUnavailableError):
        answer = local_academic_answer(request.user, question)
    except ChatbotError as exc:
        return JsonResponse({"error": exc.user_message}, status=503)
    ChatMessage.objects.create(conversation=conversation, role=ChatMessage.Role.ASSISTANT, content=answer)
    conversation.save(update_fields=["updated_at"])
    return JsonResponse(
        {
            "user_html": str(safe_markdown(question)),
            "assistant_html": str(safe_markdown(answer)),
            "conversation_url": reverse("chatbot:conversation", args=[conversation.pk]),
        }
    )
