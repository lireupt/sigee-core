from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import DefaultPagination
from users.models import Notification
from users.serializers import NotificationSerializer


class NotificationListView(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer
    pagination_class = DefaultPagination

    def _invalid_actionable_notification_ids(self):
        if not hasattr(self, "_invalid_actionable_ids_cache"):
            from users.services.notifications import invalid_current_actionable_notification_ids_for_user

            self._invalid_actionable_ids_cache = set(
                invalid_current_actionable_notification_ids_for_user(self.request.user)
            )
        return self._invalid_actionable_ids_cache

    def get_queryset(self):
        qs = (
            Notification.objects.filter(recipient=self.request.user, deleted_at__isnull=True)
            .only(
                "id",
                "recipient",
                "type",
                "title",
                "message",
                "link",
                "metadata",
                "is_read",
                "created_at",
                "read_at",
                "deleted_at",
            )
            .order_by("-created_at")
        )
        is_read = (self.request.query_params.get("is_read") or "").strip().lower()
        if is_read in {"true", "false"}:
            qs = qs.filter(is_read=(is_read == "true"))
            if is_read == "false":
                stale_ids = self._invalid_actionable_notification_ids()
                if stale_ids:
                    qs = qs.exclude(id__in=stale_ids)
        return qs

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["invalid_actionable_notification_ids"] = self._invalid_actionable_notification_ids()
        return context


class NotificationUnreadCountView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from users.services.notifications import invalid_current_actionable_notification_ids_for_user

        qs = Notification.objects.filter(
            recipient=request.user,
            is_read=False,
            deleted_at__isnull=True,
        )
        stale_ids = invalid_current_actionable_notification_ids_for_user(request.user)
        if stale_ids:
            qs = qs.exclude(id__in=stale_ids)
        return Response({
            "unread_count": qs.count()
        })


class NotificationMarkReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, notification_id: int):
        from users.services.notifications import mark_notification_read

        notification = get_object_or_404(
            Notification,
            pk=notification_id,
            recipient=request.user,
            deleted_at__isnull=True,
        )
        mark_notification_read(notification)
        return Response(NotificationSerializer(notification).data)


class NotificationMarkAllReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        now = timezone.now()
        Notification.objects.filter(recipient=request.user, is_read=False, deleted_at__isnull=True).update(
            is_read=True,
            read_at=now,
            updated_at=now,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class NotificationDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, notification_id: int):
        from users.services.notifications import soft_delete_notification

        notification = get_object_or_404(
            Notification,
            pk=notification_id,
            recipient=request.user,
            deleted_at__isnull=True,
        )
        soft_delete_notification(notification)
        return Response(status=status.HTTP_204_NO_CONTENT)


class NotificationDeleteReadView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request):
        now = timezone.now()
        updated = Notification.objects.filter(
            recipient=request.user,
            is_read=True,
            deleted_at__isnull=True,
        ).update(deleted_at=now, updated_at=now)
        return Response({"deleted": updated}, status=status.HTTP_200_OK)
