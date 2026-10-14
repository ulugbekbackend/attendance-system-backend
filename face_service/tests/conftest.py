from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app

TOKEN = "test-token"


def make_face(width=200, det_score=0.95):
    embedding = np.ones(512, dtype=np.float32)
    embedding /= np.linalg.norm(embedding)
    return SimpleNamespace(
        bbox=np.array([10, 20, 10 + width, 20 + width]), det_score=det_score, normed_embedding=embedding
    )


class FakeAnalyzer:
    """insightface o'rniga: testda qaytadigan yuzlar ro'yxatini belgilaymiz."""

    def __init__(self):
        self.faces = [make_face()]
        self.last_image = None

    def get(self, image):
        self.last_image = image
        return self.faces


@pytest.fixture
def analyzer():
    return FakeAnalyzer()


@pytest.fixture
def client(analyzer):
    app.state.analyzer = analyzer
    app.dependency_overrides[get_settings] = lambda: Settings(face_service_token=TOKEN)
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    app.state.analyzer = None
