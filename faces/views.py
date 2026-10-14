from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsEmployee
from attendance.serializers import EnrollInputSerializer
from config.exceptions import error_response
from config.throttles import EnrollThrottle

from .services import enroll_employee


class EnrollView(APIView):
    """Yuzni ro'yxatdan o'tkazish: 3–5 rasm + lokatsiya (faqat filial radiusida)."""

    permission_classes = [IsEmployee]
    parser_classes = [MultiPartParser]
    throttle_classes = [EnrollThrottle]

    @extend_schema(request={"multipart/form-data": EnrollInputSerializer}, responses={204: None})
    def post(self, request):
        data = request.data.copy()
        data.setlist("photos", request.FILES.getlist("photos"))
        serializer = EnrollInputSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        photos = [photo.read() for photo in serializer.validated_data["photos"]]
        result = enroll_employee(request.user.employee, photos, serializer.to_location())
        if not result.success:
            return error_response(result.reason, result.message, status.HTTP_422_UNPROCESSABLE_ENTITY, result.details)
        return Response(status=status.HTTP_204_NO_CONTENT)
