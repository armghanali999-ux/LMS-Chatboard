from django.urls import path

from . import views

app_name = "chatbot"

urlpatterns = [
    path("", views.chat_home, name="home"),
    path("widget/history/", views.widget_history, name="widget_history"),
    path("widget/new/", views.widget_new, name="widget_new"),
    path("widget/send/", views.widget_send, name="widget_send"),
    path("new/", views.new_conversation, name="new"),
    path("<int:pk>/", views.conversation_detail, name="conversation"),
    path("<int:pk>/send/", views.send_message, name="send"),
]
