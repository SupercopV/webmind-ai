from rest_framework import serializers
from api.models import Analysis, Source, ChatMessage

class AnalysisSerializer(serializers.ModelSerializer):
    progress = serializers.SerializerMethodField()
    message = serializers.SerializerMethodField()

    class Meta:
        model = Analysis
        fields = ['id', 'url', 'title', 'created_at', 'status', 'page_count', 'chunk_count', 'progress', 'message', 'error_message']
        read_only_fields = ['id', 'title', 'created_at', 'status', 'page_count', 'chunk_count', 'progress', 'message', 'error_message']

    def get_progress(self, obj):
        if obj.status == 'pending':
            return 5
        elif obj.status == 'processing':
            return 50
        elif obj.status == 'completed':
            return 100
        elif obj.status == 'failed':
            return 100
        return 0

    def get_message(self, obj):
        if obj.status == 'pending':
            return "Waiting to start..."
        elif obj.status == 'processing':
            return "Indexing website..."
        elif obj.status == 'completed':
            return "Website indexed successfully."
        elif obj.status == 'failed':
            return obj.error_message or "Indexing failed."
        return ""

class SourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Source
        fields = ['id', 'url', 'title', 'created_at']

class ChatMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChatMessage
        fields = ['id', 'question', 'answer', 'created_at']
