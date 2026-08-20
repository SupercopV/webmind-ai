from rest_framework import serializers
from api.models import Analysis, Source, ChatMessage

class AnalysisSerializer(serializers.ModelSerializer):
    class Meta:
        model = Analysis
        fields = ['id', 'url', 'title', 'created_at', 'status', 'page_count', 'chunk_count']
        read_only_fields = ['id', 'title', 'created_at', 'status', 'page_count', 'chunk_count']

class SourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Source
        fields = ['id', 'url', 'title', 'created_at']

class ChatMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChatMessage
        fields = ['id', 'question', 'answer', 'created_at']
