from django.urls import path

from agent_app.views import (
    AskQuestionView,
    DocumentDetailView,
    DocumentListCreateView,
    DocumentReprocessView,
    TestView,
)

urlpatterns = [
    path("agent/test/", TestView.as_view(), name="test"),
    path("documents/", DocumentListCreateView.as_view(), name="document-list"),
    path("documents/<int:pk>/", DocumentDetailView.as_view(), name="document-detail"),
    path(
        "documents/<int:pk>/reprocess/",
        DocumentReprocessView.as_view(),
        name="document-reprocess",
    ),
    path("documents/<int:pk>/ask/", AskQuestionView.as_view(), name="document-ask"),
]
