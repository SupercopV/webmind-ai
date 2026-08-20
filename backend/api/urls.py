from django.urls import path
from api import views

urlpatterns = [
    path('health/', views.health_check, name='health_check'),
    path('analyze/', views.analyze_website_view, name='analyze'),
    path('analyze/<uuid:id>/', views.get_analysis_view, name='get_analysis'),
    path('chat/', views.chat_view, name='chat'),
    path('agent/chat/', views.agent_chat_view, name='agent_chat'),
    path('sources/<uuid:id>/', views.get_sources_view, name='get_sources'),
]
