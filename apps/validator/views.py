from logs.models import ManualDataUpload
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.views import APIView, Response, status
from sushi.models import SushiFetchAttempt

from .models import ValidatorAPIKey
from .serializers import ValidatorAPIKeySerializer


class ValidatorAPIKeyView(APIView):
    def get(self, request):
        """
        We do not want to expose the API key to the user, so we return a simple boolean indicating
        whether the API key is present or not.
        This endpoint is mostly used to check if the user has an API key based on the status code.
        """
        if not ValidatorAPIKey.objects.filter(user=request.user).exists():
            return Response({"error": "No API key found"}, status=status.HTTP_404_NOT_FOUND)
        return Response({"api_key_present": True}, status=status.HTTP_200_OK)

    def post(self, request):
        """
        Create a new API key for the user.
        """
        if ValidatorAPIKey.objects.filter(user=request.user).exists():
            return Response({"error": "API key already exists"}, status=status.HTTP_400_BAD_REQUEST)
        serializer = ValidatorAPIKeySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ValidatorAPIKey.objects.create(
            user=request.user, api_key=serializer.validated_data["api_key"]
        )
        return Response({"api_key_present": True}, status=status.HTTP_201_CREATED)

    def patch(self, request):
        """
        Update the API key for the user.
        """
        try:
            key = ValidatorAPIKey.objects.get(user=request.user)
        except ValidatorAPIKey.DoesNotExist:
            return Response({"error": "API key not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = ValidatorAPIKeySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key.api_key = serializer.validated_data["api_key"]
        key.save()
        return Response({"api_key_present": True}, status=status.HTTP_200_OK)


class ValidatorUploadSushiFetchAttemptView(APIView):
    def post(self, request, attempt_id: int):
        """
        Upload a Sushi fetch attempt to the validator.
        """
        try:
            api_key = ValidatorAPIKey.objects.get(user=request.user)
        except ValidatorAPIKey.DoesNotExist as e:
            raise ValidationError("No API key registered for this user") from e
        accessible_fas = SushiFetchAttempt.objects.filter(
            credentials__organization__in=request.user.admin_organizations()
        )
        # we do not want to leak information about the existence of the attempt
        # so we return a 404 error if the attempt is not accessible
        fetch_attempt = get_object_or_404(accessible_fas, pk=attempt_id)
        validation_id = api_key.upload_attempt_to_validator(fetch_attempt)
        return Response(
            {"validation_url": api_key.validation_id_to_url(validation_id)},
            status=status.HTTP_200_OK,
        )


class ValidatorUploadManualDataUploadView(APIView):
    def post(self, request, mdu_id: int):
        """
        Upload a manual data upload to the validator.
        """
        try:
            api_key = ValidatorAPIKey.objects.get(user=request.user)
        except ValidatorAPIKey.DoesNotExist as e:
            raise ValidationError("No API key registered for this user") from e
        accessible_mdus = ManualDataUpload.objects.filter(
            organization__in=request.user.admin_organizations()
        )
        mdu = get_object_or_404(accessible_mdus, pk=mdu_id)
        validation_id = api_key.upload_mdu_to_validator(mdu)
        return Response(
            {"validation_url": api_key.validation_id_to_url(validation_id)},
            status=status.HTTP_200_OK,
        )
