"""Deterministic rule-based preliminary report generator (Mock AI)."""

from pydantic import ValidationError

from app.modules.reports.schemas import (
    ChecklistItem,
    EvidenceReference,
    Gap,
    Generator,
    Label,
    MedicalFact,
    MedicalGroup,
    ReportContent,
    ReportStatement,
    SourceSnapshot,
    SourceState,
    XrayEvidence,
)

SUPPORTED_SCHEMA_VERSION = 1
DEFAULT_GENERATOR_ID = "mock"
DEFAULT_GENERATOR_VERSION = "1"

PRELIMINARY_MOCK_WARNING = (
    "Báo cáo sơ bộ do Mock AI tổng hợp để hỗ trợ bác sĩ chuẩn bị hội chẩn; "
    "không phải chẩn đoán xác định, không thay thế đánh giá lâm sàng và "
    "không đưa ra chỉ định điều trị."
)

_MEDICAL_GROUP_ORDER: tuple[MedicalGroup, ...] = (
    "symptoms",
    "medical_history",
    "medications",
    "allergies",
    "lab_test_times",
)

_MEDICAL_GROUP_LABELS: dict[MedicalGroup, str] = {
    "symptoms": "Triệu chứng",
    "medical_history": "Tiền sử",
    "medications": "Thuốc",
    "allergies": "Dị ứng",
    "lab_test_times": "Thời điểm xét nghiệm",
}

_XRAY_LABEL_ORDER: tuple[Label, ...] = (
    "Cardiomegaly",
    "Pleural Effusion",
    "Lung Opacity",
)

_MEDICAL_STATE_CHECKLIST: dict[str, str] = {
    "missing": (
        "Hồ sơ bệnh án chưa được tải lên; cần bổ sung tài liệu hoặc "
        "ghi nhận thông tin trực tiếp khi hội chẩn."
    ),
    "not_processed": (
        "Hồ sơ bệnh án đã tải nhưng chưa được trích xuất; cần kích hoạt "
        "xử lý hoặc đối chiếu trực tiếp tài liệu PDF gốc."
    ),
    "in_progress": (
        "Hồ sơ bệnh án đang được xử lý; cần kiểm tra lại sau khi hoàn tất "
        "hoặc đối chiếu trực tiếp tài liệu PDF gốc."
    ),
    "no_fixture": (
        "Hồ sơ bệnh án chưa được Mock AI hỗ trợ; bác sĩ cần tự rà soát "
        "tài liệu PDF gốc."
    ),
    "failed": (
        "Quá trình trích xuất hồ sơ gặp lỗi; cần thử xử lý lại hoặc "
        "đối chiếu trực tiếp tài liệu PDF gốc."
    ),
}

_XRAY_STATE_CHECKLIST: dict[str, str] = {
    "missing": (
        "Ảnh X-quang ngực thẳng chưa được tải lên; cần kiểm tra lại việc "
        "cung cấp ảnh trước khi hội chẩn."
    ),
    "not_processed": (
        "Ảnh X-quang đã tải nhưng chưa được phân tích; cần chạy phân tích "
        "hoặc bác sĩ tự xem ảnh gốc."
    ),
    "in_progress": (
        "Ảnh X-quang đang được phân tích; cần chờ hoàn tất hoặc bác sĩ tự xem ảnh gốc."
    ),
    "no_fixture": (
        "Ảnh X-quang chưa được Mock AI hỗ trợ; bác sĩ cần tự đánh giá "
        "trực tiếp trên ảnh gốc."
    ),
    "failed": (
        "Quá trình phân tích ảnh X-quang gặp lỗi; cần thử lại hoặc bác sĩ "
        "tự đánh giá trực tiếp trên ảnh gốc."
    ),
}


class NoValidSourceError(ValueError):
    """Raised when neither medical record nor X-ray has a valid result."""


