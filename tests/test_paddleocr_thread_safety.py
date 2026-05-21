import importlib.util
import threading
import pytest
import os
import logging
from src.recognition.providers.paddleocr_provider import PaddleOCRProvider

# Check if paddleocr is installed in the current venv environment
PADDLE_INSTALLED = importlib.util.find_spec("paddleocr") is not None


def test_apollo_logger_configuration():
    """
    Verify that the apollo namespace logger is correctly configured to show INFO logs
    and has our custom handler attached instead of being silenced.
    """
    # Explicitly import src.main to trigger top-level logging configuration
    import src.main
    
    apollo_logger = logging.getLogger("apollo")
    
    # Verify logger level is set to INFO
    assert apollo_logger.level == logging.INFO
    
    # Verify that propagate is False to prevent silence or duplicate logs under Uvicorn
    assert apollo_logger.propagate is False
    
    # Verify custom StreamHandler is correctly attached with formatter
    assert len(apollo_logger.handlers) >= 1
    handler = apollo_logger.handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    assert handler.formatter is not None


@pytest.mark.skipif(not PADDLE_INSTALLED, reason="paddleocr is not installed in the testing environment")
def test_paddleocr_provider_thread_safety_init():
    """
    Simulate running PaddleOCR provider initialization in a separate thread (representing
    FastAPI worker thread) to verify environment variables are injected and no OpenMP deadlock happens.
    """
    provider = PaddleOCRProvider()
    results = []
    
    def worker():
        try:
            # Try to initialize PaddleOCR in non-main thread
            ocr_instance = provider._get_ocr()
            results.append(ocr_instance)
        except Exception as e:
            results.append(e)

    # Start a thread to invoke the loader
    t = threading.Thread(target=worker)
    t.start()
    t.join(timeout=15.0)  # 15s timeout to catch any deadlocks

    # The thread must successfully finish and not block/deadlock (is_alive should be False)
    assert not t.is_alive(), "PaddleOCR initialization deadlocked inside worker thread!"
    
    # Environment variables should be set after initialization
    assert os.environ.get("OMP_NUM_THREADS") == "1"
    assert os.environ.get("MKL_NUM_THREADS") == "1"
    assert os.environ.get("KMP_DUPLICATE_LIB_OK") == "TRUE"
    
    # Verify we successfully got the instance
    assert len(results) == 1
    assert not isinstance(results[0], Exception)
    assert results[0] is not None


def test_paddleocr_provider_lazy_init_mocked(monkeypatch):
    """
    Use unittest.mock to simulate PaddleOCRProvider._get_ocr(),
    ensuring that even in isolated or CI environments without paddleocr installed,
    the CPU-threading control environment variables are correctly injected right before importation.
    """
    from unittest.mock import patch, MagicMock
    
    # Temporarily remove existing env vars to verify correct injection behavior
    for env_var in ["OMP_NUM_THREADS", "MKL_NUM_THREADS", "KMP_DUPLICATE_LIB_OK"]:
        monkeypatch.delenv(env_var, raising=False)
        
    provider = PaddleOCRProvider()
    # Force _ocr to None so it runs initialization again (mocked)
    provider._ocr = None
    
    mock_paddleocr_module = MagicMock()
    mock_ocr_class = MagicMock()
    mock_paddleocr_module.PaddleOCR.return_value = mock_ocr_class
    
    # Mock the imported paddleocr module in sys.modules
    with patch.dict("sys.modules", {"paddleocr": mock_paddleocr_module}):
        ocr_instance = provider._get_ocr()
        
        # Assert CPU controls are injected before instantiation
        assert os.environ.get("OMP_NUM_THREADS") == "1"
        assert os.environ.get("MKL_NUM_THREADS") == "1"
        assert os.environ.get("KMP_DUPLICATE_LIB_OK") == "TRUE"
        
        # Verify PaddleOCR was constructed with expected default kwargs
        mock_paddleocr_module.PaddleOCR.assert_called_once_with(
            lang="en",
            use_textline_orientation=True,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
        )
        assert ocr_instance == mock_ocr_class

