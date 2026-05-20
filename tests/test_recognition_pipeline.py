from src.recognition.underside_pipeline import build_evidence
from src.recognition.providers.base import OCRProviderResult


def test_build_evidence_extracts_model_candidates_from_split_lines():
    result = OCRProviderResult(
        provider="paddleocr",
        tier="standard",
        profile="original",
        raw_text="Mercedes-\n2018 Mattel\nBenz\nFVB55\nmade in\nUnimog\n1300\nMalaysia",
        confidence=0.9,
    )

    evidence = build_evidence(result)

    assert evidence.provider == "paddleocr"
    assert evidence.tier == "standard"
    assert evidence.product_code == "FVB55"
    assert evidence.country == "Malaysia"
    assert evidence.copyright_year == "2018"
    assert evidence.model_candidates[0].text == "Mercedes-Benz Unimog 1300"


def test_build_evidence_prefers_32_ford_over_legal_code():
    result = OCRProviderResult(
        provider="paddleocr",
        tier="standard",
        profile="original",
        raw_text="32 Ford\nmada in Malaysia\n1997 16 Mattel\nDINEA\n1186 MJ 1 NI",
    )

    evidence = build_evidence(result)

    assert evidence.model_candidates[0].text == "32 Ford"
    assert evidence.country == "Malaysia"
    assert evidence.copyright_year == "1997"
