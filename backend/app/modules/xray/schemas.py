from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.modules.xray.config import MAX_IMAGE_EDGE, MAX_IMAGE_PIXELS, MAX_STORED_BYTES

NO_STORE_HEADERS = {"Cache-Control": "no-store"}
IMAGE_CONTENT_HEADERS = {**NO_STORE_HEADERS, "X-Content-Type-Options": "nosniff"}

ImageEdge = Annotated[int, Field(strict=True, ge=1, le=MAX_IMAGE_EDGE)]
UnitNumber = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]
PositiveUnitNumber = Annotated[
    float, Field(strict=True, gt=0, le=1, allow_inf_nan=False)
]


class XrayModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ImageMetadata(XrayModel):
    imageId: UUID
    mediaType: Literal["image/png"]
    sizeBytes: Annotated[int, Field(strict=True, ge=1, le=MAX_STORED_BYTES)]
    width: ImageEdge
    height: ImageEdge
    paConfirmed: Literal[True]
    uploadedAt: AwareDatetime
    uploadedBy: UUID
    sourceOrientation: Annotated[int, Field(strict=True, ge=1, le=8)]

    @model_validator(mode="after")
    def check_area(self):
        if self.width * self.height > MAX_IMAGE_PIXELS:
            raise ValueError("Image exceeds the pixel limit.")
        return self


class CurrentImageResponse(XrayModel):
    image: ImageMetadata | None


class ImageResponse(XrayModel):
    image: ImageMetadata


class AnalysisRequest(XrayModel):
    intent: Literal["run", "retry"]


class Provider(XrayModel):
    kind: Literal["mock"]
    id: Annotated[str, Field(pattern=r"\S")]
    version: Annotated[str, Field(pattern=r"\S")]


class Roi(XrayModel):
    id: Annotated[str, Field(min_length=1)]
    x: UnitNumber
    y: UnitNumber
    width: PositiveUnitNumber
    height: PositiveUnitNumber

    @model_validator(mode="after")
    def check_bounds(self):
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError("ROI falls outside the image.")
        return self


class Prediction(XrayModel):
    label: Literal["Cardiomegaly", "Pleural Effusion", "Lung Opacity"]
    score: UnitNumber
    rois: list[Roi]


class NotStarted(XrayModel):
    imageId: UUID
    status: Literal["not_started"]


class InProgress(XrayModel):
    imageId: UUID
    status: Literal["in_progress"]
    provider: Provider


class Succeeded(XrayModel):
    imageId: UUID
    status: Literal["succeeded"]
    provider: Provider
    processedAt: AwareDatetime
    predictions: Annotated[list[Prediction], Field(min_length=3, max_length=3)]

    @model_validator(mode="after")
    def check_predictions(self):
        if len({prediction.label for prediction in self.predictions}) != 3:
            raise ValueError("Prediction labels must be unique.")
        ids = [roi.id for prediction in self.predictions for roi in prediction.rois]
        if len(set(ids)) != len(ids):
            raise ValueError("ROI IDs must be unique.")
        return self


class NoFixture(XrayModel):
    imageId: UUID
    status: Literal["no_fixture"]
    provider: Provider
    processedAt: AwareDatetime


class AnalysisError(XrayModel):
    code: Literal["INVALID_FIXTURE", "PROCESSING_UNAVAILABLE", "PROCESSING_INTERRUPTED"]
    retryable: Annotated[bool, Field(strict=True)]


class Failed(XrayModel):
    imageId: UUID
    status: Literal["failed"]
    provider: Provider
    processedAt: AwareDatetime
    error: AnalysisError


Analysis = Annotated[
    NotStarted | InProgress | Succeeded | NoFixture | Failed,
    Field(discriminator="status"),
]