def _validate_snapshot(snapshot: SourceSnapshot) -> SourceSnapshot:
    if not isinstance(snapshot, SourceSnapshot):
        raise TypeError("Expected a SourceSnapshot instance.")
    try:
        validated = SourceSnapshot.model_validate(snapshot.model_dump())
    except ValidationError:
        raise
    if validated.schemaVersion != SUPPORTED_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported snapshot schemaVersion: {validated.schemaVersion}."
        )
    return validated


def _build_medical_section(
    state: SourceState,
    facts: list[MedicalFact],
    incomplete: list[MedicalGroup],
    statements: list[ReportStatement],
    gaps: list[Gap],
    checklist: list[ChecklistItem],
    evidence: list[EvidenceReference],
) -> None:
    if state not in ("valid", "partial"):
        for group in _MEDICAL_GROUP_ORDER:
            gaps.append(Gap(group=group, reason=state))
        checklist.append(
            ChecklistItem(
                id="chk-medical-record",
                text=_MEDICAL_STATE_CHECKLIST[state],
                reason=state,
            )
        )
        return

    grouped: dict[MedicalGroup, list[MedicalFact]] = {
        group: [] for group in _MEDICAL_GROUP_ORDER
    }
    for fact in facts:
        grouped[fact.group].append(fact)

    has_grounded_statement = False
    for group in _MEDICAL_GROUP_ORDER:
        label = _MEDICAL_GROUP_LABELS[group]
        group_facts = grouped[group]
        if group in incomplete:
            gaps.append(Gap(group=group, reason="unverified"))
            if not group_facts:
                continue
        if not group_facts:
            gaps.append(Gap(group=group, reason="not_in_source"))
            checklist.append(
                ChecklistItem(
                    id=f"chk-gap-{group}",
                    text=(
                        f"Nhóm {label} chưa có dữ kiện trong nguồn trích xuất; "
                        "cần hỏi và xác nhận trực tiếp với người bệnh "
                        "(không mặc định phủ định)."
                    ),
                    reason="not_in_source",
                )
            )
            continue

        cited_facts = [fact for fact in group_facts if fact.citation is not None]
        uncited_count = len(group_facts) - len(cited_facts)

        for idx, fact in enumerate(cited_facts, start=1):
            ev_id = f"ev-med-{group}-{idx}"
            evidence.append(
                EvidenceReference(
                    id=ev_id,
                    kind="citation",
                    citation=fact.citation,
                    xray=None,
                )
            )
            ids = [ev_id]
            for j, extra in enumerate(fact.additional_citations, 2):
                ids.append(f"{ev_id}-{j}")
                evidence.append(
                    EvidenceReference(
                        id=ids[-1], kind="citation", citation=extra, xray=None
                    )
                )
            statements.append(
                ReportStatement(
                    id=f"stmt-med-{group}-{idx}",
                    group=group,
                    text=f"{label}: {fact.value}",
                    evidenceIds=ids,
                )
            )
            has_grounded_statement = True

        if not cited_facts:
            gaps.append(Gap(group=group, reason="unverified"))
            checklist.append(
                ChecklistItem(
                    id=f"chk-unverified-{group}",
                    text=(
                        f"Nhóm {label} có dữ kiện thiếu trích dẫn nguồn nên chưa "
                        "được đưa vào nhận định; bác sĩ cần kiểm tra tài liệu gốc."
                    ),
                    reason="unverified",
                )
            )
        elif uncited_count > 0:
            checklist.append(
                ChecklistItem(
                    id=f"chk-unverified-{group}",
                    text=(
                        f"Nhóm {label} còn {uncited_count} mục thiếu trích dẫn nguồn "
                        "đã bị loại khỏi nhận định; bác sĩ cần kiểm tra tài liệu gốc."
                    ),
                    reason="unverified",
                )
            )

    if has_grounded_statement:
        checklist.append(
            ChecklistItem(
                id="chk-verify-medical-record",
                text=(
                    "Đối chiếu các nhận định trích xuất từ hồ sơ bệnh án với "
                    "trích dẫn trên tài liệu PDF gốc trước khi hội chẩn."
                ),
                reason="unverified",
            )
        )


