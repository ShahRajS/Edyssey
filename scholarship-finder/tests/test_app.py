import os
import sys
import pytest
from fastapi.testclient import TestClient

# Ensure project directories are in the system path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.main import app

client = TestClient(app)

def test_health_check():
    """Verify that the health check endpoint returns 200 and indicates healthy service."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "service": "edyssey-engine"}

def test_root_homepage():
    """Verify that accessing root serves the local dashboard HTML template."""
    response = client.get("/")
    assert response.status_code == 200
    assert "Edyssey" in response.text

def test_webhook_intake_success():
    """
    Verify that the Port webhook callback is accepted immediately with status 202
    and doesn't block, responding with a json confirmation.
    """
    payload = {
        "runId": "run-xyz-9876",
        "inputs": {
            "student_name": "Alice Smith",
            "major": "Mechanical Engineering",
            "gpa": 3.9,
            "academic_level": "Graduate",
            "background_context": "Interested in aerospace design and sustainability."
        }
    }
    
    response = client.post("/webhook", json=payload)
    
    # Assert HTTP 202 Accepted status code
    assert response.status_code == 202
    
    data = response.json()
    assert data["status"] == "accepted"
    assert data["runId"] == "run-xyz-9876"
    assert "triggered" in data["message"].lower()

def test_webhook_intake_validation_error():
    """
    Verify that missing required inputs (like major or academic_level)
    returns an HTTP 422 Unprocessable Entity status code.
    """
    payload = {
        "runId": "run-fail-111",
        "inputs": {
            "student_name": "Alice Smith"
            # major and academic_level are missing
        }
    }
    response = client.post("/webhook", json=payload)
    assert response.status_code == 422
