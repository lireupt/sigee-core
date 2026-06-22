from django.db.models import Case, IntegerField, Value, When
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from users.models import SchoolYear
from users.permissions import CanManagePlatformAdmins
from users.serializers import SchoolYearAdminSerializer
from users.services.school_year_management import (
    activate_school_year,
    close_school_year,
    update_school_year,
)


class SchoolYearListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        years = (
            SchoolYear.objects.annotate(
                _status_order=Case(
                    When(status=SchoolYear.STATUS_ACTIVE, then=Value(0)),
                    default=Value(1),
                    output_field=IntegerField(),
                )
            )
            .order_by("_status_order", "-starts_on", "-id")
            .values("id", "code", "starts_on", "ends_on", "status")
        )
        return Response(list(years))


class PlatformAdminSchoolYearListCreateView(APIView):
    permission_classes = [CanManagePlatformAdmins]

    def get(self, request):
        years = (
            SchoolYear.objects.annotate(
                _status_order=Case(
                    When(status=SchoolYear.STATUS_ACTIVE, then=Value(0)),
                    default=Value(1),
                    output_field=IntegerField(),
                )
            )
            .order_by("_status_order", "-starts_on", "-id")
        )
        serializer = SchoolYearAdminSerializer(years, many=True)
        return Response(serializer.data)

    def post(self, request):
        serializer = SchoolYearAdminSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        return Response(SchoolYearAdminSerializer(instance).data, status=status.HTTP_201_CREATED)


class PlatformAdminSchoolYearDetailView(APIView):
    permission_classes = [CanManagePlatformAdmins]

    def patch(self, request, school_year_id):
        school_year = get_object_or_404(SchoolYear, pk=school_year_id)
        serializer = SchoolYearAdminSerializer(school_year, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = update_school_year(school_year, serializer.validated_data)
        return Response(SchoolYearAdminSerializer(updated).data)


class PlatformAdminSchoolYearActivateView(APIView):
    permission_classes = [CanManagePlatformAdmins]

    def post(self, request, school_year_id):
        school_year = get_object_or_404(SchoolYear, pk=school_year_id)
        updated = activate_school_year(school_year, actor=request.user)
        return Response(SchoolYearAdminSerializer(updated).data)


class PlatformAdminSchoolYearCloseView(APIView):
    permission_classes = [CanManagePlatformAdmins]

    def post(self, request, school_year_id):
        school_year = get_object_or_404(SchoolYear, pk=school_year_id)
        updated = close_school_year(school_year, actor=request.user)
        return Response(SchoolYearAdminSerializer(updated).data)