def _build_xray_section(
    state: SourceState,
    predictions: list[XrayEvidence],
    statements: list[ReportStatement],
    gaps: list[Gap],
    checklist: list[ChecklistItem],
    evidence: list[EvidenceReference],
) -> None:
    if state != "valid":
        gaps.append(Gap(group="xray", reason=state))
        checklist.append(
            ChecklistItem(
                id="chk-xray",
                text=_XRAY_STATE_CHECKLIST[state],
                reason=state,
            )
        )
        return

    ordered_predictions = sorted(
        predictions,
        key=lambda item: _XRAY_LABEL_ORDER.index(item.label),
    )
    for idx, prediction in enumerate(ordered_predictions, start=1):
        ev_id = f"ev-xray-{idx}"
        evidence.append(
            EvidenceReference(
                id=ev_id,
                kind="xray",
                citation=None,
                xray=prediction,
            )
        )
        roi_note = (
            f"kèm {len(prediction.rois)} vùng quan tâm ROI để bác sĩ đối chiếu"
            if prediction.rois
            else "không có vùng quan tâm ROI từ nguồn"
        )
        statements.append(
            ReportStatement(
                id=f"stmt-xray-{idx}",
                group="xray",
                text=(
                    f"Mock AI X-quang — {prediction.label}: "
                    f"điểm dự đoán {prediction.score} "
                    f"({roi_note}; không phải ngưỡng lâm sàng hay chẩn đoán)."
                ),
                evidenceIds=[ev_id],
            )
        )

    checklist.append(
        ChecklistItem(
            id="chk-verify-xray",
            text=(
                "Đối chiếu trực tiếp ảnh X-quang gốc cùng ba điểm dự đoán Mock AI "
                "và các vùng quan tâm (ROI nếu có); kết quả Mock AI chưa được "
                "bác sĩ xác minh."
            ),
            reason="unverified",
        )
    )


class RuleBasedReportGenerator:
    """Pure deterministic ReportGenerator implementation for Mock AI."""

    def __init__(
        self,
        *,
        generator_id: str = DEFAULT_GENERATOR_ID,
        generator_version: str = DEFAULT_GENERATOR_VERSION,
    ) -> None:
        if not generator_id or not generator_version:
            raise ValueError("Generator id and version must be non-empty.")
        self._identity = Generator(id=generator_id, version=generator_version)

    @property
    def identity(self) -> Generator:
        return self._identity

    def generate(self, snapshot: SourceSnapshot) -> ReportContent:
        validated = _validate_snapshot(snapshot)
        medical_state = validated.medicalRecord.provenance.state
        xray_state = validated.xray.provenance.state

        if medical_state not in ("valid", "partial") and xray_state != "valid":
            raise NoValidSourceError("REPORT_NO_VALID_SOURCE")

        statements: list[ReportStatement] = []
        gaps: list[Gap] = []
        checklist: list[ChecklistItem] = []
        evidence: list[EvidenceReference] = []

        medical = validated.medicalRecord
        if medical_state == "partial":
            warning = (
                "Hồ sơ trích xuất một phần. Cần đối chiếu các nhóm "
                + ", ".join(_MEDICAL_GROUP_LABELS[g] for g in medical.incompleteGroups)
                + "."
            )
            if medical.affectedPages:
                warning += (
                    " Trang đọc chưa đủ: "
                    + ", ".join(map(str, medical.affectedPages))
                    + "."
                )
            if medical.missingPages:
                warning += " Còn trang chưa xử lý."
            checklist.append(
                ChecklistItem(id="chk-mt1-partial", reason="unverified", text=warning)
            )
        _build_medical_section(
            medical_state,
            medical.facts,
            medical.incompleteGroups,
            statements,
            gaps,
            checklist,
            evidence,
        )
        _build_xray_section(
            xray_state,
            validated.xray.predictions,
            statements,
            gaps,
            checklist,
            evidence,
        )

        return ReportContent(
            warning=PRELIMINARY_MOCK_WARNING,
            statements=statements,
            gaps=gaps,
            checklist=checklist,
            evidence=evidence,
        )


DEFAULT_REPORT_GENERATOR = RuleBasedReportGenerator()
